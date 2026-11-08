# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Software builds of the legacy assets and the new specification codecs (P2.2; GEN-01, GEN-02).

Usage: python3 -m repsynth legacy [--skip-legacy]

1. Unmodified legacy builds: APCISR (hindawiai/chintamani APCISR/, its own Makefile natively and the wasi-libc
   WebAssembly build of gen/script/build.py with APCISR's own headers) and Romenagri's converter (its Makefile
   target `unicode`). Each build works on a `git archive` export; the clone's commit and tree are recorded before
   and after and must be unchanged.
2. Generated codecs for the new specifications: the AyeHandSum codec of every pinned alphabet, generated through
   the graph nodes (repsynth/lanes/graph_ayehandsum.py), built natively (gcc) and for WebAssembly (clang,
   wasm32-wasi), and imported in Python; each build encodes the oracle's corpus digests and must reproduce the
   oracle's encodings and decode them back. The numeric specifications' generated C, WebAssembly and Python are
   P2.1 and P2.3 (repsynth conform --lane software).

Acceptance (Build Plan): every build succeeds, and every legacy tree hash is unchanged after it."""
from __future__ import annotations

import argparse
import importlib
import json
import subprocess
import sys
from pathlib import Path

from ..records import ROOT, utc_now, write_record, write_status

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

WORK = ROOT / ".cache" / "legacy"
RUNNER = ROOT / "conformance/runners/ayehandsum/ahs_main.c"


def legacy_builds() -> dict:
    from gen.script import build
    res = {}
    for name, fn in (("apcisr_native", lambda: build.build_native(ROOT, "_legacy_apcisr", None)),
                     ("apcisr_wasm", lambda: build.build_wasm(ROOT, "_legacy_apcisr", None)),
                     ("romenagri", lambda: build.build_romenagri(ROOT))):
        try:
            r = fn()
            res[name] = {"ok": r["ok"], "clone_unchanged": r["export"]["unchanged"], "before": r["export"]["before"],
                         "after": r["export"]["after"], "outputs": r.get("outputs")}
        except Exception as e:
            res[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:500]}
    return res


def _corpus() -> list[dict]:
    from . import oracles
    rows, _ = oracles._aye_samples()
    return rows


def codec_builds() -> dict:
    from gen.script import refs
    from . import graph_ayehandsum as g
    rows = _corpus()
    res = {}
    for _, a in g.alphabets(ROOT):
        g.generate(a, ROOT)
        d = ROOT / "gen/software/ayehandsum" / a
        cases = [r for r in rows if r["alphabet"] == a]
        inp = WORK / a / "digests.txt"
        inp.parent.mkdir(parents=True, exist_ok=True)
        inp.write_text("".join(r["sha3_256"] + "\n" for r in cases))
        want = "".join(f"{r['encoded']}\t{r['sha3_256']}\n" for r in cases)
        row = {"cases": len(cases)}
        # Python
        m = importlib.import_module(f"gen.software.ayehandsum.{a}.{a}")
        got = "".join(f"{m.encode(r['sha3_256'])}\t{m.decode(m.encode(r['sha3_256']))}\n" for r in cases)
        row["python"] = got == want
        # native
        exe = WORK / a / "ahs"
        flags = [f"-DALPHA={a}", f"-DALPHA_H=\"{a}.h\"", f"-I{d}"]
        b = subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", *flags, "-o", str(exe), str(RUNNER), str(d / f"{a}.c")], capture_output=True, text=True)
        if b.returncode == 0:
            r = subprocess.run([str(exe)], stdin=open(inp), capture_output=True, text=True)
            row["native"] = r.returncode == 0 and r.stdout == want
        else:
            row["native"], row["native_error"] = False, b.stderr[-400:]
        # WebAssembly (wasm32-wasi), run by Node's WASI through the script lane's runner
        wasm = WORK / a / "ahs.wasm"
        pf = refs.prefix(ROOT)
        w = subprocess.run(["clang", "--target=wasm32-wasi", f"--sysroot={pf / 'usr'}", "-O2", *flags, "-o", str(wasm), str(RUNNER), str(d / f"{a}.c")],
                           capture_output=True, text=True)
        if w.returncode == 0:
            outp = WORK / a / "wasm.out"
            subprocess.run(["node", "--no-warnings", str(ROOT / "lanes/script/wasm/run_wasi.mjs"), str(wasm), str(inp), str(outp)], capture_output=True, text=True)
            row["wasm"] = outp.exists() and outp.read_text() == want
        else:
            row["wasm"], row["wasm_error"] = False, w.stderr[-400:]
        # JavaScript (ES module, the browser face's codec)
        j = subprocess.run(["node", "--input-type=module", "-e",
                            f"import * as m from {json.dumps(str(d / (a + '.mjs')))}; import fs from 'node:fs';"
                            f"process.stdout.write(fs.readFileSync({json.dumps(str(inp))}, 'utf8').split('\\n').filter(Boolean).map((h) => m.encode(h) + '\\t' + m.decode(m.encode(h)) + '\\n').join(''));"],
                           capture_output=True, text=True)
        row["javascript"] = j.returncode == 0 and j.stdout == want
        row["ok"] = all(row[k] is True for k in ("python", "native", "wasm", "javascript"))
        res[a] = row
        print(f"{a}: {'ok' if row['ok'] else 'FAILED'} ({len(cases)} digests)")
    return res


def run(ctx) -> int:
    ap = argparse.ArgumentParser(prog="repsynth legacy")
    ap.add_argument("--skip-legacy", action="store_true")
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    t0 = utc_now()
    res = {"legacy": {} if a.skip_legacy else legacy_builds(), "codecs": codec_builds()}
    out = ROOT / "reports" / "software" / "legacy_and_codecs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, default=str) + "\n")
    leg_ok = bool(res["legacy"]) and all(v.get("ok") and v.get("clone_unchanged") for v in res["legacy"].values())
    cod_ok = all(v["ok"] for v in res["codecs"].values())
    ok = leg_ok and cod_ok
    rec = write_record("P2.2", "legacy-and-codecs", "python3 -m repsynth legacy", 0 if ok else 1, started_utc=t0, outputs=[out], results=res,
                       state="done" if ok else ("wired_unproven" if a.skip_legacy and cod_ok else "failed"))
    write_status("P2.2", "done" if ok else ("wired_unproven" if a.skip_legacy and cod_ok else "failed"), [str(rec.relative_to(ROOT))],
                 "Legacy APCISR (native and WebAssembly) and Romenagri build from exports with every clone unchanged; the AyeHandSum codec of every pinned alphabet, generated from the specification, reproduces the oracle's corpus in C, WebAssembly, Python and JavaScript."
                 if ok else "See reports/software/legacy_and_codecs.json for the build that did not pass.")
    for k, v in res["legacy"].items():
        print(f"legacy {k}: {'ok' if v.get('ok') else 'FAILED'}; clone unchanged {v.get('clone_unchanged')}")
    return 0 if ok else 1
