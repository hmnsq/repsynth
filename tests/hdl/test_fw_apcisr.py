# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC5 paired test (written, not run): the three APCISR rows printed by the soft core equal the native probe's rows
for the same text, byte for byte. Needs lanes/hdl/core_sim.py's model (.cache/core/obj_dir/sim) and the chintamani
clone. Run: python3 -m unittest tests/hdl/test_fw_apcisr.py -v"""
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gen/hdl/core/fw_apcisr"))
import build  # noqa: E402
from gen.script import refs  # noqa: E402


def _missing_preconditions() -> list[str]:
    missing: list[str] = []
    try:
        refs.apcisr_src(ROOT)
    except FileNotFoundError:
        missing.append("chintamani clone (hindawiai__chintamani/APCISR/acii2csr.c) absent under .cache")
    for tool in ("riscv64-unknown-elf-gcc", "riscv64-unknown-elf-objcopy", "verilator"):
        if not shutil.which(tool):
            missing.append(f"{tool} not on PATH")
    for rel in (".cache/core/obj_dir/sim", ".cache/core/start.S"):
        if not (ROOT / rel).is_file():
            missing.append(f"{rel} absent")
    return missing


class FirmwareConsole(unittest.TestCase):
    def test_rows_equal_native(self):
        missing = _missing_preconditions()
        if missing:
            self.skipTest("missing precondition(s): " + "; ".join(missing))
        for text in ("नमस्ते", "क्षत्रिय", "हिन्दी"):
            self.assertEqual(build.run(build.build_fw(text)), build.native(text), text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
