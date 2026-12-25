# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The word machine family model shared by every Tier B generator (ISB-01, P7.1).

Reads the family specification and the numeric specifications through the spine's loader, derives an
instance (its instruction table and semantic functions) from the family's parameters, and encodes and
decodes instruction words. Nothing here knows binary or ternary: an instance's arithmetic is whatever its
numeric specification's operations are.
"""
from __future__ import annotations

import dataclasses
import hashlib
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
ROOT = _HERE.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from repsynth.spec import load_spec, spec_sha256  # noqa: E402

GENERATOR_VERSION = "0.3.0"
FAMILY_PATH = "spec/reps/machine/word_machine_family.yaml"
NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
NUMERIC_PATHS = {"binary_integer": "spec/reps/numeric/binary_integer.yaml",
                 "balanced_ternary": "spec/reps/numeric/balanced_ternary.yaml"}
# Machine semantic functions every instance has, beside its ALU operations: (name, arity, meaning).
MACHINE_FUNCTIONS = [
    ("imm", 1, "the word of the sign-extended immediate a (li)"),
    ("ea", 2, "the address val(a) + b modulo 2^64 (loads, stores, jalr)"),
    ("val", 1, "the two's complement host integer of word a (sb, sw)"),
    ("word", 1, "the word of the host integer a (lb, jal and jalr links)"),
    ("beq", 2, "1 when the host bits of a and b are identical, else 0"),
    ("bne", 2, "1 when the host bits of a and b differ, else 0"),
    ("blt", 2, "1 when cmp(a, b) is -1, else 0"),
    ("bge", 2, "1 when cmp(a, b) is not -1, else 0"),
]
REG_BITS = 4
# Phase 5 (DES-WM-SPEC-105, DES-WM-INST-101, finding F-13): the new instances are wholly their parameter files; the
# radix of each numeric specification, from which bwm and twm get the new keys by derivation.
PARAMS_DIR = "spec/reps/machine/params"
RADIX = {"binary_integer": 2, "balanced_ternary": 3}
# Any radix (MRD REP-01, REP-02, D18; Q-016 point 9; DES-REPR-104): an instance whose parameter file says
# `numeric: positional` names its radix, digits, alphabet, interpretation and storage itself; its meaning is
# gen/isb/representation.py and its numeric specification the generic one. These live in a folder of their own, read
# by derive() and by the generators that are generic in the radix; the generators written for the carried radices
# list param_instances() only, and each names the work item that makes it generic (RADIX_WORK_ITEMS).
RADIX_DIR = "spec/reps/machine/params/radix"
NUMERIC_PATHS["positional"] = "spec/reps/numeric/positional.yaml"
RADIX_WORK_ITEMS = {
    "gen/isb/gcc/gen_gcc_port.py": "WI-RADIX-GCC: a kernel per radix, as twm41_kernel.py is for radix 3, proved on the ISS",
    "gen/isb/core/gen_wmcore.py and gen/hdl/hdl.py": "WI-RADIX-RTL: digit cells of b = ceil(log2 r) bits; the adder's carry by residue",
    "gen/isb/xlat.py": "WI-RADIX-XLAT: the translator between any two representations, through the value",
    "gen/isb/binutils/gen_binutils.py, gen_dynlink.py": "WI-RADIX-BINUTILS: relocations whose field holds a word of the instance's radix",
    "gen/software/codec.py": "WI-RADIX-CODEC: the codec header from representation.py for any radix",
}
# Generic since 17 November 2026 (DES-REPR-111 to 113): gen/isb/exact.py, gen/isb/iss.py, gen/isb/gen_qemu.py
# (the instances of any radix in a QEMU tree of their own, gen/isb/targets/qemu_patches_radix.json).


def family(root: Path = ROOT) -> dict:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-001
    Tested by: none yet (phase 5 names one)"""
    return load_spec(root / FAMILY_PATH)


def numeric(sid: str, root: Path = ROOT) -> dict:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-002
    Tested by: none yet (phase 5 names one)"""
    return load_spec(root / NUMERIC_PATHS[sid])


def instances(root: Path = ROOT) -> dict:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-003
    Tested by: tests/os/test_contract.py::test_complete_for_both"""
    return family(root)["generation"]["isb"]["instances"]


def instance_path(name: str) -> str:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-004
    Tested by: none yet (phase 5 names one)"""
    return f"spec/reps/machine/{name}.yaml"


def ref_dir(name: str) -> str:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-005
    Tested by: none yet (phase 5 names one)"""
    return f"spec/ref/machine_{name}"


def qemu_arch_bit(name: str, root: Path = ROOT) -> int:
    """Read the stable QEMU architecture-bit allocation for one machine instance.

    Errors and invariants: the per-instance binding must name this instance and carry a non-negative integer bit;
    the QEMU-specific range and uniqueness are checked by gen_qemu.arch_bits.
    Why a function of its own: target-specific identity belongs to one instance binding, not a generator lookup table.
    Traces: MRD ISB-01, REP-02 | Design: DES-WM-QEMU-110
    Tested by: tests/isb/test_gen_qemu.py::test_arch_bit_comes_from_instance, tests/isb/test_gen_qemu.py::test_arch_bit_range_and_duplicate_refusal
    """
    import yaml

    path = root / "spec/reps/machine/targets" / f"{name}.yaml"
    if not path.is_file():
        raise ValueError(f"{name}: QEMU target binding is missing: {path}")
    binding = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(binding, dict) or binding.get("instance") != name:
        raise ValueError(f"{name}: QEMU target binding must identify the same instance")
    bit = binding.get("qemu_arch_bit")
    if not isinstance(bit, int) or isinstance(bit, bool) or bit < 0:
        raise ValueError(f"{name}: qemu_arch_bit must be a non-negative integer")
    return bit


def numeric_prefix(num: dict) -> str:
    """bin_ / bt_: taken from the numeric specification's own symbol patterns.

    Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-006
    Tested by: none yet (phase 5 names one)
    """
    pats = {o["reference"]["symbol_pattern"].split("_")[0] for o in num["operations"]}
    if len(pats) != 1:
        raise ValueError(f"numeric specification {num['identity']['id']} has mixed symbol prefixes {pats}")
    return pats.pop()


def derive(name: str, root: Path = ROOT) -> dict:
    """The instance model: parameters, formats, full instruction table, semantic functions.

    Changed in phase 5 (DES-WM-SPEC-105): a new instance comes from its parameter file (F-13), and every instance gets
    radix, storage_encoding, address_bits, its host layout (ARC-REP-HOST) and fast_path.
    Traces: MRD INT-11, ISB-01, WMS-01, SELF-05, REP-02 | Design: DES-WM-SPEC-007, DES-WM-SPEC-105
    Tested by: tests/isb/test_atomics_and_priv_tools.py::test_cas_in_spec_and_allocated, tests/isb/test_dynlink.py::test_backend_hooks_in_elf64_only, tests/isb/test_priv.py::test_base_family_unchanged
    """
    fam = family(root)
    fam_inst = fam["generation"]["isb"]["instances"]
    if name in fam_inst:
        par = fam_inst[name]
        num = numeric(par["numeric"], root)
        widths = {w["digits"]: w["register_bits"] for w in num["domain"]["widths"]}
        if widths.get(par["digits"]) != par["register_bits"]:
            raise ValueError(f"{name}: {par['numeric']} has no width of {par['digits']} digits in a "
                             f"{par['register_bits']}-bit register")
    else:
        par, num = _params_instance(name, root)
    fam_enc = fam["encoding"]["encodings"][fam["encoding"]["active"]]
    # AD-15, AD-16 (DES-ENC-205): the instance's encoding is the family's unless its parameter file names another
    # (C-ENCODING). The instruction set (operations, opcodes, formats by name) is always the family's; an encoding
    # only lays it down in bits. Every constant that follows from the encoding is derived once, in out["code"].
    enc = _encoding(name, par, fam_enc, root)
    rule = fam_enc["opcode_rule"]
    insns = []
    for i, op in enumerate(num["operations"]):
        insns.append({"name": op["name"], "opcode": rule["alu_base"] + i, "format": "R" if op["arity"] == 2 else "U",
                      "syntax": f"{op['name']} rd, ra, rb" if op["arity"] == 2 else f"{op['name']} rd, ra",
                      "semantics": f"rd = {op['name']}(ra, rb)" if op["arity"] == 2 else f"rd = {op['name']}(ra)",
                      "uses": [op["name"]], "alu": True})
    for ins in fam_enc["instructions"]:
        d = dict(ins)
        d["alu"] = False
        insns.append(d)
    ops = [o for o in insns]
    codes = [o["opcode"] for o in ops]
    if len(set(codes)) != len(codes) or any(c in rule["illegal"] or not 0 <= c < 64 for c in codes):
        raise ValueError(f"{name}: opcode collision or out of range: {codes}")
    funcs = [{"name": o["name"], "arity": o["arity"], "meaning": o["meaning"], "kind": "alu"} for o in num["operations"]]
    funcs += [{"name": n, "arity": a, "meaning": m, "kind": "machine"} for n, a, m in MACHINE_FUNCTIONS]
    out = {"name": name, "params": par, "numeric": num, "numeric_prefix": numeric_prefix(num),
           "digits": par["digits"], "register_bits": par["register_bits"], "formats": enc["formats"],
           "word_bits": enc["word_bits"], "instructions": insns, "functions": funcs,
           "family_sha256": spec_sha256(fam), "numeric_sha256": spec_sha256(num),
           "fault_exit_code": fam["interfaces"]["fault_exit_code"], "memory_map": fam["interfaces"]["memory_map"]}
    # DES-WM-SPEC-105: the width keys of C-INSTANCE and its host layout (ARC-REP-HOST); derived for bwm and twm, so
    # nothing they already produce changes
    radix = RADIX[num["identity"]["id"]] if num["identity"]["id"] in RADIX else int(par["radix"])
    out["radix"] = radix
    out["storage_encoding"] = par.get("storage_encoding", "twos" if radix == 2 else num["encoding"]["active"])
    out["address_bits"] = int(par.get("address_bits", 64))
    # gen/isb/hostlayout.py, beside this file; imported here because it is needed only now
    import hostlayout
    out["host"] = dataclasses.asdict(hostlayout.layout(out))
    out["fast_path"] = out["host"]["fast_path"]
    import datamodel
    out["data"] = datamodel.definition(out, root=root)   # C-DATA (AD-19, DES-DATA-203)
    import codec
    out["encoding_id"] = enc.get("id", fam["encoding"]["active"])
    out["code"] = codec.definition(enc)
    missing = sorted({i["format"] for i in insns} - set(out["code"]["formats"]))
    if missing:
        raise ValueError(f"{name}: encoding {out['encoding_id']} has no format {missing} that the instruction set uses")
    if par.get("code_table"):
        # a coded stream (ENC-01, AD-14): the stream's definition is what a consumer of code addresses reads; the
        # fixed words that the pre-decoder hands to the decoder keep their definition under "decoded"
        import yaml
        table = yaml.safe_load((root / par["code_table"]).read_text(encoding="utf-8"))
        out["code"] = dict(codec.coded_definition(table), decoded=out["code"])
    if par.get("base"):
        out["ref_name"] = par["base"]   # bwmh: the data path and the reference functions of bwm
    return out


def _encoding(name: str, par: dict, fam_enc: dict, root: Path) -> dict:
    """an instance's parameters → the encoding table it selects: the family's, or the file its parameters name

    Errors and invariants: refuses a file whose instruction set is not the family's, since an encoding lays the
    family's instruction set down and brings none of its own
    Why a function of its own: one place decides which encoding an instance has (AD-16)
    Traces: MRD REP-02, ENC-01 | Design: DES-ENC-205
    Tested by: tests/isb/test_codec.py::test_instance_selects_encoding
    """
    path = par.get("encoding")
    if not path:
        return fam_enc
    import yaml
    enc = yaml.safe_load((root / path).read_text(encoding="utf-8"))
    if enc.get("instruction_set") != "family":
        raise ValueError(f"{name}: encoding {path} must lay down the family's instruction set (instruction_set: family)")
    return enc


def param_instances(root: Path = ROOT) -> dict:
    """The instances that are wholly their parameter files (Part C.2): name → parameters, from spec/reps/machine/params.

    Errors and invariants: a file whose id differs from its file name is refused
    Why a function of its own: the family's own instances (bwm, twm) and these are listed apart, so the generators of
    earlier rounds, which read instances(), see only the instances they were written for (F-13)
    Traces: MRD REP-02, D18 | Design: DES-WM-INST-101, DES-WM-SPEC-105
    Tested by: tests/isb/test_instantiate.py::test_new_instances_validate
    """
    import yaml
    out = {}
    d = root / PARAMS_DIR
    for f in sorted(d.glob("*.yaml")) if d.is_dir() else []:
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        if doc.get("id") != f.stem:
            raise ValueError(f"{f.name}: id {doc.get('id')!r} is not the file's name")
        out[f.stem] = dict(doc.get("parameters") or {})
    return out


def radix_instances(root: Path = ROOT) -> dict:
    """The instances of any radix (`numeric: positional`): name -> parameters, from RADIX_DIR

    Errors and invariants: a file whose id differs from its file name, or whose numeric is not positional, is refused
    Traces: MRD REP-01, REP-02, D18 | Design: DES-REPR-104
    Tested by: tests/isb/test_radix_instances.py::test_radix_instances_derive
    """
    import yaml
    out = {}
    d = root / RADIX_DIR
    for f in sorted(d.glob("*.yaml")) if d.is_dir() else []:
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        if doc.get("id") != f.stem:
            raise ValueError(f"{f.name}: id {doc.get('id')!r} is not the file's name")
        par = dict(doc.get("parameters") or {})
        if par.get("numeric") != "positional":
            raise ValueError(f"{f.name}: an instance in {RADIX_DIR} has numeric: positional")
        out[f.stem] = par
    return out


def params_path(name: str, root: Path = ROOT) -> str:
    """the parameter file of a new instance: PARAMS_DIR, or RADIX_DIR for an instance of any radix"""
    return f"{RADIX_DIR}/{name}.yaml" if (root / RADIX_DIR / f"{name}.yaml").is_file() else f"{PARAMS_DIR}/{name}.yaml"


def representation_of(m: dict):
    """an instance model -> its representation (gen/isb/representation.py): the carried numeric specifications are
    representations too (binary_integer: radix 2, complement; balanced_ternary: radix 3, balanced)

    Traces: MRD REP-01, REP-02 | Design: DES-REPR-103, DES-REPR-104
    Tested by: tests/isb/test_radix_instances.py::test_carried_instances_are_representations
    """
    import representation
    par = dict(m["params"])
    par.setdefault("storage_encoding", m.get("storage_encoding", ""))
    return representation.from_params(par, m["name"])


def _positional_instance(name: str, par: dict, root: Path) -> tuple:
    """an instance of any radix: its representation validated, its host layout, register_bits derived, and the
    generic numeric specification (the operations' meanings are representation.py's)

    Errors and invariants: everything representation.from_params and wordlib.placement refuse, by name
    Traces: MRD REP-01, REP-02, REP-03, D18 | Design: DES-REPR-104
    Tested by: tests/isb/test_radix_instances.py::test_radix_instances_derive
    """
    import hostlayout
    import representation
    rep = representation.from_params(par, name)
    if rep.decode(0) != 0:
        # the family's canonical form: register 0 reads as the all-zero host word, which must be the value 0
        raise ValueError(f"{name}: the all-zero word of {rep.describe()} is not the value 0, as the family requires "
                         f"of register 0 (a stored sign of code 0 for plus would make it so)")
    par["digits"] = rep.digits
    par["radix"] = rep.radix
    par["storage_encoding"] = rep.storage
    lay = hostlayout.layout({"name": name, "params": par, "radix": rep.radix, "digits": rep.digits,
                             "storage_encoding": rep.storage})
    par["register_bits"] = lay.container_bits
    par.setdefault("title", name)
    return par, numeric("positional", root)


def _params_instance(name: str, root: Path) -> tuple:
    """A new instance's parameters, validated, with register_bits derived; and its numeric specification.

    Errors and invariants: refuses an unknown instance, a numeric specification of another radix, a storage encoding
    the radix does not have, and a base instance whose numeric specification or width differs
    Traces: MRD REP-01, REP-02, D18 | Design: DES-WM-SPEC-105, DES-WM-INST-102
    Tested by: tests/isb/test_instantiate.py::test_new_instances_validate
    """
    pars = param_instances(root)
    radix = radix_instances(root)
    if name in radix:
        return _positional_instance(name, dict(radix[name]), root)
    if name not in pars:
        raise ValueError(f"{name}: neither an instance of the family nor a parameter file in {PARAMS_DIR} or {RADIX_DIR}")
    par = dict(pars[name])
    nid = par.get("numeric")
    if nid == "positional":
        raise ValueError(f"{name}: an instance of numeric: positional belongs in {RADIX_DIR}")
    if nid not in NUMERIC_PATHS:
        raise ValueError(f"{name}: unknown numeric specification {nid!r}")
    num = numeric(nid, root)
    if int(par.get("radix", RADIX[nid])) != RADIX[nid]:
        raise ValueError(f"{name}: radix {par.get('radix')} is not the radix of {nid} ({RADIX[nid]})")
    enc = par.get("storage_encoding", "twos" if RADIX[nid] == 2 else num["encoding"]["active"])
    allowed = {"twos"} if RADIX[nid] == 2 else set(num["encoding"]["encodings"])
    if enc not in allowed:
        raise ValueError(f"{name}: storage encoding {enc!r} is not one of {sorted(allowed)}")
    digits = int(par["digits"])
    if digits < 2:
        raise ValueError(f"{name}: {digits} digits")
    base = par.get("base")
    if base is not None:
        b = family(root)["generation"]["isb"]["instances"].get(base)
        if b is None or b["numeric"] != nid or b["digits"] != digits:
            raise ValueError(f"{name}: base {base!r} must be an instance of the family with {nid} and {digits} digits")
    import hostlayout
    lay = hostlayout.layout({"name": name, "params": par, "radix": RADIX[nid], "digits": digits, "storage_encoding": enc})
    par["digits"] = digits
    par["register_bits"] = lay.value_bits if RADIX[nid] == 2 else lay.container_bits
    par.setdefault("title", name)
    return par, num


def sym(m: dict, fn: str) -> str:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-008
    Tested by: none yet (phase 5 names one)"""
    return f"{m.get('ref_name', m['name'])}_{fn}{m['digits']}"   # ref_name: the base of a coded instance (phase 5)


def num_sym(m: dict, op: str) -> str:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-009
    Tested by: none yet (phase 5 names one)"""
    return f"{m['numeric_prefix']}_{op}{m['digits']}"


# ---------------------------------------------------------------- encoding
def field_spec(fmt: dict, f: str):
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-010
    Tested by: none yet (phase 5 names one)"""
    v = fmt[f]
    return v[0], v[1], (len(v) > 2 and v[2] == "signed")


def encode(m: dict, name: str, **fields) -> int:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-011
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/isb/test_dynlink.py::test_backend_hooks_in_elf64_only, tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
    ins = next(i for i in m["instructions"] if i["name"] == name)
    fmt = m["formats"][ins["format"]]
    w = 0
    for f, spec in fmt.items():
        hi, lo, signed = field_spec(fmt, f)
        width = hi - lo + 1
        if f == "op":
            v = ins["opcode"]
        elif f == "zero":
            v = 0
        else:
            v = fields[f]
        if signed:
            if not -(1 << (width - 1)) <= v < (1 << (width - 1)):
                raise ValueError(f"{name}: {f}={v} does not fit {width} signed bits")
            v &= (1 << width) - 1
        elif not 0 <= v < (1 << width):
            raise ValueError(f"{name}: {f}={v} does not fit {width} bits")
        w |= v << lo
    return w


def decode(m: dict, word: int):
    """(name, {field: value}) or None for an illegal word.

    Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-012
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/isb/test_wmcore.py::test_decode_table_equals_reference, tests/test_site.py::test_site_works_from_disk
    """
    code = m.get("code", {}).get("decoded", m.get("code", {}))
    op_f = next(iter(code["formats"].values()))["op"] if code.get("formats") else {"lo": 26, "bits": 6}
    op = (word >> op_f["lo"]) & ((1 << op_f["bits"]) - 1)
    for ins in m["instructions"]:
        if ins["opcode"] != op:
            continue
        fmt = m["formats"][ins["format"]]
        out = {}
        for f in fmt:
            hi, lo, signed = field_spec(fmt, f)
            width = hi - lo + 1
            v = (word >> lo) & ((1 << width) - 1)
            if signed and v >> (width - 1):
                v -= 1 << width
            if f == "zero" and v != 0:
                return None
            if f not in ("op", "zero"):
                out[f] = v
        return ins["name"], out
    return None


def sha_text(text: str) -> str:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-013
    Tested by: none yet (phase 5 names one)"""
    return hashlib.sha256(text.encode()).hexdigest()

import sys as _sys; _sys.modules.setdefault('isa', _sys.modules[__name__]); _sys.modules.setdefault('gen.isb.isa', _sys.modules[__name__])
