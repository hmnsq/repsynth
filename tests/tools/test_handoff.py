# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests for the generated tester hand-off (PRC-06, PRC-07).

These tests exercise pure rendering and the CLI's registry-to-audience path.
They do not execute any test named by the registry.
"""

from pathlib import Path

import yaml

from tools import handoff


def _registry():
    return {
        "protocol": "Brigade Working Protocol v0.3",
        "tests": [
            {
                "id": "ready-one",
                "component": "RC1",
                "command": "python3 -m pytest tests/test_one.py -q",
                "requirements": ["python3", "pytest"],
                "expected": "one passes",
                "verifier": "peer",
                "state": "posted",
            },
            {
                "id": "failed-two",
                "component": "RC2",
                "command": "python3 -m pytest tests/test_two.py -q",
                "requirements": [],
                "expected": "failure retained",
                "verifier": "peer",
                "state": "failed",
            },
            {
                "id": "waiting-three",
                "component": "RC3",
                "command": "python3 -m pytest tests/test_three.py -q",
                "requirements": [],
                "expected": "not ready",
                "verifier": "peer",
                "state": "skeleton",
            },
        ],
    }


def test_every_test_registered():
    """Verifies: the element | Design: DES-PRC-HANDOFF-101 | MRD PRC-06"""
    registry_path = handoff.ROOT / "tests" / "registry.yaml"
    registry = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    rows = [
        row for row in registry["tests"]
        if "tests/tools/test_handoff.py::" in row.get("command", "")
    ]
    expected = {
        "test_every_test_registered",
        "test_tasks_copy_commands",
        "test_void_record_keeps_logs",
        "test_main_writes_three_audiences",
    }
    registered = {
        row["command"].split("::", 1)[1]
        for row in rows
    }
    assert registered == expected
    assert len(rows) == len(expected)
    assert len({row["id"] for row in rows}) == len(rows)
    for row in rows:
        assert row["component"] == "ARC-PRC-HANDOFF"
        assert row["expected"] == "passes"
        assert row["verifier"] == "a peer, never Darkknight"
        assert row["state"] == "posted"
        assert row["requirements"]


def test_tasks_copy_commands():
    """Verifies: tasks | Design: DES-PRC-HANDOFF-102 | MRD PRC-06"""
    registry = _registry()
    ready_commands = [
        registry["tests"][0]["command"],
        registry["tests"][1]["command"],
    ]
    for audience in ("laptop", "notebook", "peer"):
        rendered = handoff.tasks(registry, audience)
        for command in ready_commands:
            assert command in rendered
        assert registry["tests"][2]["command"] not in rendered
        assert "Not yet ready (skeletons until phase 5 fills them): 1 tests." in rendered
    laptop = handoff.tasks(registry, "laptop")
    assert "Needs: python3, pytest" in laptop
    assert "Expected: failure retained" in laptop
    notebook = handoff.tasks(registry, "notebook")
    assert "!python3 -m pytest tests/test_one.py -q" in notebook
    peer = handoff.tasks(registry, "peer")
    assert "- `python3 -m pytest tests/test_two.py -q` (failed-two)" in peer


def test_void_record_keeps_logs(tmp_path):
    """Verifies: void_record | Design: DES-PRC-HANDOFF-103 | MRD PRC-07"""
    log = tmp_path / "deliverables" / "dark-knight" / "void-runs" / "run-001.log"
    log.parent.mkdir(parents=True)
    original = b"runner output\x00must remain byte-for-byte"
    log.write_bytes(original)
    rendered = handoff.void_record(
        "2026-11-13",
        [{
            "file": str(log),
            "command": "pytest tests/test_example.py | tee run.log",
            "what": "the run preceded author approval",
        }],
    )
    assert str(log) in rendered
    assert "`pytest tests/test_example.py / tee run.log`" in rendered
    assert "the run preceded author approval" in rendered
    assert log.read_bytes() == original


def test_main_writes_three_audiences(tmp_path, monkeypatch, capsys):
    """Verifies: main | Design: DES-PRC-HANDOFF-104 | MRD PRC-06"""
    registry = _registry()
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "registry.yaml").write_text(
        yaml.safe_dump(registry, sort_keys=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(handoff, "ROOT", tmp_path)

    assert handoff.main(["ignored-argument"]) == 0
    expected = "".join(
        handoff.tasks(registry, audience) + "\n"
        for audience in ("laptop", "notebook", "peer")
    )
    assert capsys.readouterr().out == expected
