# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""OpenOCD Romenagri layer (written, not run). The rig test: source the generated file in OpenOCD with a halted target,
run rn_pc, rn_mdw and rn_text. Run: python3 -m unittest tests/debug/test_openocd_names.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gen/debug"), str(ROOT)]
import openocd_names  # noqa: E402
from gen.text import encoding  # noqa: E402


class OpenocdNames(unittest.TestCase):
    def test_tcl_text(self):
        t = encoding.load(ROOT / "spec/reps/text/swap_ab.yaml")
        syms = [(0x100, "mukhya"), (0x200, "ganana")]
        out = openocd_names.tcl(syms, {"mukhya": "मुख्य"}, t)
        self.assertIn("set rn_addrs [list 0x100 0x200]", out)
        self.assertIn("{मुख्य}", out)
        for proc in ("proc rn_sym", "proc rn_pc", "proc rn_mdw", "proc rn_text"):
            self.assertIn(proc, out)
        self.assertIn("SPDX-License-Identifier", out)

    def test_brace_quoting(self):
        self.assertEqual(openocd_names._tcl("a{b}"), "{a\\{b\\}}")


if __name__ == "__main__":
    unittest.main()
