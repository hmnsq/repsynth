# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC4 paired tests (written, not run; the boot needs RC2 adopted and implemented in QEMU and RC3's toolchain).
Run: python3 -m unittest tests/isb/test_wmos.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lanes"))
import wmos  # noqa: E402


class Translate(unittest.TestCase):
    def test_usys_and_trampoline_subset(self):
        out = wmos.translate_asm("fork:\n li a7, SYS_fork\n ecall\n ret\n sd ra, 40(a0)\n ld sp, 8(a0)\n csrw sscratch, a0\n sret\n")
        self.assertIn("li r8, SYS_fork", out)
        self.assertIn("jalr r0, 0(r15)", out)
        self.assertIn("st r15, 40(r1)", out)
        self.assertIn("ld r14, 8(r1)", out)
        self.assertIn("mret", out)

    def test_unknown_instruction_refused(self):
        with self.assertRaises(ValueError):
            wmos.translate_asm(" amoswap.w a0, a1, (a2)\n")


class Boot(unittest.TestCase):
    @unittest.skipUnless((wmos.W / "xv6-tree/kernel/kernel").exists(), "xv6 not built for a word machine yet")
    def test_shell(self):
        out = wmos.boot("bwm", wmos.W / "xv6-tree")
        self.assertIn("xv6 kernel is booting", out)
        self.assertIn("$ ", out)
        self.assertIn("hi", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
