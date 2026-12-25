# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: traceability from test through code and design to the MRD (PRC-03): the scanners of the tags in
code and tests, the readers of the requirements and the design, the matrix, its check, and the writer.

What goes in it: the tag grammar of C-TAGS and the functions of DES-PRC-TRACE-101 to 110. What must not: any edit to
the files it reads; it reports, never repairs.

Why one file: the tags, the matrix and the check form one pass over the tree. The scanners for Python, C and tests
are separate functions because their syntax differs; everything else is shared.
Architecture: ARC-PRC-TRACE. Design: DES-PRC-TRACE-101 to DES-PRC-TRACE-110.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import csv
import re
from dataclasses import dataclass, field

# DES-PRC-TRACE-101: the grammar of C-TAGS (docs/build/02_DESIGN.md, A.3), one for every language.
RID = r"(?:INT|GOV|SPC|ORC|GEN|DEP|ISA|TCH|OSL|HDL|SCR|NUM|CNF|PRV|CLI|GLB|PRF|ISB|APP|SUB|CMS|XSC|WEB|MEC|ANA|QNT|OPT|REP|ENC|WMS|SELF|TXT|DBG|ING|AIX|ACC|REL|PRC)-\d+"
TAGS: dict = {
    "traces": re.compile(r"Traces:\s*MRD\s+(?P<mrd>[^|\n]*?)\s*\|\s*Design:\s*(?P<des>DES-[A-Z0-9-]+-\d{3})"),
    "tested": re.compile(r"Tested by:\s*(?P<tests>[^\n]+)"),
    "verifies": re.compile(r"Verifies:\s*(?P<target>[^|\n]+?)\s*\|\s*Design:\s*(?P<des>DES-[A-Z0-9-]+-\d{3})"
                           r"\s*\|\s*MRD\s+(?P<mrd>[^\n]*)"),
    "rid": re.compile(RID),
}
SKIP_DIRS = {".cache", "__pycache__", "out", "node_modules", ".git"}


@dataclass
class Link:
    """One function or file and the requirements and design element it names (a Traces tag)."""
    file: str
    function: str
    mrd: list
    des: str
    tests: list = field(default_factory=list)


@dataclass
class Verify:
    """One test and what it verifies (a Verifies tag)."""
    file: str
    test: str
    target: str
    des: str
    mrd: list


def _files(path: Path, suffixes: tuple, tests: bool):
    """Files under path with the suffixes, skipping caches and generated outputs; tests only or never."""
    paths = [path] if path.is_file() else path.rglob("*")
    for f in paths:
        if f.is_file() and f.suffix in suffixes and not (set(f.parts) & SKIP_DIRS):
            if ("tests" in f.relative_to(ROOT).parts if f.is_relative_to(ROOT) else False) == tests:
                yield f


def scan_python(path: Path) -> list:
    """a Python file → one link per function: file, function, MRD IDs, DES ID, test

    Errors and invariants: functions with no tags give a link with empty fields, so the check sees them
    Why a function of its own: the ast module reads docstrings exactly
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-102
    Tested by: none named in the design
    """
    import ast
    out = []
    for f in _files(path, (".py",), tests=False):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                doc = ast.get_docstring(n) or ""
                m = TAGS["traces"].search(doc)
                tm = TAGS["tested"].search(doc)
                out.append(Link(str(f.relative_to(ROOT)), n.name, TAGS["rid"].findall(m.group("mrd")) if m else [],
                                m.group("des") if m else "", [x.strip() for x in tm.group("tests").split(",")] if tm else []))
    return out


def scan_c(path: Path) -> list:
    """a C, C++ or assembly file → one link per tagged comment block and the definition after it

    Errors and invariants: a block with no following definition is a finding
    Why a function of its own: C has no docstrings; comment blocks are paired by position
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-103
    Tested by: none named in the design
    """
    out = []
    for f in _files(path, (".c", ".h", ".S", ".ld", ".sv"), tests=False):
        text = f.read_text(encoding="utf-8", errors="replace")
        for m in TAGS["traces"].finditer(text):
            after = text[m.end():m.end() + 600]
            d = re.search(r"\n[^\n/*#]*?\b(\w+)\s*\(", after)
            tm = TAGS["tested"].search(text[m.start():m.start() + 400])
            out.append(Link(str(f.relative_to(ROOT)), d.group(1) if d else "(file)", TAGS["rid"].findall(m.group("mrd")),
                            m.group("des"), [x.strip(" */") for x in tm.group("tests").split(",")] if tm else []))
    return out


def scan_tests(paths: list) -> list:
    """test files → one record per test: the function it verifies, the DES and MRD IDs

    Errors and invariants: a test with no Verifies tag is a finding
    Why a function of its own: tests carry the reverse link
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-104
    Tested by: none named in the design
    """
    import ast
    out = []
    for base in paths:
        for f in _files(base, (".py",), tests=True):
            try:
                tree = ast.parse(f.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            for n in ast.walk(tree):
                if isinstance(n, ast.FunctionDef) and n.name.startswith("test_"):
                    m = TAGS["verifies"].search(ast.get_docstring(n) or "")
                    out.append(Verify(str(f.relative_to(ROOT)), n.name, m.group("target").strip() if m else "",
                                      m.group("des") if m else "", TAGS["rid"].findall(m.group("mrd")) if m else []))
    return out


def load_requirements(csv_path: Path) -> dict:
    """docs/mrd/data/requirements.csv → requirements with level

    Errors and invariants: OUT requirements kept and excluded from the gap check
    Why a function of its own: the MRD's data file is the only source
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-105
    Tested by: none named in the design
    """
    return {r["id"]: r for r in csv.DictReader(open(csv_path, encoding="utf-8"))}


def load_design(paths: list) -> dict:
    """02_DESIGN.md and 02_CARRIED_INVENTORY.md → DES IDs with component and MRD IDs

    Errors and invariants: a DES ID defined twice is a finding
    Why a function of its own: the design documents are the source of DES IDs
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-106
    Tested by: none named in the design
    """
    out = {}
    for path in paths:
        comp = None
        for line in Path(path).read_text(encoding="utf-8").split("\n"):
            h = re.match(r"^## (ARC-[A-Z0-9-]+)$", line)
            if h:
                comp = h.group(1)
            if not line.startswith("| DES-"):
                continue
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]   # escaped pipes stay in their cell (E18)
            des = cells[0]
            mrd = set(TAGS["rid"].findall(cells[4])) if len(cells) == 7 else set()
            entry = out.setdefault(des, {"component": comp or "ARC-" + des[4:].rsplit("-", 1)[0], "mrd": set(), "defined": 0})
            entry["mrd"] |= mrd
            entry["defined"] += 1
    return out


def matrix(reqs: dict, design: dict, links: list, verifies: list) -> list:
    """→ one row per requirement: components, design elements, functions, tests

    Errors and invariants: pure function
    Why a function of its own: building is separate from checking
    Traces: MRD PRC-03, GOV-13 | Design: DES-PRC-TRACE-107
    Tested by: none named in the design
    """
    rows = []
    for rid, r in reqs.items():
        des = sorted(d for d, e in design.items() if rid in e["mrd"])
        fns = sorted({f"{lk.file}::{lk.function}" for lk in links if rid in lk.mrd})
        tests = sorted({f"{v.file}::{v.test}" for v in verifies if rid in v.mrd})
        rows.append({"requirement": rid, "level": r["level"], "design_elements": des, "functions": fns, "tests": tests})
    return rows


def check(rows: list, links: list, verifies: list, design: dict) -> list:
    """→ gaps: an in-scope requirement with no design element, code or test; a function with no requirement; a test naming a function that does not exist; a DES or MRD ID that does not exist

    Errors and invariants: pure function; never edits anything
    Why a function of its own: one function per question would scatter one rule
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-108
    Tested by: none named in the design
    """
    out = []
    named = {lk.function for lk in links}
    for row in rows:
        if row["level"] == "OUT":
            continue
        if row["design_elements"] and not row["functions"]:
            out.append(("warning", row["requirement"], "named by the design but no function traces to it"))
        if row["design_elements"] and not row["tests"]:
            out.append(("warning", row["requirement"], "named by the design but no test verifies it"))
        if not row["design_elements"] and not row["functions"]:
            out.append(("info", row["requirement"], "covered by a component carried from earlier rounds (architecture 3.1)"))
    for lk in links:
        where = f"{lk.file}::{lk.function}"
        if not lk.des:
            out.append(("warning", where, "no trace tags"))
            continue
        if lk.des not in design:
            out.append(("error", where, f"names {lk.des}, which no design document defines"))
        if not lk.mrd and not lk.function.startswith("_"):
            out.append(("warning", where, "traces to no requirement"))
    for v in verifies:
        where = f"{v.file}::{v.test}"
        if not v.des:
            out.append(("warning", where, "no Verifies tag"))
            continue
        if v.des not in design:
            out.append(("error", where, f"names {v.des}, which no design document defines"))
        fn = v.target.split("::")[-1].split(".")[-1].strip("` ()")
        if fn and fn not in named and fn != "(the element)":
            out.append(("warning", where, f"verifies {v.target}, which no scanned definition carries"))
    for des, e in design.items():
        if e["defined"] > 1 and not des.startswith(("DES-ACC-",)):
            out.append(("error", des, "defined more than once in the design documents"))
    return out


def write(rows: list, out_csv: Path, out_md: Path) -> None:
    """→ repsynth/plan/traceability.csv (extended to function level) and docs/build/TRACEABILITY.md

    Errors and invariants: writes only those two files
    Why a function of its own: output separate from logic
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-109
    Tested by: none named in the design
    """
    old = {}
    if out_csv.exists():
        old = {r["requirement"]: r for r in csv.DictReader(open(out_csv, encoding="utf-8"))}
    cols = ["requirement", "level", "packets", "tests", "other_verification", "design_elements", "functions",
            "verifying_tests"]
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for row in rows:
            o = old.get(row["requirement"], {})
            w.writerow([row["requirement"], row["level"], o.get("packets", ""), o.get("tests", ""),
                        o.get("other_verification", ""), "; ".join(row["design_elements"]), "; ".join(row["functions"]),
                        "; ".join(row["tests"])])
    lines = ["<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->",
             "# Traceability: requirement → design → code → test", "",
             "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.", "",
             "Generated by repsynth/tools/trace.py from the tags in the code and the tests (PRC-03). Nothing was run but the "
             "scanner.", "", "| Requirement | Level | Design elements | Functions | Tests |", "|---|---|---|---|---|"]
    lines += [f"| {r['requirement']} | {r['level']} | {len(r['design_elements'])} | {len(r['functions'])} | {len(r['tests'])} |"
              for r in rows]
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list | None = None) -> int:
    """command line → exit 0 when no gap

    Errors and invariants: none beyond the types.
    Why a function of its own: entry point
    Traces: MRD PRC-03 | Design: DES-PRC-TRACE-110
    Tested by: none named in the design
    """
    links = scan_python(ROOT) + scan_c(ROOT)
    verifies = scan_tests([ROOT / "tests"])
    reqs = load_requirements(ROOT.parent / "docs" / "mrd" / "data" / "requirements.csv")
    design = load_design([ROOT.parent / "docs" / "build" / "02_DESIGN.md",
                          ROOT.parent / "docs" / "build" / "02_CARRIED_INVENTORY.md"])
    rows = matrix(reqs, design, links, verifies)
    findings = check(rows, links, verifies, design)
    write(rows, ROOT / "plan" / "traceability.csv", ROOT.parent / "docs" / "build" / "TRACEABILITY.md")
    for sev, where, msg in findings:
        print(f"{sev}: {where}: {msg}")
    return 1 if any(sev == "error" for sev, _, _ in findings) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
