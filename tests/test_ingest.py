# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC7 paired tests (written, not run). The boundary test runs anywhere; the round trips run only after the author
releases ingestion (REPSYNTH_INGEST=released). Run: python3 -m unittest tests/test_ingest.py -v"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lanes"))
import ingest  # noqa: E402


class Boundary(unittest.TestCase):
    def test_refuses_until_released(self):
        if os.environ.get("REPSYNTH_INGEST") == "released":
            self.skipTest("released")
        with self.assertRaises(ingest.BoundaryClosed):
            ingest.burp_ingest("coreutils", "hindi")

    def test_compare_trees(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            (Path(a) / "x").write_text("1")
            (Path(b) / "x").write_text("1")
            self.assertTrue(ingest.compare_trees(Path(a), Path(b)).identical)
            (Path(b) / "x").write_text("2")
            self.assertEqual(ingest.compare_trees(Path(a), Path(b)).differing, ["x"])


@unittest.skipUnless(os.environ.get("REPSYNTH_INGEST") == "released", "ingestion boundary closed")
class RoundTrip(unittest.TestCase):
    def test_round_trip_and_build(self):
        for pkg in ingest.SOURCES:
            for lang in ("hindi", "tamil", "urdu"):
                self.assertEqual(ingest.burp_ingest(pkg, lang).exit, 0)
                rev = ingest.burp_reverse(pkg, lang)
                self.assertTrue(ingest.compare_trees(ingest.fetch(pkg), rev.out).identical, (pkg, lang))
        self.assertEqual(ingest.build_after("coreutils", "hindi"), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
