# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC7 INGEST: GNU userland through BURP and paras (ARCHITECTURE_SPINE.md RC7). BOUNDARY: runs only when the author
releases ingestion (REPSYNTH_INGEST=released); otherwise every entry point refuses and says so.

Usage: python3 lanes/ingest.py <package> <language>        packages: coreutils, bash, grep, sed

fetch(pkg)                 the pinned GNU release tarball into .cache/ingest/<pkg>-<ver>/ (sha256 recorded)
burp_ingest(pkg, lang)     burp ingest <tree> --langs <lang> --out <out>        -> Result(exit, out, gaps)
burp_reverse(pkg, lang)    burp reverse <out>/<lang> --out <rev>                -> Result
compare_trees(a, b)        byte-for-byte comparison -> Diff(identical, differing[], only_a[], only_b[])
gaps(result)               BURP's GAPS.md parsed -> {names_without_entry, comments_untranslated, keywords_missing, collisions}
paras_carry(pkg, encoding) paras over the tree for a text_encoding specification -> Result
build_after(pkg, lang)     the ingested tree built with Hindawi's hindawicc (configure CC=hindawicc; make) -> exit code"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / ".cache/ingest"
SOURCES = {"coreutils": ("9.5", "https://ftp.gnu.org/gnu/coreutils/coreutils-9.5.tar.xz"),
           "bash": ("5.2.32", "https://ftp.gnu.org/gnu/bash/bash-5.2.32.tar.gz"),
           "grep": ("3.11", "https://ftp.gnu.org/gnu/grep/grep-3.11.tar.xz"),
           "sed": ("4.9", "https://ftp.gnu.org/gnu/sed/sed-4.9.tar.xz")}


class BoundaryClosed(RuntimeError):
    pass


def released() -> None:
    if os.environ.get("REPSYNTH_INGEST") != "released":
        raise BoundaryClosed("ingestion is at its boundary: the author has not released it (set REPSYNTH_INGEST=released when he does)")


@dataclass
class Result:
    exit: int
    out: Path
    log: str = ""


@dataclass
class Diff:
    identical: bool
    differing: list = field(default_factory=list)
    only_a: list = field(default_factory=list)
    only_b: list = field(default_factory=list)


def fetch(pkg: str) -> Path:
    released()
    ver, url = SOURCES[pkg]
    d = W / f"{pkg}-{ver}"
    if not d.exists():
        W.mkdir(parents=True, exist_ok=True)
        tar = W / Path(url).name
        subprocess.run(["curl", "-sSL", "-o", str(tar), url], check=True)
        (W / f"{tar.name}.sha256").write_text(hashlib.sha256(tar.read_bytes()).hexdigest() + "\n")
        subprocess.run(["tar", "-xf", str(tar), "-C", str(W)], check=True)
    return d


def burp_ingest(pkg: str, lang: str) -> Result:
    released()
    src, out = fetch(pkg), W / f"{pkg}.burp"
    r = subprocess.run(["burp", "ingest", str(src), "--langs", lang, "--out", str(out)], capture_output=True, text=True)
    return Result(r.returncode, out, r.stdout[-2000:] + r.stderr[-2000:])


def burp_reverse(pkg: str, lang: str) -> Result:
    released()
    out, rev = W / f"{pkg}.burp", W / f"{pkg}.rev.{lang}"
    r = subprocess.run(["burp", "reverse", str(out / lang), "--out", str(rev)], capture_output=True, text=True)
    return Result(r.returncode, rev, r.stdout[-2000:] + r.stderr[-2000:])


def compare_trees(a: Path, b: Path) -> Diff:
    fa = {p.relative_to(a) for p in a.rglob("*") if p.is_file()}
    fb = {p.relative_to(b) for p in b.rglob("*") if p.is_file()}
    differing = sorted(str(p) for p in fa & fb if (a / p).read_bytes() != (b / p).read_bytes())
    d = Diff(not differing and fa == fb, differing, sorted(str(p) for p in fa - fb), sorted(str(p) for p in fb - fa))
    return d


def gaps(result: Result) -> dict:
    g = next(result.out.rglob("GAPS.md"), None)
    if g is None:
        return {}
    text = g.read_text(errors="replace")
    def count(title):
        m = re.search(rf"^#+\s*{title}.*?\n(.*?)(?=^#|\Z)", text, re.S | re.M | re.I)
        return len([l for l in m.group(1).splitlines() if l.strip().startswith(("-", "|"))]) if m else 0
    return {k: count(t) for k, t in (("names_without_entry", "names"), ("comments_untranslated", "comments"),
                                     ("keywords_missing", "keywords"), ("collisions", "collid"))}


def paras_carry(pkg: str, encoding_spec: str) -> Result:
    released()
    src, out = fetch(pkg), W / f"{pkg}.paras"
    r = subprocess.run(["paras", "carry", str(src), "--encoding", encoding_spec, "--out", str(out)], capture_output=True, text=True)
    return Result(r.returncode, out, r.stdout[-2000:] + r.stderr[-2000:])


def build_after(pkg: str, lang: str) -> int:
    released()
    tree = W / f"{pkg}.burp" / lang
    env = dict(os.environ, CC="hindawicc")
    return subprocess.run("./configure --quiet && make -j3", cwd=tree, shell=True, env=env).returncode


if __name__ == "__main__":
    pkg, lang = sys.argv[1], sys.argv[2]
    ing = burp_ingest(pkg, lang)
    rev = burp_reverse(pkg, lang)
    print(ing.exit, rev.exit, compare_trees(fetch(pkg), rev.out).identical, gaps(ing))
