#!/usr/bin/env python3
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""R1.3 (hybrid): rewrite runner paths in tracked records, reports and prose to placeholders.

Deterministic and idempotent. A checkout root (any absolute path ending in /repsynth) becomes
<REPO_ROOT>; a home folder (home/<name>, root) becomes <HOME>; tmp becomes <TMP>; Users/<name>,
mnt and media become <HOST_PATH> (all at the filesystem root). Raw logs (records/logs/) are never rewritten: they stay byte for byte
and are left out of the public tree instead (release/EXCLUDE.txt). For every rewritten file,
release/SCRUB.sha256 records the sha256 before and after, so the public copy can be checked
against the private original.

Usage: python3 tools/scrub_paths.py [--check]   (--check: exit 1 if anything would change)"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCOPE = ["records", "reports", "RUNBOOK.md", "PROVENANCE.md", "CLAIMS.md", "KNOWN-ISSUES.md"]
SKIP = ("records/logs/",)
B = r"(^|[^A-Za-z0-9_.~$/-])"
RULES = [
    (re.compile(B + r"/(?:home|root|tmp|Users|mnt|media)/[^\s\"'`<>|]*?/repsynth(?=[/\"'`\s<>|),:;]|$)"), r"\1<REPO_ROOT>"),
    (re.compile(B + r"/" + r"home/[^/\s\"'`<>|]+"), r"\1<HOME>"),
    (re.compile(B + r"/root(?=/)"), r"\1<HOME>"),
    (re.compile(B + r"/tmp(?=/)"), r"\1<TMP>"),
    (re.compile(B + r"/" + r"Users/[^/\s\"'`<>|]+"), r"\1<HOST_PATH>"),
    (re.compile(B + r"/(?:mnt|media)(?=/)"), r"\1<HOST_PATH>"),
]


def scrub(text: str) -> str:
    for rx, rep in RULES:
        text = rx.sub(rep, text)
    return text


def main() -> int:
    check = "--check" in sys.argv
    files = subprocess.run(["git", "ls-files", "-z", "--", *SCOPE], cwd=ROOT, capture_output=True,
                           check=True).stdout.decode().split("\0")
    rows, changed = [], 0
    for f in sorted(x for x in files if x and not x.startswith(SKIP)):
        p = ROOT / f
        raw = p.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        new = scrub(text)
        if new != text:
            changed += 1
            rows.append(f"{hashlib.sha256(raw).hexdigest()}  {hashlib.sha256(new.encode()).hexdigest()}  {f}")
            if not check:
                p.write_text(new, encoding="utf-8")
    if not check and rows:
        out = ROOT / "release" / "SCRUB.sha256"
        out.parent.mkdir(exist_ok=True)
        old = out.read_text().splitlines() if out.exists() else []
        hdr = ["# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0",
               "# sha256-before  sha256-after  path   (tools/scrub_paths.py; originals kept in the private evidence bundle)"]
        body = sorted(set(l for l in old if not l.startswith("#")) | set(rows), key=lambda l: l.split()[-1])
        out.write_text("\n".join(hdr + body) + "\n")
    print(f"{'would change' if check else 'changed'} {changed} files")
    return 1 if (check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
