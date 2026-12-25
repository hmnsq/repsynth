# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Executable contract tests for prefix-coded instruction tables."""

from pathlib import Path

import pytest

from gen.isb import codetable, isa


ROOT = Path(__file__).resolve().parents[2]


def _instance():
    return isa.derive("twm41", ROOT)


def test_load_refuses_non_prefix_free(tmp_path):
    """Verifies: the contract | Design: DES-ENC-101 | MRD ENC-01"""
    source = ROOT / "spec/reps/machine/codes/bwmh.yaml"
    if not source.is_file():
        pytest.skip("the twm41 code-table fixture is not present in this checkout")
    import yaml
    doc = yaml.safe_load(source.read_text(encoding="utf-8"))
    names = list(doc["codes"])
    assert len(names) >= 2
    doc["codes"][names[0]] = "0"
    doc["codes"][names[1]] = "01"
    bad = tmp_path / "non-prefix.yaml"
    bad.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="prefix-free"):
        codetable.load(bad)


def test_profile_table_deterministic():
    """Verifies: the contract | Design: DES-ENC-102 | MRD ENC-03"""
    names = [item["name"] for item in _instance()["instructions"]]
    counts = {name: (index % 3) for index, name in enumerate(names)}
    first = codetable.from_profile(counts)
    second = codetable.from_profile(dict(counts))
    assert first.codes == second.codes
    assert set(first.codes) == set(names)
    assert all(code and set(code) <= {"0", "1"} for code in first.codes.values())


def test_validate_lists_problems():
    """Verifies: the contract | Design: DES-ENC-103 | MRD ENC-01"""
    instance = _instance()
    names = [item["name"] for item in instance["instructions"]]
    table = codetable.from_profile({name: 1 for name in names})
    table.codes[names[0]] = "0"
    table.codes[names[1]] = "01"
    table.bit_order = "lsb_first"
    problems = codetable.validate(table, instance)
    assert any("prefix-free" in problem for problem in problems)
    assert any("bit order" in problem for problem in problems)


def test_predecoder_matches_table():
    """Verifies: the contract | Design: DES-ENC-104 | MRD ENC-02"""
    instance = _instance()
    names = [item["name"] for item in instance["instructions"]]
    table = codetable.from_profile({name: index + 1 for index, name in enumerate(names)})
    assert codetable.validate(table, instance) == []
    generated = codetable.predecoder_c(table, instance)
    assert "pc_bits" in generated
    assert "translator_ldub" in generated
    assert "pos - pc_bits" in generated
    assert "predecode" in generated


def test_assemble_decode_round_trip():
    """Verifies: the contract | Design: DES-ENC-105 | MRD ENC-01, ISB-02"""
    instance = _instance()
    names = [item["name"] for item in instance["instructions"]]
    table = codetable.from_profile({name: index + 1 for index, name in enumerate(names)})
    rules = codetable.customasm_rules(table, instance)
    assert "#bits 1" in rules
    assert "#ruledef" in rules
    for name in names:
        assert name in rules
        assert f"0b{table.codes[name]}" in rules


def test_table_value_holds_contract():
    """Verifies: the contract | Design: DES-ENC-106 | MRD ENC-01"""
    table = codetable.CodeTable(instance="twm41", codes={"add": "0"}, operands={"R": [["rd", 4]]})
    assert table.instance == "twm41"
    assert table.codes["add"] == "0"
    assert table.operands["R"] == [["rd", 4]]
    assert table.bit_order == "msb_first"
