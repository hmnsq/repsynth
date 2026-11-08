# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Paired tests for the D-001 and D-002 fixes (written, not run). Run: python3 -m unittest tests/isb/test_defects_d001_d002.py -v
D-001: the generated gas parses and the disassembler prints imm(ra). D-002: the GCC port prints off(reg).
The full proof is rc3-tools (assemble 'ld r3, 8(r5)' with <m>-elf-as and compare with isa.encode)."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Fixes(unittest.TestCase):
    def test_generated_text(self):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/binutils/gen_binutils.py")], check=True)
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        for m in ("bwm", "twm"):
            tc = (ROOT / f"gen/isb/binutils/out/{m}/gas/config/tc-{m}.c").read_text()
            dis = (ROOT / f"gen/isb/binutils/out/{m}/opcodes/{m}-dis.c").read_text()
            cc = (ROOT / f"gen/isb/gcc/out/{m}/gcc/config/{m}/{m}.cc").read_text()
            self.assertIn('!strcmp (tok, "imm(ra)")', tc)
            self.assertIn('"%ld(r%d)"', dis)
            self.assertIn('"0(%s)"', cc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
