# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC8: turn tests/registry.yaml into one task file per verifier, in the Brigade protocol's form.

load(path)                       the registry
assign(reg, author='Darkknight') {verifier: [entries]}; refuses any entry whose verifier is the author
emit_tasks(plan, out_dir, sha)   <out_dir>/<verifier>/verify-darkknight-round3.md with protocol, artifact SHA-256,
                                 commands, requirements and expected results
collect(results_dir)             {test id: state} from the verifiers' result files (verify-*-result.md, 'id: state' lines)"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def assign(reg: dict, author: str = "Darkknight") -> dict:
    plan = {}
    for t in reg["tests"]:
        if t["verifier"].lower() == author.lower():
            raise ValueError(f"{t['id']}: an author cannot verify its own component")
        plan.setdefault(t["verifier"], []).append(t)
    return plan


def emit_tasks(plan: dict, out_dir: Path, artifact_sha: str, protocol: str) -> list[Path]:
    paths = []
    for who, tests in plan.items():
        slug = re.sub(r"[^a-z0-9]+", "-", who.lower()).strip("-")
        p = out_dir / slug / "verify-darkknight-round3.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = ["<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->",
                 f"# verify-darkknight-round3: tests for {who}", "", f"Protocol: {protocol}", "Author: Darkknight (not a verifier of these)",
                 f"Artifact: ghonchu/darkknight, round-3 checkpoint ZIP SHA-256 {artifact_sha}", "Status: POSTED", "",
                 "| Test | Command | Requirements | Expected |", "|---|---|---|---|"]
        lines += [f"| {t['id']} | `{t['command']}` | {', '.join(t['requirements']) or 'none'} | {t['expected']} |" for t in tests]
        lines += ["", "Return: a result file with one line per test, 'id: passed' or 'id: failed', plus logs, in your own channel."]
        p.write_text("\n".join(lines) + "\n")
        paths.append(p)
    return paths


def collect(results_dir: Path) -> dict:
    out = {}
    for f in results_dir.rglob("verify-*-result.md"):
        for m in re.finditer(r"^([a-z0-9-]+):\s*(passed|failed)\s*$", f.read_text(), re.M):
            out[m.group(1)] = m.group(2)
    return out


if __name__ == "__main__":
    reg = load(ROOT / "tests/registry.yaml")
    for p in emit_tasks(assign(reg), Path(sys.argv[1]), sys.argv[2], reg["protocol"]):
        print(p)
