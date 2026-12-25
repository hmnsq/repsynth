# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Executable tests for source-to-requirement traceability scanning."""

import csv
from pathlib import Path

from tools import trace


def test_grammar_accepts_the_templates():
    """Verifies: the contract | Design: DES-PRC-TRACE-101 | MRD PRC-03"""
    assert trace.TAGS["traces"].search("Traces: MRD REP-04, REP-05 | Design: DES-REP-XLAT-101")
    assert trace.TAGS["tested"].search("Tested by: tests/isb/test_xlat.py::test_link_needs_policy")
    assert trace.TAGS["verifies"].search("Verifies: links | Design: DES-REP-XLAT-102 | MRD REP-04")


def test_scan_python_reads_docstrings(tmp_path, monkeypatch):
    """Verifies: the contract | Design: DES-PRC-TRACE-102 | MRD PRC-03"""
    monkeypatch.setattr(trace, "ROOT", tmp_path)
    source = tmp_path / "sample.py"
    source.write_text('''def target():\n    """Traces: MRD REP-04 | Design: DES-REP-XLAT-101\n    Tested by: tests/test_sample.py::test_target\n    """\n''', encoding="utf-8")
    links = trace.scan_python(source)
    assert len(links) == 1
    assert links[0].function == "target"
    assert links[0].mrd == ["REP-04"]
    assert links[0].des == "DES-REP-XLAT-101"
    assert links[0].tests == ["tests/test_sample.py::test_target"]


def test_scan_c_pairs_block_and_definition(tmp_path, monkeypatch):
    """Verifies: the contract | Design: DES-PRC-TRACE-103 | MRD PRC-03"""
    monkeypatch.setattr(trace, "ROOT", tmp_path)
    source = tmp_path / "sample.c"
    source.write_text('''/* Traces: MRD REP-04 | Design: DES-REP-XLAT-101 */\n/* Tested by: tests/test_sample.py::test_target */\nint target(void) { return 0; }\n''', encoding="utf-8")
    links = trace.scan_c(source)
    assert len(links) == 1
    assert links[0].function == "target"
    assert links[0].des == "DES-REP-XLAT-101"


def test_scan_tests_reads_verifies(tmp_path, monkeypatch):
    """Verifies: the contract | Design: DES-PRC-TRACE-104 | MRD PRC-03"""
    monkeypatch.setattr(trace, "ROOT", tmp_path)
    tests = tmp_path / "tests"
    tests.mkdir()
    source = tests / "test_sample.py"
    source.write_text('''def test_target():\n    """Verifies: target | Design: DES-REP-XLAT-101 | MRD REP-04"""\n    assert True\n''', encoding="utf-8")
    verifies = trace.scan_tests([tests])
    assert len(verifies) == 1
    assert verifies[0].target == "target"
    assert verifies[0].des == "DES-REP-XLAT-101"
    assert verifies[0].mrd == ["REP-04"]


def test_out_requirements_excluded(tmp_path):
    """Verifies: the contract | Design: DES-PRC-TRACE-105 | MRD PRC-03"""
    path = tmp_path / "requirements.csv"
    path.write_text("id,level\nREP-04,IN\nREP-99,OUT\n", encoding="utf-8")
    requirements = trace.load_requirements(path)
    assert requirements["REP-99"]["level"] == "OUT"


def test_duplicate_design_id_found(tmp_path):
    """Verifies: the contract | Design: DES-PRC-TRACE-106 | MRD PRC-03"""
    first, second = tmp_path / "first.md", tmp_path / "second.md"
    row = "| DES-REP-XLAT-101 | name | purpose | why | REP-04 | errors | rationale |\n"
    first.write_text("## ARC-REP-XLAT\n" + row, encoding="utf-8")
    second.write_text("## ARC-REP-XLAT\n" + row, encoding="utf-8")
    design = trace.load_design([first, second])
    assert design["DES-REP-XLAT-101"]["defined"] == 2


def test_matrix_rows_per_requirement():
    """Verifies: the contract | Design: DES-PRC-TRACE-107 | MRD PRC-03, GOV-13"""
    reqs = {"REP-04": {"level": "IN"}}
    design = {"DES-REP-XLAT-101": {"component": "ARC-REP-XLAT", "mrd": {"REP-04"}, "defined": 1}}
    links = [trace.Link("x.py", "f", ["REP-04"], "DES-REP-XLAT-101")]
    verifies = [trace.Verify("test_x.py", "test_f", "f", "DES-REP-XLAT-101", ["REP-04"])]
    rows = trace.matrix(reqs, design, links, verifies)
    assert len(rows) == 1
    assert rows[0]["requirement"] == "REP-04"
    assert rows[0]["design_elements"] == ["DES-REP-XLAT-101"]
    assert rows[0]["functions"] == ["x.py::f"]
    assert rows[0]["tests"] == ["test_x.py::test_f"]


def test_check_finds_each_gap_kind():
    """Verifies: the contract | Design: DES-PRC-TRACE-108 | MRD PRC-03"""
    rows = [{"requirement": "REP-04", "level": "IN", "design_elements": ["DES-REP-XLAT-101"], "functions": [], "tests": []}]
    links = [trace.Link("x.py", "orphan", [], "DES-NOT-DEFINED-999")]
    verifies = [trace.Verify("test_x.py", "test_missing", "missing_fn", "DES-NOT-DEFINED-999", [])]
    findings = trace.check(rows, links, verifies, {})
    messages = " ".join(item[2] for item in findings)
    assert "no function traces" in messages
    assert "no test verifies" in messages
    assert "no trace tags" not in messages
    assert "no design document defines" in messages
    assert "no scanned definition carries" in messages


def test_write_is_deterministic(tmp_path):
    """Verifies: the contract | Design: DES-PRC-TRACE-109 | MRD PRC-03"""
    rows = [{"requirement": "REP-04", "level": "IN", "design_elements": ["DES-REP-XLAT-101"],
             "functions": ["x.py::f"], "tests": ["test_x.py::test_f"]}]
    csv_path, md_path = tmp_path / "trace.csv", tmp_path / "trace.md"
    trace.write(rows, csv_path, md_path)
    first = (csv_path.read_bytes(), md_path.read_bytes())
    trace.write(rows, csv_path, md_path)
    assert (csv_path.read_bytes(), md_path.read_bytes()) == first
    with csv_path.open(encoding="utf-8") as stream:
        assert next(csv.DictReader(stream))["requirement"] == "REP-04"


def test_main_exit_code(tmp_path, monkeypatch):
    """Verifies: main | Design: DES-PRC-TRACE-110 | MRD PRC-03"""
    root = tmp_path / "repo" / "repsynth"
    root.mkdir(parents=True)
    monkeypatch.setattr(trace, "ROOT", root)
    (root / "tests").mkdir()
    (root / "plan").mkdir()
    (root.parent / "docs/mrd/data").mkdir(parents=True)
    (root.parent / "docs/build").mkdir(parents=True)
    (root.parent / "docs/mrd/data/requirements.csv").write_text("id,level\\n", encoding="utf-8")
    (root.parent / "docs/build/02_DESIGN.md").write_text("", encoding="utf-8")
    (root.parent / "docs/build/02_CARRIED_INVENTORY.md").write_text("", encoding="utf-8")
    assert trace.main([]) == 0
    assert (root / "plan/traceability.csv").is_file()
    assert (root.parent / "docs/build/TRACEABILITY.md").is_file()
