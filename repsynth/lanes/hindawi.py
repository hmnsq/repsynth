# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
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
import re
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
    p.write_text(f"""<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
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
        step = {
            "command": " ".join(map(str, cmd)),
            "exit_code": r.returncode,
            "stdout": r.stdout or "",
            "stderr": r.stderr or "",
        }
        row["issue"] = str(_issue(sid, step, "the vector test program fails in QEMU").relative_to(ROOT))
    return row


def _prerequisite_blockers(root: Path = ROOT) -> list[str]:
    """P4.9 depends on both the P4.3 toolchain and the P0.3 oracle run being accepted."""
    blockers = []
    for packet in ("P4.3", "P0.3"):
        path = root / "reports" / "status" / f"{packet}.json"
        try:
            state = json.loads(path.read_text(encoding="utf-8")).get("state")
        except (OSError, json.JSONDecodeError):
            state = None
        if state != "done":
            blockers.append(f"{packet} is {state or 'missing'}; required state is done")
    return blockers


def _has_issue_evidence(issue: str, root: Path) -> bool:
    """Require a non-empty command, numeric exit and both retained output sections."""
    path = root / issue
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    command = re.search(r"Command \(run[^\n]*\):([\s\S]*?)\n\nExit code:", content)
    exit_code = re.search(r"Exit code:\s*(-?\d+)\s*(?:\n|$)", content)
    command_text = command.group(1).replace(chr(96), "").strip() if command else ""
    return bool(command_text and exit_code and "Standard error (tail):" in content
                and "Standard output (tail):" in content)


def _accepted(rows: list[dict], state: dict, root: Path = ROOT) -> bool:
    """Accept only a non-empty target set, unchanged oracle, and a result or complete retained issue per target."""
    if not rows or state.get("before") != state.get("after"):
        return False
    for row in rows:
        if row.get("ok"):
            continue
        issue = row.get("issue")
        if not issue or not _has_issue_evidence(issue, root):
            return False
    return True


def _record_setup_failure(started: str, error: Exception) -> int:
    """Retain failures that prevent the Hindawi lane from reaching per-target execution."""
    detail = {"type": type(error).__name__, "message": str(error)}
    rec = write_record("P4.9", "hindawi", "python3 -m repsynth hindawi", 1,
                       started_utc=started, results={"setup_error": detail}, state="failed",
                       notes="P4.9 setup failed before the Hindawi path could be exercised.")
    write_status("P4.9", "failed", [str(rec.relative_to(ROOT))],
                 "P4.9 setup failed before per-target execution; see the retained run record.")
    print(f"P4.9 setup failed: {detail['type']}: {detail['message']}", file=sys.stderr)
    return 1


def run(ctx) -> int:
    from repsynth.lanes import graph_tiera as g
    ap = argparse.ArgumentParser(prog="repsynth hindawi")
    ap.add_argument("--lang", default="hindi")
    ap.add_argument("--profile", default="rv64", choices=["rv64", "rv32"])
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    t0 = utc_now()
    blockers = _prerequisite_blockers()
    if blockers:
        rec = write_record("P4.9", "hindawi", "python3 -m repsynth hindawi", 1,
                           started_utc=t0, results={"blocked_by": blockers}, state="wired_unproven",
                           notes="P4.9 was not run because its declared prerequisites are not accepted.")
        write_status("P4.9", "wired_unproven", [str(rec.relative_to(ROOT))],
                     "Hindawi path not run; prerequisite packets must be done first.", blockers)
        for blocker in blockers:
            print(f"blocked: {blocker}")
        return 1
    try:
        if not CLONE.exists():
            raise FileNotFoundError("the hindawiai/hindawi2026.10 clone is absent: run repsynth intake clone")
        home, state = _export()
        env = _env(home)
    except Exception as exc:
        return _record_setup_failure(t0, exc)
    rows = []
    for sid in g.tier_a_specs():
        ext = g.extension(sid)
        try:
            rows.append(path_for(sid, ext["extension"], ext["cpu_property"], a.lang, a.profile, home, env))
        except Exception as e:
            rows.append({"sid": sid, "ok": False, "failed_at": f"{type(e).__name__}: {e}"[:400]})
    out = ROOT / "reports" / "hindawi_path.json"
    out.write_text(json.dumps({"clone": state, "language": a.lang, "rows": rows}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ok_run = bool(rows) and all(r.get("ok") for r in rows)
    accepted = _accepted(rows, state)
    rec = write_record("P4.9", "hindawi", "python3 -m repsynth hindawi", 0 if accepted else 1, started_utc=t0, outputs=[out], results=rows, state="done" if accepted else "failed")
    write_status("P4.9", "done" if accepted else "failed", [str(rec.relative_to(ROOT))],
                 ("The vector test programs, written in a Hindawi language and lowered by Hindawi's front end, pass their vectors in QEMU." if ok_run else
                  "Where the Hindawi path does not complete, an issue text records the command, exit code and output (reports/issues/).") if accepted
                 else "A step failed without an issue text; see reports/hindawi_path.json.")
    for r in rows:
        print(f"{r['sid']}: {'ok' if r.get('ok') else 'stopped at ' + str(r.get('failed_at'))} {r.get('issue', '')}")
    return 0 if accepted else 1
