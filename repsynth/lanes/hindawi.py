# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Hindawi path (P4.9; ISA-11, GOV-17).

Usage: python3 -m repsynth hindawi [--lang hindi] [--profile rv64]

For each Tier A specification:
1. the construct list of new mnemonics (gen/hindawi/out/<sid>/<ext>.constructs.json, written by graph_tiera's
   hindawi node) is checked present and current;
2. the generated vector test program (gen/insn/out/<sid>/test_<ext>.c, which calls the new instructions through
   the .insn intrinsics) is written in a Hindawi language with Hindawi's own raising transducer
   (lang/hindawi/tools/hindawi_chain.py to-native), so the program text is the language's, not this harness's;
3. that program goes through Hindawi's front end (`bin/hin host <lang> <file>.c`, the guru shaili) back to C;
4. the C is compiled by the cross compiler with the generated intrinsics and run in the patched QEMU with the
   extension's property on, against the conformance vectors.

All Hindawi commands run in a `git archive` export of hindawiai/hindawi2026.10 (the clone is read only), with
ROMENAGRI pointing at the Romenagri build made from hindawiai/chintamani by the script lane. If any step fails,
an issue text for the Hindawi repository is written to reports/issues/hindawi_<sid>.md with the command, exit
code and output (the Build Plan's alternative acceptance); nothing is patched in Hindawi."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ..records import ROOT, utc_now, write_record, write_status

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CLONE = ROOT / ".cache" / "assets" / "hindawiai__hindawi2026.10"
WORK = ROOT / ".cache" / "hindawi"
ISSUES = ROOT / "reports" / "issues"


def _sh(cmd, *, inp: bytes | None = None, env=None, cwd=None, timeout=600) -> dict:
    r = subprocess.run([str(c) for c in cmd], input=inp, capture_output=True, env=env, cwd=cwd, timeout=timeout)
    return {"command": " ".join(str(c) for c in cmd), "exit_code": r.returncode,
            "stdout": r.stdout.decode("utf-8", "replace"), "stderr": r.stderr.decode("utf-8", "replace")[-4000:]}


def _export() -> tuple[Path, dict]:
    from gen.script import refs
    before = refs.git_state(CLONE)
    dest = WORK / "hindawi2026.10"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    ar = subprocess.run(["git", "-C", str(CLONE), "archive", "HEAD"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(dest)], input=ar.stdout, check=True)
    return dest, {"before": before, "after": refs.git_state(CLONE)}


def _env(home: Path) -> dict:
    from gen.script import build
    rb = build.build_romenagri(ROOT)
    env = dict(os.environ, HINDAWI_HOME=str(home), ROMENAGRI=str(Path(rb["outputs"]["uni2acii"]).parent), LANG="C.UTF-8", LC_ALL="C.UTF-8")
    env["PATH"] = env["ROMENAGRI"] + os.pathsep + env["PATH"]
    return env


def _issue(sid: str, step: dict, what: str) -> Path:
    ISSUES.mkdir(parents=True, exist_ok=True)
    p = ISSUES / f"hindawi_{sid}.md"
    p.write_text(f"""<!-- © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Issue text for hindawiai/hindawi2026.10: {what}

Found while compiling a program that uses new instructions ({sid}) through Hindawi's front end (repsynth P4.9).

Command (run in a `git archive` export of the repository):

```
{step['command']}
```

Exit code: {step['exit_code']}

Standard error (tail):

```
{step['stderr'][-2500:]}
```

Standard output (tail):

```
{step['stdout'][-1500:]}
```

Expected: the program's host-language form, which then compiles with the cross compiler and runs in QEMU.
""", encoding="utf-8")
    return p


def path_for(sid: str, ext: str, prop: str, lang: str, prof: str, home: Path, env: dict) -> dict:
    from repsynth.lanes import tiera
    row = {"sid": sid, "extension": ext}
    cons = ROOT / "gen" / "hindawi" / "out" / sid / f"{ext}.constructs.json"
    row["constructs"] = json.loads(cons.read_text(encoding="utf-8"))["constructs"]["yantra"] if cons.exists() else None
    if row["constructs"] is None:
        row.update(ok=False, failed_at="construct list absent (run repsynth gen)")
        return row
    insn = ROOT / "gen" / "insn" / "out" / sid
    w = WORK / sid
    if w.exists():
        shutil.rmtree(w)
    shutil.copytree(insn, w)
    src = (insn / f"test_{ext}.c").read_text(encoding="utf-8")
    chain = home / "lang" / "hindawi" / "tools" / "hindawi_chain.py"
    raise_ = _sh([sys.executable, chain, "to-native", "--lang", lang], inp=src.encode(), env=env, cwd=home)
    row["raise"] = {k: raise_[k] for k in ("command", "exit_code")}
    if raise_["exit_code"] != 0 or not raise_["stdout"].strip():
        row.update(ok=False, failed_at="raise", issue=str(_issue(sid, raise_, "to-native fails on a C program").relative_to(ROOT)))
        return row
    native = w / f"test_{ext}.{lang}.c"
    native.write_text(raise_["stdout"], encoding="utf-8")
    host = _sh([sys.executable, home / "bin" / "hin", "host", lang, native], env=env, cwd=home)
    row["front_end"] = {k: host[k] for k in ("command", "exit_code")}
    if host["exit_code"] != 0 or not host["stdout"].strip():
        row.update(ok=False, failed_at="front end", issue=str(_issue(sid, host, "hin host fails on a program raised by to-native").relative_to(ROOT)))
        return row
    (w / f"test_{ext}.c").write_text(host["stdout"], encoding="utf-8")
    row["round_trip_identical"] = host["stdout"].strip() == src.strip()
    try:
        binary = tiera.build_test(sid, ext, prof, out=w / f"test_{ext}.{prof}", insn_dir=w)
    except RuntimeError as e:
        step = {"command": "cross compile of the host program", "exit_code": 1, "stdout": "", "stderr": str(e)}
        row.update(ok=False, failed_at="cross compile", issue=str(_issue(sid, step, "the host program does not compile").relative_to(ROOT)))
        return row
    r, cmd = tiera.run_vectors(sid, ext, prop, prof, binary, on=True)
    row["qemu"] = {"command": " ".join(map(str, cmd)), "exit_code": r.returncode, "tail": (r.stdout or "")[-600:]}
    row["ok"] = r.returncode == 0
    if not row["ok"]:
        row["failed_at"] = "vectors in QEMU"
    return row


def run(ctx) -> int:
    from repsynth.lanes import graph_tiera as g
    ap = argparse.ArgumentParser(prog="repsynth hindawi")
    ap.add_argument("--lang", default="hindi")
    ap.add_argument("--profile", default="rv64", choices=["rv64", "rv32"])
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    t0 = utc_now()
    if not CLONE.exists():
        print("the hindawiai/hindawi2026.10 clone is absent: run repsynth intake clone")
        return 2
    home, state = _export()
    env = _env(home)
    rows = []
    for sid in g.tier_a_specs():
        ext = g.extension(sid)
        try:
            rows.append(path_for(sid, ext["extension"], ext["cpu_property"], a.lang, a.profile, home, env))
        except Exception as e:
            rows.append({"sid": sid, "ok": False, "failed_at": f"{type(e).__name__}: {e}"[:400]})
    out = ROOT / "reports" / "hindawi_path.json"
    out.write_text(json.dumps({"clone": state, "language": a.lang, "rows": rows}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ok_run = all(r.get("ok") for r in rows)
    ok_issue = all(r.get("ok") or r.get("issue") for r in rows)
    accepted = (ok_run or ok_issue) and state["before"] == state["after"]
    rec = write_record("P4.9", "hindawi", "python3 -m repsynth hindawi", 0 if accepted else 1, started_utc=t0, outputs=[out], results=rows, state="done" if accepted else "failed")
    write_status("P4.9", "done" if accepted else "failed", [str(rec.relative_to(ROOT))],
                 ("The vector test programs, written in a Hindawi language and lowered by Hindawi's front end, pass their vectors in QEMU." if ok_run else
                  "Where the Hindawi path does not complete, an issue text records the command, exit code and output (reports/issues/).") if accepted
                 else "A step failed without an issue text; see reports/hindawi_path.json.")
    for r in rows:
        print(f"{r['sid']}: {'ok' if r.get('ok') else 'stopped at ' + str(r.get('failed_at'))} {r.get('issue', '')}")
    return 0 if accepted else 1
