# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-D1 acceptance test: runs lanes/hdl/core_sim.py; every result of the soft core equals the vector files."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class CoreSim(unittest.TestCase):
    def test_vectors_on_core(self):
        r = subprocess.run([sys.executable, str(ROOT / "lanes/hdl/core_sim.py"), "--cases", "24"], capture_output=True, text=True, timeout=2400)
        print(r.stdout, r.stderr[-2000:])
        self.assertEqual(r.returncode, 0)
        self.assertIn('"mismatches": 0', r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
