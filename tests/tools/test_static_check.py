# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of the static-analysis components and checks named in DES-PRC-STATIC-101..110 and 114..117.

These tests use controlled inputs and mocked tool boundaries. They exercise the
static-analysis logic without building, compiling, linting or executing an
upstream target. The repository workflow is the execution environment."""

from pathlib import Path
from types import ModuleType, SimpleNamespace
import sys

from tools import static_check as sc


def test_missing_tool_is_a_finding(monkeypatch):
    """Verifies: tool_available | Design: DES-PRC-STATIC-101 | MRD PRC-06"""
    import shutil

    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert sc.tool_available("definitely-not-installed") is False
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/" + name)
    assert sc.tool_available("python3") is True


def test_run_tool_records_missing_tool(monkeypatch):
    """Verifies: run_tool | Design: DES-PRC-STATIC-102 | MRD PRC-06, PRC-07"""
    sc.FINDINGS.clear()
    monkeypatch.setattr(sc, "tool_available", lambda name: False)
    result = sc.run_tool("S-test", ["missing-tool"], Path.cwd())
    assert result is None
    assert any(f[0] == "S-test" and f[1] == "warning" and "E16" in f[3] for f in sc.FINDINGS)


def test_s13_classifies_deviated_findings(monkeypatch, tmp_path):
    """Verifies: check_s13_misra | Design: DES-PRC-STATIC-103 | MRD PRC-04, PRC-05"""
    fake = ModuleType("misra_records")

    class Deviation:
        id = "DEV-TEST-01"

        def covers(self, guideline, label):
            return guideline == "Rule 10.3" and label == "bwm:fixture.c"

    fake.load_deviations = lambda path: [Deviation()]
    monkeypatch.setitem(sys.modules, "misra_records", fake)
    monkeypatch.setattr(sc, "ROOT", tmp_path)
    monkeypatch.setattr(sc, "misra_cppcheck",
                        lambda path, std, includes: [("Rule 10.3", str(path), 7, "conversion requires review")])
    monkeypatch.setattr(sc, "run_tool", lambda *args, **kwargs: None)
    sc.FINDINGS.clear()
    sc.MISRA_FINDINGS.clear()

    sc.check_s13_misra({"bwm:fixture.c": "int f(void) { return 0; }"}, tmp_path / "scratch")

    assert ("Rule 10.3", "bwm:fixture.c", 7, "conversion requires review", "DEV-TEST-01") in sc.MISRA_FINDINGS
    assert any(f[0] == "S13" and f[1] == "info" and "deviated: DEV-TEST-01" in f[3] for f in sc.FINDINGS)


def test_misra_cppcheck_parses_rule_numbers(monkeypatch, tmp_path):
    """Verifies: misra_cppcheck | Design: DES-PRC-STATIC-104 | MRD PRC-04"""
    output = (
        f"{tmp_path}/one.c:12: style: conversion [misra-c2012-10.3]\n"
        f"{tmp_path}/two.c:21: style: direction [misra-c2012-dir-4.1]\n"
    )
    monkeypatch.setattr(sc, "run_tool", lambda *args, **kwargs: SimpleNamespace(stdout=output, stderr=""))
    found = sc.misra_cppcheck(tmp_path / "input.c", "c11", [])
    assert found == [
        ("Rule 10.3", f"{tmp_path}/one.c", 12, "conversion"),
        ("Dir 4.1", f"{tmp_path}/two.c", 21, "direction"),
    ]


def test_strict_warnings_maps_to_guidelines(monkeypatch, tmp_path):
    """Verifies: strict_warnings | Design: DES-PRC-STATIC-105 | MRD PRC-04"""
    def run_tool(check, argv, cwd):
        return SimpleNamespace(
            stderr=(f"{tmp_path}/input.c:4:3: warning: narrowing conversion [-Wconversion]\n"
                    f"{tmp_path}/input.c:5:3: warning: sign change [-Wsign-conversion]\n"),
            stdout="",
        )

    monkeypatch.setattr(sc, "run_tool", run_tool)
    found = sc.strict_warnings(tmp_path / "input.c", "c", [])
    assert len(found) == 4
    assert {item[0] for item in found} == {"Rule 10.3", "Rule 10.4"}
    assert {item[2] for item in found} == {4, 5}


def test_clang_tidy_findings_kept(monkeypatch, tmp_path):
    """Verifies: clang_tidy | Design: DES-PRC-STATIC-106 | MRD PRC-04"""
    output = f"{tmp_path}/input.cc:18:5: warning: unsafe operation [bugprone-unsafe-operation]\n"
    monkeypatch.setattr(sc, "run_tool", lambda *args, **kwargs: SimpleNamespace(stdout=output, stderr=""))
    found = sc.clang_tidy(tmp_path / "input.cc", "c++", [])
    assert found == [(None, f"{tmp_path}/input.cc", 18, "clang-tidy bugprone-unsafe-operation: unsafe operation")]


def test_s14_flags_missing_preamble():
    """Verifies: check_s14_literate | Design: DES-PRC-STATIC-107 | MRD PRC-02, GOV-10"""
    sc.FINDINGS.clear()
    sc.check_s14_literate({"new_file.py": "def f():\n    return 1\n"}, {"new_file.py"})
    messages = [f[3] for f in sc.FINDINGS]
    assert any("no copyright line" in m for m in messages)
    assert any("no SPDX identifier" in m for m in messages)
    assert any("module opens" in m for m in messages)
    assert any("has no trace tags" in m for m in messages)


def test_s15_merges_trace_findings(monkeypatch):
    """Verifies: check_s15_trace | Design: DES-PRC-STATIC-108 | MRD PRC-03"""
    fake = ModuleType("trace")
    fake.scan_python = lambda root: []
    fake.scan_c = lambda root: []
    fake.scan_tests = lambda roots: []
    fake.load_requirements = lambda path: {"REQ-1": {"level": "MUST"}}
    fake.load_design = lambda paths: {}
    fake.matrix = lambda reqs, design, links, verifies: [{"requirement": "REQ-1"}]
    fake.check = lambda rows, links, verifies, design: [("warning", "REQ-1", "trace gap")]
    monkeypatch.setitem(sys.modules, "trace", fake)
    sc.FINDINGS.clear()
    sc.check_s15_trace()
    assert ("S15", "warning", "REQ-1", "trace gap") in sc.FINDINGS


def test_s8_accepts_the_authors_line():
    """Verifies: check_text | Design: DES-PRC-STATIC-109 | MRD GOV-10"""
    sc.FINDINGS.clear()
    sc.check_text("fixture.c", f"{sc.NOTICE}\nSPDX-License-Identifier: GPL-3.0-only\nint f(void) {{ return 0; }}\n")
    assert not any(f[0] == "S8" and "copyright" in f[3] for f in sc.FINDINGS)


def test_s8_rejects_banned_ai_names():
    """Verifies: check_text | Design: DES-PRC-STATIC-109 | MRD GOV-10"""
    tokens = ("Cla" + "ude", "Anth" + "ropic", "Chat" + "GPT", "Open" + "AI", "Gr" + "ok", "Gem" + "ini", "Cop" + "ilot")
    assert sc._AI_NAMES_RE.pattern == r"\b(" + "|".join(tokens) + r")\b"
    for tok in tokens:
        sc.FINDINGS.clear()
        sc.check_text(
            "fixture.c",
            f"{sc.NOTICE}\nSPDX-License-Identifier: GPL-3.0-only\n/* {tok} */\nint f(void) {{ return 0; }}\n",
        )
        assert any(f[0] == "S8" and f[1] == "error" and "AI name" in f[3] for f in sc.FINDINGS), tok


def test_report_exit_code(tmp_path):
    """Verifies: report | Design: DES-PRC-STATIC-110 | MRD PRC-06"""
    sc.FINDINGS.clear()
    sc.CHECKED["insns"] = 0
    report = tmp_path / "static.md"
    sc.FINDINGS.append(("S-test", "warning", "fixture", "a warning is not a gate"))
    assert sc.report(report) == 0
    assert "a warning is not a gate" in report.read_text(encoding="utf-8")
    sc.FINDINGS.append(("S-test", "error", "fixture", "an error is a gate"))
    assert sc.report(report) == 1
    assert "an error is a gate" in report.read_text(encoding="utf-8")


def test_s6_missing_verilator_reported(monkeypatch, tmp_path):
    """Verifies: check_s6_rtl | Design: DES-PRC-STATIC-114 | MRD PRC-06, HDL-09"""
    fake = ModuleType("gen_wmcore")

    class CoreGen:
        def __init__(self, machine):
            self.machine = machine

        def emit_core_priv(self):
            return "module core; endmodule"

        def emit_soc_priv(self):
            return "module soc; endmodule"

    fake.CoreGen = CoreGen
    monkeypatch.setitem(sys.modules, "gen_wmcore", fake)
    monkeypatch.setattr(sc, "ROOT", tmp_path)
    monkeypatch.setattr(sc, "tool_available", lambda name: False)
    sc.FINDINGS.clear()
    sc.check_s6_rtl(tmp_path / "lint")
    assert any(f[0] == "S6" and f[1] == "warning" and "E16" in f[3] for f in sc.FINDINGS)


def test_s11_reports_grammar_only(monkeypatch, tmp_path):
    """Verifies: check_s10_s11_c | Design: DES-PRC-STATIC-115 | MRD PRC-06"""
    root = tmp_path / "repo"
    lint = tmp_path / "lint"
    lint.mkdir()
    (root / "tests/os/xv6").mkdir(parents=True)
    (root / "tests/os/xv6/test_timer_devintr.c").write_text("int main(void) { return 0; }\n")
    monkeypatch.setattr(sc, "ROOT", root)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv[0])
        if argv[0] == "clang" and "-x" in argv:
            return SimpleNamespace(returncode=1, stdout="",
                                   stderr="parse.c:3:2: error: expected ';' after expression\n")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sc.subprocess, "run", fake_run)
    sc.FINDINGS.clear()
    sc.check_s10_s11_c({"bwm:fixture.c": "int f(void) { return 0 }\n"}, lint)
    assert "gcc" in calls and "clang" in calls
    assert any(f[0] == "S11" and "expected ';' after" in f[3] for f in sc.FINDINGS)


def test_s12_finds_unbalanced(tmp_path, monkeypatch):
    """Verifies: check_s12_md | Design: DES-PRC-STATIC-116 | MRD PRC-06"""
    root = tmp_path / "repo"
    md = root / "gen/isb/gcc/out/bwm"
    md.mkdir(parents=True)
    (md / "broken.md").write_text('(define_insn "broken" [(set (match_operand:SI 0 "x") (reg:SI 1))]\n')
    monkeypatch.setattr(sc, "ROOT", root)
    sc.FINDINGS.clear()
    sc.check_s12_md()
    assert any(f[0] == "S12" and f[1] == "error" and "unbalanced" in f[3] for f in sc.FINDINGS)


def test_s7_finds_bad_json(tmp_path, monkeypatch):
    """Verifies: check_s7_shell_json | Design: DES-PRC-STATIC-117 | MRD PRC-06"""
    root = tmp_path / "repo"
    (root / "containers/indic").mkdir(parents=True)
    (root / "containers/indic/entry.sh").write_text("#!/bin/sh\necho \"unterminated\n")
    notebooks = root / "notebooks"
    notebooks.mkdir()
    notebook = notebooks / "indic_linux_boot.ipynb"
    notebook.write_text("{not valid json")
    monkeypatch.setattr(sc, "ROOT", root)
    monkeypatch.setattr(sc.subprocess, "run",
                        lambda *args, **kwargs: SimpleNamespace(returncode=1, stderr="syntax error", stdout=""))
    sc.FINDINGS.clear()
    sc.check_s7_shell_json()
    assert any(f[0] == "S7" and f[1] == "error" and "syntax error" in f[3] for f in sc.FINDINGS)
    assert any(f[0] == "S7" and f[1] == "error" and str(notebook.relative_to(root)) in f[2] for f in sc.FINDINGS)
