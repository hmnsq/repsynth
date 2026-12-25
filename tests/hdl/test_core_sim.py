# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""WP-D1 acceptance test: runs lanes/hdl/core_sim.py; every result of the soft core equals the vector files."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _missing_preconditions() -> list[str]:
    missing: list[str] = []
    for tool in ("riscv64-unknown-elf-gcc", "riscv64-unknown-elf-objcopy", "verilator"):
        if not shutil.which(tool):
            missing.append(f"{tool} not on PATH")
    for rel in (".cache/picorv32/picorv32.v", "gen/insn/out/balanced_ternary/xayebt.h"):
        if not (ROOT / rel).is_file():
            missing.append(f"{rel} absent")
    return missing


class CoreSim(unittest.TestCase):
    def test_vectors_on_core(self):
        missing = _missing_preconditions()
        if missing:
            self.skipTest("missing precondition(s): " + "; ".join(missing))
        r = subprocess.run([sys.executable, str(ROOT / "lanes/hdl/core_sim.py"), "--cases", "24"], capture_output=True, text=True, timeout=2400)
        print(r.stdout, r.stderr[-2000:])
        self.assertEqual(r.returncode, 0)
        self.assertIn('"mismatches": 0', r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
