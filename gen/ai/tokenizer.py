# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""A tokeniser generated from a text_encoding specification (WP-F1).

The base vocabulary is the encoding's own codes (not Unicode, not raw bytes 0 to 255): token i < len(codes) is code
codes[i]. Byte-pair merges are then learned on corpus text encoded with the same table, so a model trained with it
sees the community's representation, and a change to the mapping table regenerates the tokeniser like any other layer.
Round trip is exact for any text the encoding covers; text it does not cover is refused (or substituted, as the
specification says) at encoding time, never silently dropped.

Format (JSON, deterministic): {"encoding": id, "encoding_sha256", "codes": [...], "merges": [[a, b], ...]}"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from gen.text.encoding import Table

VERSION = "repsynth.gen.ai.tokenizer 0.1.0"


class Tokenizer:
    def __init__(self, encoding_id: str, encoding_sha256: str, codes: list[int], merges: list[tuple[int, int]]):
        self.encoding_id, self.encoding_sha256 = encoding_id, encoding_sha256
        self.codes, self.merges = list(codes), [tuple(m) for m in merges]
        self.code_index = {c: i for i, c in enumerate(self.codes)}
        self.rank = {m: len(self.codes) + i for i, m in enumerate(self.merges)}
        self.parts = {i: (c,) for i, c in enumerate(self.codes)}
        for m, t in self.rank.items():
            self.parts[t] = self.parts[m[0]] + self.parts[m[1]]

    @property
    def vocab_size(self) -> int:
        return len(self.codes) + len(self.merges)

    def encode_codes(self, data: bytes) -> list[int]:
        try:
            ids = [self.code_index[b] for b in data]
        except KeyError as e:
            raise ValueError(f"code 0x{e.args[0]:02X} is not in encoding {self.encoding_id}")
        while len(ids) > 1:
            pairs = [(self.rank.get((a, b)), i) for i, (a, b) in enumerate(zip(ids, ids[1:])) if (a, b) in self.rank]
            if not pairs:
                break
            r, _ = min(pairs)
            out, i = [], 0
            pair = next(m for m, t in self.rank.items() if t == r)
            while i < len(ids):
                if i + 1 < len(ids) and (ids[i], ids[i + 1]) == pair:
                    out.append(r)
                    i += 2
                else:
                    out.append(ids[i])
                    i += 1
            ids = out
        return ids

    def decode_codes(self, ids: list[int]) -> bytes:
        return bytes(c for t in ids for c in self.parts[t])

    def encode(self, table: Table, text: str) -> list[int]:
        return self.encode_codes(table.encode(text))

    def decode(self, table: Table, ids: list[int]) -> str:
        return table.decode(self.decode_codes(ids))

    def to_json(self) -> str:
        return json.dumps({"generator": VERSION, "encoding": self.encoding_id, "encoding_sha256": self.encoding_sha256,
                           "codes": self.codes, "merges": [list(m) for m in self.merges]}, indent=1) + "\n"

    @classmethod
    def from_json(cls, text: str) -> "Tokenizer":
        d = json.loads(text)
        return cls(d["encoding"], d["encoding_sha256"], d["codes"], d["merges"])


def train(table: Table, corpus: list[str], merges: int) -> Tokenizer:
    """Byte-pair merges over the encoded corpus; ties broken by the lower pair, so training is deterministic."""
    codes = sorted(table.to_char)
    tok = Tokenizer(table.id, table.sha256, codes, [])
    seqs = [[tok.code_index[b] for b in table.encode(t)] for t in corpus]
    learned = []
    for _ in range(merges):
        counts = Counter(p for s in seqs for p in zip(s, s[1:]))
        if not counts:
            break
        pair, n = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if n < 2:
            break
        new = len(codes) + len(learned)
        learned.append(pair)
        for k, s in enumerate(seqs):
            out, i = [], 0
            while i < len(s):
                if i + 1 < len(s) and (s[i], s[i + 1]) == pair:
                    out.append(new)
                    i += 2
                else:
                    out.append(s[i])
                    i += 1
            seqs[k] = out
    return Tokenizer(table.id, table.sha256, codes, learned)
