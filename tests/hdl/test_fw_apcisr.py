# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC5 paired test (written, not run): the three APCISR rows printed by the soft core equal the native probe's rows
for the same text, byte for byte. Needs lanes/hdl/core_sim.py's model (.cache/core/obj_dir/sim) and the chintamani
clone. Run: python3 -m unittest tests/hdl/test_fw_apcisr.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/hdl/core/fw_apcisr"))
import build  # noqa: E402


class FirmwareConsole(unittest.TestCase):
    def test_rows_equal_native(self):
        for text in ("नमस्ते", "क्षत्रिय", "हिन्दी"):
            self.assertEqual(build.run(build.build_fw(text)), build.native(text), text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
