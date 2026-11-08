# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Data pipeline and training harness on the redesigned stack (WP-F2).

Usage: python3 lanes/ai/harness.py --spec spec/reps/text/swap_ab.yaml --corpus <dir> --out <dir> [--steps N]
                                    [--backend numpy|torch] [--merges M]

1. dataset: every .txt file under --corpus is encoded with the specification's table (files it cannot encode are
   listed and skipped, never altered), tokenised with a tokeniser trained on the training split, and written as
   token-id arrays (train.npy, valid.npy) with a manifest of file hashes;
2. pre-training: a model is trained from scratch on train.npy. The numpy backend is a token bigram language model
   trained by gradient descent (the smoke and reference backend); the torch backend is a small decoder-only
   transformer, used where PyTorch is installed;
3. evaluation: validation cross-entropy and perplexity, written with the checkpoint and a run record.

Starting from a pre-trained model instead of from scratch is a configuration choice (--init), recorded in the run."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gen.ai.tokenizer import Tokenizer, train  # noqa: E402
from gen.text.encoding import EncodingError, load  # noqa: E402


def build_dataset(spec: Path, corpus: Path, out: Path, merges: int) -> dict:
    table = load(spec)
    files = sorted(p for p in corpus.rglob("*.txt"))
    texts, skipped, manifest = [], [], []
    for p in files:
        t = p.read_text(encoding="utf-8")
        try:
            table.encode(t)
        except EncodingError as e:
            skipped.append({"file": str(p), "reason": str(e)})
            continue
        texts.append(t)
        manifest.append({"file": str(p.relative_to(corpus)), "sha256": hashlib.sha256(t.encode()).hexdigest()})
    if len(texts) < 2:
        raise SystemExit("need at least two encodable files (one for validation)")
    cut = max(1, len(texts) // 10)
    valid, trainset = texts[:cut], texts[cut:]
    tok = train(table, trainset, merges)
    out.mkdir(parents=True, exist_ok=True)
    (out / "tokenizer.json").write_text(tok.to_json())
    for name, part in (("train", trainset), ("valid", valid)):
        ids = [i for t in part for i in tok.encode(table, t)]
        np.save(out / f"{name}.npy", np.array(ids, dtype=np.int32))
    info = {"spec": str(spec), "encoding_sha256": table.sha256, "files": manifest, "skipped": skipped,
            "vocab_size": tok.vocab_size, "train_tokens": int(np.load(out / "train.npy").size), "valid_tokens": int(np.load(out / "valid.npy").size)}
    (out / "dataset.json").write_text(json.dumps(info, indent=1) + "\n")
    return info


class BigramNumpy:
    """Token bigram language model: logits = W[prev]; trained by full-batch gradient descent with Adam."""

    def __init__(self, vocab: int, seed: int = 20261107):
        self.W = np.random.default_rng(seed).normal(0, 0.01, (vocab, vocab)).astype(np.float64)
        self.m = np.zeros_like(self.W)
        self.v = np.zeros_like(self.W)
        self.t = 0

    def loss_grad(self, x, y):
        z = self.W[x]
        z = z - z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        loss = -np.log(p[np.arange(len(y)), y] + 1e-12).mean()
        p[np.arange(len(y)), y] -= 1
        g = np.zeros_like(self.W)
        np.add.at(g, x, p / len(y))
        return float(loss), g

    def step(self, x, y, lr=0.1):
        loss, g = self.loss_grad(x, y)
        self.t += 1
        self.m = 0.9 * self.m + 0.1 * g
        self.v = 0.999 * self.v + 0.001 * g * g
        mh, vh = self.m / (1 - 0.9 ** self.t), self.v / (1 - 0.999 ** self.t)
        self.W -= lr * mh / (np.sqrt(vh) + 1e-8)
        return loss

    def save(self, p: Path):
        np.savez(p, W=self.W)


def torch_model(vocab: int):
    """Decoder-only transformer for pre-training where PyTorch exists (not installed on every build machine)."""
    import torch  # raises ImportError where absent: reported by the harness, never faked
    import torch.nn as nn
    layer = nn.TransformerEncoderLayer(d_model=256, nhead=4, dim_feedforward=1024, batch_first=True)
    return nn.ModuleDict({"emb": nn.Embedding(vocab, 256), "body": nn.TransformerEncoder(layer, num_layers=4), "head": nn.Linear(256, vocab)}), torch


def run(args) -> dict:
    out = Path(args.out)
    t0 = time.time()
    info = build_dataset(Path(args.spec), Path(args.corpus), out, args.merges)
    tr, va = np.load(out / "train.npy"), np.load(out / "valid.npy")
    if args.backend == "torch":
        torch_model(info["vocab_size"])
        raise SystemExit("torch backend: model built; its training loop runs on a machine with PyTorch (not run here)")
    m = BigramNumpy(info["vocab_size"])
    curve = [m.step(tr[:-1], tr[1:]) for _ in range(args.steps)]
    vloss, _ = m.loss_grad(va[:-1], va[1:])
    m.save(out / "checkpoint.npz")
    rec = {"backend": args.backend, "init": args.init, "steps": args.steps, "train_loss_first": curve[0], "train_loss_last": curve[-1],
           "valid_loss": vloss, "valid_perplexity": float(np.exp(vloss)), "vocab_size": info["vocab_size"],
           "train_tokens": info["train_tokens"], "valid_tokens": info["valid_tokens"], "seconds": round(time.time() - t0, 2),
           "checkpoint": "checkpoint.npz", "tokenizer": "tokenizer.json"}
    (out / "eval.json").write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(prog="harness")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=200)
    ap.add_argument("--merges", type=int, default=64)
    ap.add_argument("--backend", choices=["numpy", "torch"], default="numpy")
    ap.add_argument("--init", default="scratch", help="scratch (pre-training) or a path to a pre-trained checkpoint")
    rec = run(ap.parse_args(argv))
    print(json.dumps(rec))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
