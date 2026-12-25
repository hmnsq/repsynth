# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the generator of the instances of any radix (DES-REPR-109; MRD REP-02, D18). For each parameter
file in spec/reps/machine/params/radix/ it writes the instance specification (spec/reps/machine/<name>.yaml, by
instantiate.render) and the word library (spec/ref/machine_<name>/wm_word.h and wm_word.c, by wordlib.py, placed on
the instance's limbs). With --check it writes nothing and exits 1 when a file differs from its regeneration.

  python3 gen/isb/gen_radix.py [--check] [NAME ...]

What the instances of any radix get today, and what they do not (each with its work item): isa.RADIX_WORK_ITEMS.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import gen_ref  # noqa: E402
import instantiate  # noqa: E402
import isa  # noqa: E402
import wordlib  # noqa: E402


def outputs(name: str, root: Path = isa.ROOT) -> dict:
    """an instance of any radix -> {path: text} of everything generated for it

    Errors and invariants: refuses an instance that is not in the radix folder (the carried instances have their
    own generators, whose outputs must not change)
    Traces: MRD REP-02, REP-03, D18 | Design: DES-REPR-109
    Tested by: tests/isb/test_radix_instances.py::test_generated_files_current
    """
    if name not in isa.radix_instances(root):
        raise ValueError(f"{name}: not an instance of {isa.RADIX_DIR}")
    m = isa.derive(name, root)
    rep = isa.representation_of(m)
    pl = wordlib.placement(rep, m["host"]["limb_bits"])
    rd = isa.ref_dir(name)
    ref_h, ref_c = gen_ref.render_multi_limb_wrappers(
        m, is_wordlib=True, generator_name="repsynth.gen.isb.gen_radix"
    )
    return {isa.instance_path(name): instantiate.render(name, root),
            f"{rd}/wm_word.h": wordlib.emit_word_h(rep, pl),
            f"{rd}/wm_word.c": wordlib.emit_word_c(rep, pl),
            f"{rd}/{name}.h": ref_h,
            f"{rd}/{name}.c": ref_c}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("names", nargs="*")
    a = ap.parse_args(argv)
    bad = 0
    for name in a.names or sorted(isa.radix_instances()):
        for rel, text in outputs(name).items():
            p = isa.ROOT / rel
            if a.check:
                if not p.is_file() or p.read_text(encoding="utf-8") != text:
                    print(f"differs: {rel}")
                    bad += 1
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
                print(f"wrote {rel}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
