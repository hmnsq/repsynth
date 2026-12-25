# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Script-lane generators as nodes of the dependency graph (DEP-01 to DEP-03; P6.3, DEP-05 case (b)).

One node per script specification (the P1.6 extraction of APCISR's Devanagari chart and every candidate the
derivation wrote under spec/reps/script/candidates): it writes APCISR's own table headers for that
specification into gen/script/headers/<id>/. The node reads the specification only through the recording
accessor, at its declared pointers, and writes a file only when its bytes change (restat), so a change to one
grid rule regenerates that script's headers and nothing else."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from repsynth.records import ROOT

SPEC_DIR = "spec/reps/script"
GEN_FILE = "gen/script/apcisr.py"
LANE_FILE = "repsynth/lanes/graph_script.py"
OUT = "gen/script/headers"
READS = ["/identity/id", "/identity/title", "/encoding", "/structure"]


def spec_files(root: Path = ROOT) -> list[Path]:
    d = root / SPEC_DIR
    return sorted(d.glob("*.yaml")) + sorted((d / "candidates").glob("*.yaml"))


def _load(p: Path) -> dict:
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def _outputs(sid: str, candidate: bool) -> list[str]:
    outs = [f"{OUT}/{sid}/apcisr.h"]
    return outs + [f"{OUT}/{sid}/cisr2asc.h"] if candidate else outs


def nodes(root: Path = ROOT):
    from repsynth.graph import Node
    out = []
    for p in spec_files(root):
        spec = _load(p)
        sid = spec["identity"]["id"]
        cand = "candidates" in p.parts
        nid = f"script:{sid}:headers"
        outs = _outputs(sid, cand)
        out.append(Node(nid, sid, list(READS), [GEN_FILE, LANE_FILE, str(p.relative_to(root))], outs,
                        ["python3", "-m", "repsynth", "gen-one", nid], kind="script",
                        edges=[("implements", o, f"{sid}#/encoding") for o in outs]))
    return out


def generate(sid: str, root: Path = ROOT) -> list[str]:
    """Write the headers of one script specification; returns the paths whose bytes changed."""
    from repsynth.accessor import Accessor
    from repsynth.software import write_if_changed
    from gen.script import apcisr
    p = next((q for q in spec_files(root) if _load(q)["identity"]["id"] == sid), None)
    if p is None:
        raise KeyError(f"no script specification {sid}")
    spec = _load(p)
    acc = Accessor(spec, READS, f"script:{sid}:headers")
    view = {"identity": {"id": acc("/identity/id"), "title": acc("/identity/title")}, "encoding": acc("/encoding"), "structure": acc("/structure")}
    sha = hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    t = apcisr.table_model(view, sha)
    d = root / OUT / sid
    d.mkdir(parents=True, exist_ok=True)
    written = []
    if write_if_changed(d / "apcisr.h", apcisr.emit_apcisr_h(t)):
        written.append(f"{OUT}/{sid}/apcisr.h")
    if t["glyph_tables"] is not None and write_if_changed(d / "cisr2asc.h", apcisr.emit_cisr2asc_h(t)):
        written.append(f"{OUT}/{sid}/cisr2asc.h")
    return written


def gen_one(node_id: str, root: Path = ROOT) -> bool:
    if not node_id.startswith("script:") or not node_id.endswith(":headers"):
        return False
    generate(node_id.split(":")[1], root)
    return True
