# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-F1 and WP-F2 acceptance: the tokeniser round-trips exactly and follows the mapping table (A and B swap their
codes, the token sequence follows); a smoke run of the harness writes a dataset, checkpoint and evaluation record with
the training loss falling."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gen.ai.tokenizer import Tokenizer, train  # noqa: E402
from gen.text.encoding import load  # noqa: E402
sys.path.insert(0, str(ROOT / "lanes/ai"))
import harness  # noqa: E402

SPEC = ROOT / "spec/reps/text/swap_ab.yaml"
TEXTS = [f"A bad ball {i}: Bob and Abe bake a big banana bread at {i} o'clock.\n" * 3 for i in range(30)]


class Tok(unittest.TestCase):
    def test_roundtrip_and_reload(self):
        t = load(SPEC)
        tok = train(t, TEXTS, 40)
        self.assertGreater(len(tok.merges), 10)
        for s in TEXTS[:5] + ["ABBA abba", ""]:
            self.assertEqual(tok.decode(t, tok.encode(t, s)), s)
        again = Tokenizer.from_json(tok.to_json())
        self.assertEqual(again.encode(t, TEXTS[0]), tok.encode(t, TEXTS[0]))
        self.assertLess(len(tok.encode(t, TEXTS[0])), len(TEXTS[0]))

    def test_follows_mapping(self):
        t = load(SPEC)
        tok = train(t, [], 0)
        self.assertEqual(tok.decode_codes(tok.encode(t, "A")), b"\x42")


class Harness(unittest.TestCase):
    def test_smoke(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "c").mkdir()
            for i, s in enumerate(TEXTS):
                (d / "c" / f"{i:02d}.txt").write_text(s)
            (d / "c" / "zz.txt").write_text("café\n")      # not encodable: skipped and listed
            rec = harness.run(type("A", (), {"spec": str(SPEC), "corpus": str(d / "c"), "out": str(d / "o"), "steps": 60, "merges": 32,
                                             "backend": "numpy", "init": "scratch"})())
            self.assertLess(rec["train_loss_last"], rec["train_loss_first"])
            self.assertTrue((d / "o/checkpoint.npz").exists() and (d / "o/eval.json").exists())
            ds = json.loads((d / "o/dataset.json").read_text())
            self.assertEqual(len(ds["skipped"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
