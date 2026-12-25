# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Instance specifications of the word machine family (P7.1).

  python3 gen/isb/instantiate.py [--check] [NAME ...]

Writes spec/reps/machine/<name>.yaml for every instance in the family's /generation/isb/instances, derived
from the family and the instance's numeric specification. With --check, writes nothing and exits 1 if a
written specification differs from its derivation (the instance_derivation property).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import isa  # noqa: E402


def render(name: str, root: Path = isa.ROOT) -> str:
    """The instance specification of `name`, as YAML text.

    Changed in phase 5 (DES-WM-INST-102): any instance, the family's own (bwm, twm, unchanged byte for byte) or one of
    the parameter files (F-13), for any digit count and radix; a new instance records its parameters, the SHA-256 of
    its parameter file and its host layout.
    Traces: MRD INT-11, ISB-01, WMS-01, SELF-05, REP-02 | Design: DES-WM-SPEC-014, DES-WM-INST-102
    Tested by: tests/isb/test_instantiate.py::test_render_any_width, tests/isb/test_instantiate.py::test_existing_instances_unchanged
    """
    m = isa.derive(name, root)
    fam = isa.family(root)
    p = m["params"]
    num = m["numeric"]
    nid = num["identity"]["id"]
    rd = isa.ref_dir(name)
    insns = [{k: v for k, v in i.items() if k != "alu"} for i in m["instructions"]]
    ops = [{"name": f["name"], "arity": f["arity"],
            "meaning": (f"{f['meaning']}; calls {isa.num_sym(m, f['name'])} of {nid} unchanged"
                        if f["kind"] == "alu" else f["meaning"]),
            "reference": {"symbol_pattern": f"{name}_{f['name']}{{width}}"}, "candidate": False}
           for f in m["functions"]]
    spec = {
        "_notice": f"{isa.NOTICE} SPDX-License-Identifier: CC-BY-SA-4.0",
        "identity": {"id": name, "version": fam["identity"]["version"], "family": "machine", "title": p["title"],
                     "equality": fam["identity"]["equality"], "canonical_form": fam["identity"]["canonical_form"]},
        "domain": {"description": (f"Machine states of {name}: sixteen {p['register_bits']}-bit registers holding "
                                   f"{nid} words of {p['digits']} digits, a byte-addressed memory and a program counter."),
                   "finite": True, "widths": [{"digits": p["digits"], "register_bits": p["register_bits"]}]},
        "structure": {"instance_of": fam["identity"]["id"],
                      "derived_from": {"family": isa.FAMILY_PATH, "family_sha256": m["family_sha256"],
                                       "numeric": isa.NUMERIC_PATHS[nid], "numeric_sha256": m["numeric_sha256"],
                                       "generator": f"repsynth.gen.isb.instantiate {isa.GENERATOR_VERSION}"},
                      "parameters": {"numeric": nid, "digits": p["digits"], "register_bits": p["register_bits"]},
                      "registers": fam["structure"]["registers"], "program_counter": fam["structure"]["program_counter"],
                      "memory": fam["structure"]["memory"], "data_encoding": num["encoding"]["active"]},
        "encoding": {"active": "fixed32", "encodings": {"fixed32": {
            "description": fam["encoding"]["encodings"]["fixed32"]["description"], "word_bits": m["word_bits"],
            "byte_order": "little", "formats": m["formats"], "instructions": insns}}},
        "decoding": fam["decoding"],
        "semantics": {"statement": fam["semantics"]["statement"],
                      "reference_sources": [f"{rd}/{name}.c"],
                      "oracle": f"The {nid} vectors (independent Python oracle, NUM-04) for the ALU functions; Python integers for the machine functions."},
        "operations": ops,
        "composition": fam["composition"],
        "transformations": [{"name": "assemble", "to": "customasm instruction definition", "preserves": "encodings"},
                            {"name": "translate", "to": "QEMU target", "preserves": "semantics through the reference functions"}],
        "constraints": fam["constraints"],
        "substrate": {"logical": ("binary" if num["substrate"]["logical"] == "binary" else "ternary") if nid != "positional"
                      else ("decimal" if m["radix"] == 10 else "other"),
                      "register_widths": [{"digits": p["digits"], "register_bits": p["register_bits"]}]},
        "interfaces": fam["interfaces"],
        "verification": fam["verification"],
        "generation": {"isb": {"qemu_target": f"{name}-softmmu", "customasm": f"gen/isb/targets/{name}/{name}.cpu.asm",
                               "reference": rd}},
        "evolution": fam["evolution"],
        "provenance": {"oracle": {"value": f"{nid} vectors and Python integers", "evidence": "derived",
                                  "source": isa.NUMERIC_PATHS[nid]},
                       "extraction": f"Derived from {isa.FAMILY_PATH} by gen/isb/instantiate.py; do not edit.",
                       "evidence_state": "decided", "decided_by": fam["provenance"]["decided_by"]},
    }
    if name not in isa.instances(root):   # a new instance: wholly its parameter file (F-13)
        import hashlib
        ppath = isa.params_path(name, root)
        spec["structure"]["derived_from"]["parameters"] = ppath
        spec["structure"]["derived_from"]["parameters_sha256"] = hashlib.sha256((root / ppath).read_bytes()).hexdigest()
        spec["structure"]["parameters"].update({"radix": m["radix"], "storage_encoding": m["storage_encoding"],
                                                "address_bits": m["address_bits"]})
        spec["structure"]["host_layout"] = m["host"]
        if nid == "binary_integer" and p["digits"] == p["register_bits"] and p["digits"] in (32, 64):
            spec["semantics"]["reference_sources"] = [f"{rd}/{name}.c"]
        else:
            spec["semantics"]["reference_sources"] = [f"{rd}/{name}.c", f"{rd}/wm_word.c"]
        if nid == "positional":
            rep = isa.representation_of(m)
            spec["structure"]["parameters"].update({"alphabet": [rep.lo, rep.hi], "interpretation": rep.interpretation,
                                                    "overflow": rep.overflow})
        spec["semantics"]["oracle"] = (f"The independent Python oracle of {nid} (NUM-04), which is defined for any width; "
                                       "Python integers for the machine functions.")
        spec["substrate"]["register_widths"] = [{"digits": p["digits"], "register_bits": p["register_bits"]}]
    return yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=120)


def main(argv=None) -> int:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-015
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms"""
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--root", default=str(isa.ROOT))
    ap.add_argument("names", nargs="*")
    a = ap.parse_args(argv)
    root = Path(a.root)
    names = a.names or (list(isa.instances(root)) + list(isa.param_instances(root)))   # phase 5: the new instances too
    bad = 0
    for n in names:
        text = render(n, root)
        p = root / isa.instance_path(n)
        if a.check:
            if not p.exists() or p.read_text(encoding="utf-8") != text:
                print(f"DIFFERS {p.relative_to(root)}: not equal to its derivation from the family")
                bad = 1
            else:
                print(f"equal {p.relative_to(root)}")
        elif not p.exists() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
            print(f"wrote {p.relative_to(root)}")
    return bad



# ---------------------------------------------------------------- design elements of phases 3 and 4 (docs/build/02_DESIGN.md)
def check_unchanged(names: tuple = ("bwm", "twm")):
    """→ the files whose regenerated text differs from the committed text

    Errors and invariants: empty for bwm and twm (AD-06)
    Why a function of its own: the acceptance of M16 says the existing outputs do not change
    Traces: MRD REP-02, D18 | Design: DES-WM-INST-103
    Tested by: tests/isb/test_instantiate.py::test_existing_instances_unchanged
    """
    # The outputs that the generalisation to any width must leave alone (AD-06): the instance specification, the reference
    # C, the customasm definition and the QEMU target of each instance named. The binutils and GCC outputs are not in the
    # list: their changes for bwm and twm are designed (D-001, D-002, the Linux cases) and checked by their own tests.
    import gen_asm
    import gen_qemu
    import gen_ref
    root = isa.ROOT
    differ = []
    for n in names:
        texts = {isa.instance_path(n): render(n, root)}
        texts.update(gen_ref.render(n, root))
        texts.update(gen_asm.render(n, root))
        texts.update({f"gen/isb/targets/{n}/qemu/{rel}": text for rel, text in gen_qemu.files_for(isa.derive(n, root)).items()})
        for rel, text in sorted(texts.items()):
            f = root / rel
            if not f.is_file() or f.read_text(encoding="utf-8") != text:
                differ.append(rel)
    return differ



if __name__ == "__main__":
    sys.exit(main())
