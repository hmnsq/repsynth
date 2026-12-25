# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Gap 1 paired tests (written, not run). Text checks; the QEMU build and boot are the laptop tests in
docs/LAPTOP_TESTS.md (REPSYNTH_PRIV=1 python3 -m repsynth isb qemu). Run: python3 -m unittest tests/isb/test_priv_qemu_target.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import priv_qemu_target as t  # noqa: E402


class Overlay(unittest.TestCase):
    def test_files(self):
        for n in ("bwm", "twm"):
            o = t.overlay(n)
            for f in ("cpu.h", "insn.decode", "translate.c", "helper.h", "op_helper.c", "csr.c", "meson.build", "cpu.c"):
                self.assertIn(f"target/{n}/{f}", o)
            self.assertIn(f"hw/{n}/board.c", o)

    def test_cpu_c_edits(self):
        c = t.overlay("bwm")["target/bwm/cpu.c"]
        self.assertEqual(c.count("static bool bwm_cpu_tlb_fill("), 1)
        self.assertIn("CPU_INTERRUPT_HARD", c)
        self.assertIn("env->mode = 3;", c)
        self.assertIn("mode == 3 ? 0 : 1", c)

    def test_board_clint_and_property(self):
        b = t.overlay("twm")["hw/twm/board.c"]
        self.assertIn("#define TWM_CLINT_BASE 0x2000000", b)
        self.assertIn('"priv"', b)
        # changed in phase 5 (DES-WM-QEMU-107): the CLINT holds CPU line 0 instead of calling cpu_interrupt itself
        self.assertIn("qemu_set_irq(twm_clint.irq, 1)", b)

    def test_meson_adds_csr(self):
        self.assertIn("'csr.c'", t.overlay("bwm")["target/bwm/meson.build"])

    def test_bootinfo_agrees_with_contract(self):
        sys.path.insert(0, str(ROOT / "gen/os"))
        import contract
        self.assertEqual(t.BOOTINFO_OFFSET, contract.BOOTINFO_OFFSET)
        self.assertEqual(t.BOOTINFO_MAGIC, contract.BOOTINFO_MAGIC)
        b = t.overlay("bwm")["hw/bwm/board.c"]
        self.assertIn("BWM_RAM_BASE + 0xFFF000", b)
        self.assertIn(f"0x{contract.BOOTINFO_MAGIC:X}ULL", b)

    def test_missing_anchor(self):
        with self.assertRaises(t.OverlayError):
            t._sub("x", "y", "z", "f")


if __name__ == "__main__":
    unittest.main()
