# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC8 paired tests (written, not run). Run: python3 -m unittest tests/test_registry.py -v"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "orchestration"))
import handoff_tests  # noqa: E402


class Registry(unittest.TestCase):
    def setUp(self):
        self.reg = handoff_tests.load(ROOT / "tests/registry.yaml")

    def test_every_entry_complete(self):
        for t in self.reg["tests"]:
            for k in ("id", "component", "command", "expected", "verifier", "state"):
                self.assertTrue(t.get(k), (t.get("id"), k))

    def test_author_never_verifies(self):
        bad = {"tests": [{"id": "x", "verifier": "Darkknight"}]}
        with self.assertRaises(ValueError):
            handoff_tests.assign(bad)

    def test_emit_and_collect(self):
        with tempfile.TemporaryDirectory() as d:
            paths = handoff_tests.emit_tasks(handoff_tests.assign(self.reg), Path(d), "0" * 64, self.reg["protocol"])
            text = paths[0].read_text()
            self.assertIn("SHA-256 " + "0" * 64, text)
            self.assertIn("Protocol:", text)
            (Path(d) / "verify-baron-result.md").write_text("rc2-priv: passed\nrc7-boundary: failed\n")
            self.assertEqual(handoff_tests.collect(Path(d)), {"rc2-priv": "passed", "rc7-boundary": "failed"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
