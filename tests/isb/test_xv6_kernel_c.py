# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""G4 paired tests (written, not run). Text checks here; unit tests of devintr and timer_arm are in C under
tests/os/xv6/ and are compiled by the verifier with the host gcc. Run: python3 -m unittest tests/isb/test_xv6_kernel_c.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PORT = ROOT / "gen/isb/os/xv6"
sys.path.insert(0, str(ROOT / "gen/os"))
import contract  # noqa: E402


class KernelC(unittest.TestCase):
    def test_timer_addresses_equal_contract(self):
        t = (PORT / "timer.c").read_text()
        for n in ("bwm", "twm"):
            mc = contract.machine_contract(n)
            self.assertIn(f"0x{mc['devices']['mtime']:08X}UL", t)
            self.assertIn(f"0x{mc['devices']['mtimecmp']:08X}UL", t)

    def test_devintr_timer_cause(self):
        t = (PORT / "trap.c").read_text()
        self.assertIn("#define CAUSE_TIMER       7", t)
        self.assertIn("#define CAUSE_ECALL_U     8", t)
        self.assertRegex(t, r"return 2;")
        self.assertIn("timer_arm (TIMER_INTERVAL)", t)

    def test_start_sets_vector_and_timer(self):
        t = (PORT / "start.c").read_text()
        for s in ("w_stvec ((uint64) kernelvec)", "w_satp (0)", "timer_arm (", "main ();"):
            self.assertIn(s, t)

    def test_linker_and_makefile(self):
        ld = (PORT / "kernel.ld").read_text()
        self.assertIn("ENTRY( _entry )", ld)
        self.assertIn(". = 0x0;", ld)
        mk = (PORT / "Makefile.patch").read_text()
        self.assertIn("TOOLPREFIX = $(WM)-elf-", mk)
        self.assertIn("-march=%", mk)

    def test_every_file_has_notice(self):
        for f in ("trap.c", "start.c", "timer.c", "kernel.ld", "Makefile.patch"):
            self.assertIn("SPDX-License-Identifier", (PORT / f).read_text())

    def test_apply_port_copies_new_files(self):
        w = (ROOT / "lanes/wmos.py").read_text()
        for f in ("trap.c", "start.c", "timer.c", "kernel.ld", "Makefile.patch"):
            self.assertIn(f, w)


if __name__ == "__main__":
    unittest.main()
