# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Expected divergence (P3.6, DEP-06): derived builds of legacy assets with deliberate changes.

Usage: python3 -m repsynth divergence [<id> ...]     (sets in spec/divergence/*.yaml)

For each set: the deliberate change is applied to the specification in memory, APCISR is built from an export with
the generated table (the clone is never touched), and the derived build and the unmodified oracle build render the
same corpus (Romenagri's uni2acii feeds both). Conformance passes when the lines whose renditions differ are
exactly the expected-divergence set, and fails on any other difference. A negative control rebuilds with one more,
undeclared change (the second chart entry's madhya lipik cell) and must fail: the gate is shown refusing."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

import yaml

from ..records import ROOT, utc_now, write_record, write_status

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SETS = ROOT / "spec" / "divergence"
WORK = ROOT / ".cache" / "divergence"


def _set_ptr(doc, ptr: str, value):
    parts = [int(p) if p.isdigit() else p for p in ptr.strip("/").split("/")]
    for p in parts[:-1]:
        doc = doc[p]
    doc[parts[-1]] = value


def _build(spec: dict, tag: str) -> dict:
    """Build APCISR natively with the table of `spec` and APCISR's own glyph tables."""
    from gen.script import apcisr, build
    hdir = WORK / tag / "headers"
    hdir.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    (hdir / "apcisr.h").write_text(apcisr.emit_apcisr_h(apcisr.table_model(spec, sha)))
    own = WORK / "_own"
    if not (own / "APCISR" / "cisr2asc.h").exists():
        build.export(ROOT, "APCISR", own)
    shutil.copyfile(own / "APCISR" / "cisr2asc.h", hdir / "cisr2asc.h")
    return build.build_native(ROOT, f"_div_{tag}", hdir)


def _apcisr(b: dict, enc):
    from conformance.runners.script import runner as R
    o = b["outputs"]
    return R.Apcisr(Path(o["apcisr_probe"]), Path(o["acii2csr"]), None, enc, {"urdha": 0x20, "madhya": 0x20, "nimna": 0x20}, ROOT)


def check(sid: str) -> dict:
    from gen.script import build
    from conformance.runners.script import runner as R
    d = yaml.safe_load((SETS / f"{sid}.yaml").read_text(encoding="utf-8"))
    base = yaml.safe_load((ROOT / d["change"]["spec"]).read_text(encoding="utf-8"))
    rb = build.build_romenagri(ROOT)
    enc = R.Encoder("uni2acii", uni2acii=Path(rb["outputs"]["uni2acii"]))
    corpus = d["corpus"]
    lines = enc.encode_many(corpus)
    expected = {t for t, e in zip(corpus, lines) if bytes.fromhex(d["expected_divergence"]["acii_contains"]) in e}

    def observed(spec, tag):
        ref = _apcisr(build.build_native(ROOT, "_div_oracle", None), enc).run_probe(lines)
        b = _build(spec, tag)
        if not b["ok"]:
            raise RuntimeError(f"derived build {tag} failed: {b['make']}")
        got = _apcisr(b, enc).run_probe(lines)
        return {t for t, x, y in zip(corpus, ref, got) if x != y}, b["export"]["unchanged"]

    changed = copy.deepcopy(base)
    _set_ptr(changed, d["change"]["pointer"], d["change"]["to"])
    obs, unchanged = observed(changed, sid)
    res = {"id": sid, "expected": sorted(expected), "observed": sorted(obs), "pass": obs == expected, "clone_unchanged": unchanged}
    # negative control: one undeclared change more must fail the same set
    neg = copy.deepcopy(changed)
    gt = neg["encoding"]["grid_table"] if "grid_table" in neg.get("encoding", {}) else neg["structure"]["grid_table"]
    g = gt[1]["grid"]
    if isinstance(g[0], list):
        g[1][1] = (int(g[1][1]) % 120) + 1
    else:
        g[4] = (int(g[4]) % 120) + 1
    nobs, _ = observed(neg, sid + "_negative")
    res["negative_control"] = {"undeclared_change": "second chart entry, madhya lipik cell", "observed": sorted(nobs), "refused": nobs != expected}
    return res


def run(ctx) -> int:
    ap = argparse.ArgumentParser(prog="repsynth divergence")
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    ids = a.ids or [p.stem for p in sorted(SETS.glob("*.yaml"))]
    t0 = utc_now()
    results = []
    for sid in ids:
        try:
            results.append(check(sid))
        except Exception as e:
            results.append({"id": sid, "pass": False, "error": f"{type(e).__name__}: {e}"[:600]})
    out = ROOT / "reports" / "divergence.json"
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ok = all(r.get("pass") and r.get("clone_unchanged") and r.get("negative_control", {}).get("refused") for r in results)
    rec = write_record("P3.6", "divergence", "python3 -m repsynth divergence", 0 if ok else 1, started_utc=t0, outputs=[out], results={"cases": results}, state="done" if ok else "failed")
    write_status("P3.6", "done" if ok else "failed", [str(rec.relative_to(ROOT))],
                 "Each derived build's observed differences equal its expected-divergence set, and a planted undeclared change is refused." if ok
                 else "See reports/divergence.json.")
    for r in results:
        print(json.dumps({k: r.get(k) for k in ("id", "pass", "expected", "observed", "error")}, ensure_ascii=False))
        if "negative_control" in r:
            print("negative control refused:", r["negative_control"]["refused"])
    return 0 if ok else 1
