# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests for DES-PRC-MISRA-101..106 (MRD PRC-04 and PRC-05).

The data is provisional until the licensed MISRA C:2025 and MISRA C++:2023
editions are checked under Q-013. These tests validate structure and fail-closed
record generation; they do not assert standards compliance.
"""

import json
import re

import pytest
import yaml

from tools import misra_records


def test_guidelines_complete():
    """Verifies: guideline rows are unique, structurally complete and explicitly provisional.
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-101
    """
    path = misra_records.MISRA / "guidelines.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    guidelines = misra_records.load_guidelines(path)

    assert document["edition_drafted"].startswith("MISRA C:2012")
    assert "to confirm" in document["edition_drafted"]
    assert guidelines
    ids = [row["id"] for row in guidelines]
    assert len(ids) == len(set(ids))
    for row in guidelines:
        assert row["id"].startswith(("Rule ", "Dir "))
        assert row["category"] in {"mandatory", "required", "advisory"}
        assert isinstance(row.get("summary", ""), str)
        assert isinstance(row.get("construction", []), list)
        assert isinstance(row.get("tool", []), list)
        assert isinstance(row.get("review", False), bool)
        # Q-013 is answered: keep provisional entries visibly marked where current-edition coverage is not substantiated.
        assert row.get("confirm") is True


def test_template_rules_name_guidelines():
    """Verifies: every template rule names at least one declared guideline.
    Traces: MRD PRC-04, PRC-05 | Design: DES-PRC-MISRA-102
    """
    guidelines_path = misra_records.MISRA / "guidelines.yaml"
    rules_path = misra_records.MISRA / "template_rules.yaml"
    guidelines = misra_records.load_guidelines(guidelines_path)
    rules = misra_records.load_template_rules(rules_path)

    known = {row["id"] for row in guidelines}
    assert rules
    rule_ids = [row["id"] for row in rules]
    assert len(rule_ids) == len(set(rule_ids))
    for rule in rules:
        assert rule["construct"].strip()
        assert rule["guidelines"]
        assert set(rule["guidelines"]) <= known


def test_unapproved_deviation_is_a_finding(tmp_path):
    """Verifies: a deviation without approval is retained as a GCS problem.
    Traces: MRD PRC-05 | Design: DES-PRC-MISRA-103
    """
    folder = tmp_path / "deviations"
    folder.mkdir()
    (folder / "DEV-001.md").write_text(
        "- Guideline and category: Rule 15.1 (required)\n"
        "- Place: generated/example.c\n"
        "- The upstream practice: structured cleanup path\n"
        "- Evidence that it is robust: upstream contract requires cleanup\n"
        "- Risk control: bounded resource lifetime\n"
        "- Approved by: \n",
        encoding="utf-8",
    )

    deviations = misra_records.load_deviations(folder)
    assert len(deviations) == 1
    assert deviations[0].id == "DEV-001"
    assert deviations[0].guideline == "Rule 15.1"
    assert deviations[0].place == "generated/example.c"
    assert deviations[0].approved_by == ""

    guidelines = [{"id": "Rule 15.1", "category": "required"}]
    report = misra_records.gcs(
        guidelines,
        [("Rule 15.1", "generated/example.c", 42, "goto used", "DEV-001")],
        deviations,
    )
    assert "Problems: 1." in report
    assert "deviation DEV-001 has no approval" in report


def test_gep_has_every_guideline():
    """Verifies: GEP contains one generated row per guideline and reports gaps.
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-104
    """
    guidelines = [
        {"id": "Rule 1.1", "category": "required", "summary": "first",
         "construction": ["TR-01"], "tool": ["cppcheck"], "review": True},
        {"id": "Dir 1.1", "category": "advisory", "summary": "second",
         "construction": [], "tool": [], "review": False},
    ]
    rules = [{"id": "TR-01", "construct": "compound bodies", "guidelines": ["Rule 1.1"]}]

    report = misra_records.gep(guidelines, rules)
    rows = [line for line in report.splitlines() if re.fullmatch(r"\|\s*(?:Rule|Dir)\s+\d+\.\d+\s*\|.*", line)]
    assert len(rows) == len(guidelines)
    assert "| Rule 1.1 | required | first | TR-01 | cppcheck | yes |  |" in report
    assert "| Dir 1.1 | advisory | second |  |  |  |  |" in report
    assert "Guidelines with no means of enforcement: 1." in report
    assert "| TR-01 | compound bodies | Rule 1.1 |" in report


def test_gcs_refuses_mandatory_deviation():
    """Verifies: mandatory guidelines cannot be reported as deviated.
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-105
    """
    deviation = misra_records.Deviation(
        id="DEV-002",
        guideline="Rule 1.1",
        place="generated/example.c",
        upstream_practice="",
        evidence="",
        risk_control="",
        approved_by="Abhishek Choudhary",
    )
    with pytest.raises(ValueError, match=r"Rule 1\.1 is mandatory and cannot be deviated"):
        misra_records.gcs(
            [{"id": "Rule 1.1", "category": "mandatory"}],
            [("Rule 1.1", "generated/example.c", 7, "finding", "DEV-002")],
            [deviation],
        )


def test_main_writes_both(tmp_path, monkeypatch):
    """Verifies: main writes the GEP and GCS from the configured input paths.
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-106
    """
    misra = tmp_path / "compliance" / "misra"
    deviations = misra / "deviations"
    reports = tmp_path / "reports"
    deviations.mkdir(parents=True)
    reports.mkdir()
    (misra / "guidelines.yaml").write_text(
        yaml.safe_dump({"guidelines": [
            {"id": "Rule 1.1", "category": "required", "summary": "summary",
             "construction": ["TR-01"], "tool": [], "review": True}
        ]}),
        encoding="utf-8",
    )
    (misra / "template_rules.yaml").write_text(
        yaml.safe_dump({"rules": [
            {"id": "TR-01", "construct": "compound bodies", "guidelines": ["Rule 1.1"]}
        ]}),
        encoding="utf-8",
    )
    (reports / "misra_findings.json").write_text("[]", encoding="utf-8")

    monkeypatch.setattr(misra_records, "MISRA", misra)
    monkeypatch.setattr(misra_records, "ROOT", tmp_path)

    assert misra_records.main([]) == 0
    gep = (misra / "GEP.md").read_text(encoding="utf-8")
    gcs = (misra / "GCS.md").read_text(encoding="utf-8")
    assert "# Guideline enforcement plan" in gep
    assert "| Rule 1.1 | required | summary | TR-01 |" in gep
    assert "# Guideline compliance summary" in gcs
    assert "| Rule 1.1 | required | no finding | 0 |  |" in gcs
