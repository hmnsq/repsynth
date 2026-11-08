# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC2 paired tests (written, not run in the design round). Run: python3 -m unittest tests/isb/test_priv.py -v"""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402
import priv  # noqa: E402


class Priv(unittest.TestCase):
    def test_base_family_unchanged(self):
        for n in ("bwm", "twm"):
            base = isa.derive(n)
            ext = priv.derive_priv(n)
            self.assertEqual(ext["instructions"][:len(base["instructions"])], base["instructions"])
            self.assertTrue(all(i.get("privileged") for i in ext["instructions"][len(base["instructions"]):]))

    def test_opcodes_free_and_unique(self):
        ext = priv.derive_priv("twm")
        ops = [i["opcode"] for i in ext["instructions"]]
        self.assertEqual(len(ops), len(set(ops)))
        self.assertTrue(all(50 <= i["opcode"] <= 63 for i in ext["instructions"] if i.get("privileged")))

    def test_planted_clash_refused(self):
        m = isa.derive("bwm")
        m = copy.deepcopy(m)
        m["instructions"] += [{"name": f"x{k}", "opcode": k} for k in range(50, 60)]
        with self.assertRaises(priv.PrivError):
            priv.allocate_opcodes(priv.load(), m)

    def test_csr_numbers_unique(self):
        nums = [c["number"] for c in priv.load()["csrs"]]
        self.assertEqual(len(nums), len(set(nums)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
