# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the data model as a definition (C-DATA; AD-19): from an instance's model, the bits of a
register, the bits and bytes of a word in memory, the access sizes of the instruction set, the address width and what
of it a register can hold, and the registers with the roles of the calling convention.

Three widths are kept apart, because they differ as soon as an instance is not a 64-bit binary one:
- register_bits: the host bits that hold one register's value (the host layout's value bits);
- memory_word_bits: the bits of a word as memory holds it. They are the register's, unless the instance declares a
  system whose memory link has another representation on the memory side (twm41: 41 trits in the core, 64-bit
  two's complement in memory, design Part G);
- word_bytes: the bytes that word occupies, memory_word_bits rounded up to whole bytes.

What goes in it: the derivation, the convention's validation and the refusal for consumers not yet reworked. What
must not: any constant that means "a word is 8 bytes" or "register 14 is the stack pointer"; those are declared (the
host layout, the system declaration, the instruction set, spec/reps/machine/abi/).

Why this resolution: one producer of every constant that follows from the data word, as gen/isb/codec.py is for the
instruction encoding.
Architecture and design: AD-19; DES-DATA-201 to DES-DATA-205.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ABI_DIR = "spec/reps/machine/abi"
DEFAULT_ABI = "wm16"
FAMILY_WORD_ACCESS = 64     # the family's instruction set writes its word access as mem64 (finding F-25)


class DataModelError(ValueError):
    """A data model that cannot be derived, or a convention that contradicts itself."""


class UnsupportedDataModel(NotImplementedError):
    """A consumer not yet made to derive from C-DATA was given a data model other than the one it was written for."""


def load_abi(name_or_path: str, root: Path = ROOT) -> dict:
    """a convention's name (a file of spec/reps/machine/abi/) or a path → its table

    Errors and invariants: refuses a file whose id is not its name
    Why a function of its own: one reader of the declared convention
    Traces: MRD WMS-04 | Design: DES-DATA-202
    Tested by: tests/isb/test_datamodel.py::test_wm16_equals_carried_abi
    """
    import yaml
    p = root / name_or_path if "/" in name_or_path else root / ABI_DIR / (name_or_path + ".yaml")
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    if doc.get("id") != p.stem:
        raise DataModelError("%s: id %r is not the file's name" % (p.name, doc.get("id")))
    return doc


def check_roles(abi: dict, count: int) -> None:
    """a convention and the register count → nothing, or DataModelError

    Errors and invariants: every role names a register below the count; zero, sp and ra are three different registers
    and none of them is an argument, the return value or callee-saved; no register is listed twice among the
    arguments or among the callee-saved; no callee-saved register is an argument. The return value may share the
    first argument's register, as it does in wm16
    Why a function of its own: the convention is validated once, before any generator reads it
    Traces: MRD WMS-04 | Design: DES-DATA-201
    Tested by: tests/isb/test_datamodel.py::test_refuses_bad_roles
    """
    r, s = abi["registers"], abi["syscall"]
    named = [("zero", r["zero"]), ("sp", r["sp"]), ("ra", r["ra"]), ("ret", r["ret"])]
    named += [("args[%d]" % i, x) for i, x in enumerate(r["args"])]
    named += [("callee_saved[%d]" % i, x) for i, x in enumerate(r["callee_saved"])]
    named += [("syscall.number_reg", s["number_reg"]), ("syscall.ret_reg", s["ret_reg"])]
    named += [("syscall.arg_regs[%d]" % i, x) for i, x in enumerate(s["arg_regs"])]
    for role, reg in named:
        if not isinstance(reg, int) or isinstance(reg, bool) or not 0 <= reg < count:
            raise DataModelError("%s: role %s names register %r, outside the %d registers" % (abi.get("id"), role, reg, count))
    special = {"zero": r["zero"], "sp": r["sp"], "ra": r["ra"]}
    if len(set(special.values())) != 3:
        raise DataModelError("%s: zero, sp and ra must be three different registers, not %s" % (abi.get("id"), special))
    general = set(r["args"]) | {r["ret"]} | set(r["callee_saved"]) | set(s["arg_regs"]) | {s["number_reg"], s["ret_reg"]}
    for role, reg in special.items():
        if reg in general:
            raise DataModelError("%s: register %d is %s and also an argument, a result or callee-saved" % (abi.get("id"), reg, role))
    for role, regs in (("args", r["args"]), ("callee_saved", r["callee_saved"]), ("syscall.arg_regs", s["arg_regs"])):
        if len(set(regs)) != len(regs):
            raise DataModelError("%s: %s lists a register twice: %s" % (abi.get("id"), role, regs))
    if set(r["callee_saved"]) & set(r["args"]):
        raise DataModelError("%s: a callee-saved register is also an argument register" % abi.get("id"))
    if s["number_reg"] in s["arg_regs"]:
        raise DataModelError("%s: the system call's number register is also one of its argument registers" % abi.get("id"))


def _representation_bits(number_encoding: str) -> int:
    """a port's number encoding 'numeric:encoding:digits' → the host bits of one value in it (the host layout's)."""
    import hostlayout
    import isa
    numeric, encoding, digits = number_encoding.split(":")
    lay = hostlayout.layout({"name": number_encoding, "params": {"digits": int(digits)}, "radix": isa.RADIX[numeric], "digits": int(digits),
                             "storage_encoding": encoding})
    return lay.value_bits


def memory_word_bits(m: dict, root: Path = ROOT) -> int:
    """an instance → the bits of a word as memory holds it

    Errors and invariants: the register's value bits, unless the instance declares a system whose link from the
    core's memory port needs a translator; then the memory side's representation decides (twm41: 64)
    Why a function of its own: the register and the memory word are different widths on a machine whose core and
    memory differ in representation (REP-04)
    Traces: MRD REP-02, REP-04 | Design: DES-DATA-201
    Tested by: tests/isb/test_datamodel.py::test_storage_axis
    """
    sysfile = (m.get("params") or {}).get("system")
    if sysfile:
        import xlat
        import yaml
        system = yaml.safe_load((root / sysfile).read_text(encoding="utf-8"))
        for link in xlat.links(system):
            if link.a.component == "core" and link.a.instruction_encoding == "none" and xlat.needs_translator(link):
                return _representation_bits(link.b.number_encoding)
    return int(m["host"]["value_bits"])


def definition(m: dict, abi: dict | None = None, register_count: int | None = None, root: Path = ROOT) -> dict:
    """an instance model → C-DATA: register_bits, memory_word_bits, word_bytes, address_bits and addressable_bits, accesses (instruction, direction, bytes, whether it is the word access), registers (count and roles) and the system call

    Errors and invariants: refuses a width that is not positive, an access wider than the memory word, a role naming a register outside the count, and a convention that contradicts itself (check_roles). The family writes its word access as mem64 (finding F-25): it is read as the access of the memory word, whatever its width
    Why a function of its own: one producer of every constant that follows from the data word
    Traces: MRD REP-02, REP-01 | Design: DES-DATA-201
    Tested by: tests/isb/test_datamodel.py::test_definition_of_bwm_equals_today, tests/isb/test_datamodel.py::test_storage_axis, tests/isb/test_datamodel.py::test_refuses_bad_roles
    """
    import isa
    reg_bits = int(m["host"]["value_bits"])
    mem_bits = memory_word_bits(m, root)
    if reg_bits <= 0 or mem_bits <= 0:
        raise DataModelError("%s: register %d bits, memory word %d bits: both must be positive" % (m.get("name"), reg_bits, mem_bits))
    word_bytes = -(-mem_bits // 8)
    accesses = []
    for ins in m["instructions"]:
        hit = re.search(r"mem(\d+)\[", ins.get("semantics", ""))
        if not hit:
            continue
        declared = int(hit.group(1))
        is_word = declared == FAMILY_WORD_ACCESS
        nbytes = word_bytes if is_word else declared // 8
        if declared % 8 or nbytes > word_bytes:
            raise DataModelError("%s: instruction %s accesses %d bits, which is not whole bytes within the %d-byte memory word"
                                 % (m.get("name"), ins["name"], declared, word_bytes))
        store = ins["semantics"].lstrip().startswith("mem")
        accesses.append({"instruction": ins["name"], "direction": "store" if store else "load", "bytes": nbytes, "word": is_word})
    fam = isa.family(root)
    count = int(register_count if register_count is not None else fam["structure"]["registers"]["count"])
    abi = abi if abi is not None else load_abi((m.get("params") or {}).get("abi", DEFAULT_ABI), root)
    check_roles(abi, count)
    address_bits = int(m["address_bits"])
    # what a register can hold of an address: every value below radix^digits; for 32 trits that is under 2^51
    capacity_bits = (int(m["radix"]) ** int(m["digits"])).bit_length() - 1
    return {"register_bits": reg_bits, "container_bits": int(m["host"]["container_bits"]),
            "memory_word_bits": mem_bits, "word_bytes": word_bytes, "byte_order": fam["structure"]["memory"]["byte_order"],
            "address_bits": address_bits, "addressable_bits": min(address_bits, capacity_bits),
            "accesses": accesses, "abi": abi["id"],
            "registers": dict(count=count, **{k: (list(v) if isinstance(v, list) else v) for k, v in abi["registers"].items()}),
            "syscall": {k: (list(v) if isinstance(v, list) else v) for k, v in abi["syscall"].items()}}


def require(m: dict, who: str, work_item: str, word_bytes: tuple = (8,), abis: tuple = (DEFAULT_ABI,)) -> None:
    """refuse instance m in consumer `who` unless its data model is one the consumer was written for (by default a memory word of 8 bytes and the wm16 convention)

    Errors and invariants: raises UnsupportedDataModel naming the consumer and the work item that removes the limit; the identity check holds, since bwm and twm are accepted
    Why a function of its own: one work item per consumer; the search for this call lists what remains
    Traces: MRD REP-02 | Design: DES-DATA-205
    Tested by: tests/isb/test_datamodel.py::test_definition_of_bwm_equals_today
    """
    d = m["data"]
    if d["word_bytes"] not in word_bytes or d["abi"] not in abis:
        raise UnsupportedDataModel("%s: %s still assumes a memory word of %s bytes and the %s convention; this instance has %d bytes and %s; refused until work item %s is done"
                                   % (m["name"], who, "/".join(map(str, word_bytes)), "/".join(abis), d["word_bytes"], d["abi"], work_item))

import sys as _sys; _sys.modules.setdefault('datamodel', _sys.modules[__name__]); _sys.modules.setdefault('gen.isb.datamodel', _sys.modules[__name__])


def limbs(m: dict, width: int) -> int:
    """a width in bits and the instance's model -> the number of memory-word limbs it crosses the bus in (DES-BUS-201)

    Errors and invariants: ceil(width / memory_word_bits); refuses a width below 1; a width that is not a whole
    number of limbs is padded to the next limb (the padding reads as zero and is ignored on write)
    Why a function of its own: one rule for the core, the devices and the compiler's helpers
    Traces: MRD REP-03, WMS-01 | Design: DES-BUS-201
    Tested by: tests/isb/test_datamodel.py::test_limbs_axis
    """
    if isinstance(width, bool) or not isinstance(width, int) or width < 1:
        raise DataModelError("%s: width %r must be a positive integer" % (m.get("name"), width))
    mem_bits = int(m["data"]["memory_word_bits"])
    if mem_bits < 1:
        raise DataModelError("%s: memory_word_bits %r must be positive" % (m.get("name"), mem_bits))
    return -(-width // mem_bits)
