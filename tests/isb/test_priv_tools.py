# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""G1 priv_tools paired tests (written, not run). Run: python3 -m unittest tests/isb/test_priv_tools.py -v"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import priv  # noqa: E402
import priv_tools  # noqa: E402


class PrivTools(unittest.TestCase):
    def test_rows_equal_allocated_opcodes(self):
        for n in ("bwm", "twm"):
            p = priv.derive_priv(n)
            rows = priv_tools.opcode_rows(p, p)
            want = {i["name"]: i["opcode"] for i in p["instructions"] if i.get("privileged")}
            got = {re.search(r'"(\w+)"', r).group(1): int(r.split(",")[2]) for r in rows}
            self.assertEqual(got, want)
            self.assertTrue(all(f"{n.upper()}_FMT_" in r for r in rows))

    def test_pattern_names_unique(self):
        t = priv_tools.gcc_patterns(priv.derive_priv("bwm"))
        names = re.findall(r'\(define_insn "(\w+)"', t)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {"csr_read", "csr_write", "mret"})


if __name__ == "__main__":
    unittest.main()
