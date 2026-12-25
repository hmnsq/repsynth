# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""AyeHandSum codec generators as nodes of the dependency graph (DEP-01 to DEP-03; P2.2, DEP-05 change (a)).

One node per pinned alphabet: it reads /identity/id, /identity/version and /encoding/alphabets/<i> through the
recording accessor and writes that alphabet's C, Python and JavaScript codec (gen/ayehandsum/codec.py) only when
the bytes change. Alphabets the specification lists as not established (fetched from the network at run time)
get no node."""
from __future__ import annotations

from pathlib import Path

import yaml

from repsynth.records import ROOT

SPEC = "spec/reps/numeric/ayehandsum.yaml"
GEN_FILE = "gen/ayehandsum/codec.py"
LANE_FILE = "repsynth/lanes/graph_ayehandsum.py"


def _spec(root: Path = ROOT) -> dict:
    return yaml.safe_load((root / SPEC).read_text(encoding="utf-8"))


def alphabets(root: Path = ROOT) -> list[tuple[int, str]]:
    return [(i, a["alphabet"]) for i, a in enumerate(_spec(root)["encoding"]["alphabets"]) if "symbols_by_index" in a]


def nodes(root: Path = ROOT):
    from repsynth.graph import Node
    from gen.ayehandsum import codec
    out = []
    for i, a in alphabets(root):
        nid = f"ayehandsum:{a}"
        outs = codec.outputs(a)
        out.append(Node(nid, "ayehandsum", codec.reads_for(i), [GEN_FILE, LANE_FILE], outs,
                        ["python3", "-m", "repsynth", "gen-one", nid], kind="software",
                        edges=[("implements", o, f"ayehandsum#/encoding/alphabets/{i}") for o in outs]))
    return out


def generate(alpha: str, root: Path = ROOT) -> list[str]:
    from repsynth.accessor import Accessor
    from repsynth.software import write_if_changed
    from gen.ayehandsum import codec
    spec = _spec(root)
    i = next(i for i, a in alphabets(root) if a == alpha)
    acc = Accessor(spec, codec.reads_for(i), f"ayehandsum:{alpha}")
    written = []
    for path in codec.outputs(alpha):
        p = root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        if write_if_changed(p, codec.EMIT[p.suffix](acc, i)):
            written.append(path)
    return written


def gen_one(node_id: str, root: Path = ROOT) -> bool:
    if not node_id.startswith("ayehandsum:"):
        return False
    generate(node_id.split(":", 1)[1], root)
    return True
