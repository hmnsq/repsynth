# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Owner Ruling 3B (QNT-01): XSC selftest defers the quantum mutant when qutip is absent offline,
passes with exit code 0 when all 3/3 active mutants (mechanical, analogue, digital) are caught,
and still fails with exit code 1 if any active mutant is missed."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from repsynth import records
from repsynth import selftest as selftest_mod
from repsynth.lanes import xsc


def _patch_isolated_root(monkeypatch, tmp_path: Path) -> None:
    """Redirect all selftest report and run-record writes into tmp_path."""
    monkeypatch.setattr(records, "ROOT", tmp_path)
    monkeypatch.setattr(xsc, "ROOT", tmp_path)
    monkeypatch.setattr(selftest_mod, "ROOT", tmp_path)

    orig_write_record = records.write_record
    orig_write_status = records.write_status

    def _write_record(*args, **kwargs):
        kwargs.setdefault("root", tmp_path)
        return orig_write_record(*args, **kwargs)

    def _write_status(*args, **kwargs):
        kwargs.setdefault("root", tmp_path)
        return orig_write_status(*args, **kwargs)

    monkeypatch.setattr(xsc, "write_record", _write_record)
    monkeypatch.setattr(xsc, "write_status", _write_status)
    monkeypatch.setattr(selftest_mod, "write_record", _write_record)


def _fake_compile_and_run(*, missed_substrate: str | None = None):
    """Stub compile_and_run returning clean vs mutated errors without invoking external simulators."""
    def _stub(model_id: str, substrate: str, *, mutate_scale: float = 1.0, reverse_order: bool = False) -> dict:
        if substrate == "quantum":
            if reverse_order:
                err = 1e-6 if missed_substrate == "quantum" else 0.5
                return {"model": model_id, "substrate": substrate, "error": err}
            return {"model": model_id, "substrate": substrate, "error": 1e-6}
        if mutate_scale != 1.0:
            err = 1e-6 if missed_substrate == substrate else 5e-2
            return {"model": model_id, "substrate": substrate, "error": err}
        return {"model": model_id, "substrate": substrate, "error": 1e-6}
    return _stub


def test_absent_qutip_defers_quantum_and_passes_when_three_active_caught(monkeypatch, tmp_path: Path):
    _patch_isolated_root(monkeypatch, tmp_path)
    monkeypatch.setattr(xsc, "compile_and_run", _fake_compile_and_run())
    orig_find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, package=None: None if name == "qutip" else orig_find_spec(name, package),
    )

    rc = selftest_mod.selftest("xsc")
    assert rc == 0

    xsc_report = json.loads((tmp_path / "reports" / "xsc" / "selftest.json").read_text(encoding="utf-8"))
    for sub in ("mechanical", "analogue", "digital"):
        entry = xsc_report[f"wrong scale factor ({sub})"]
        assert entry["caught"] is True
        assert not entry.get("deferred")

    q_entry = xsc_report["reversed qubit order (quantum)"]
    assert q_entry["caught"] is False
    assert q_entry["deferred"] is True
    assert q_entry["status"] == "deferred"
    assert q_entry["refusal"] == "DEFERRED (QNT-01 / Ruling 3B: qutip absent offline)"

    mut_report = json.loads((tmp_path / "reports" / "mutation" / "selftest_xsc.json").read_text(encoding="utf-8"))
    assert mut_report["planted"] == 3
    assert mut_report["caught"] == 3
    assert mut_report["deferred"] == 1


@pytest.mark.parametrize("missed_substrate", ["mechanical", "analogue", "digital"])
def test_absent_qutip_still_fails_if_any_active_mutant_missed(monkeypatch, tmp_path: Path, missed_substrate: str):
    _patch_isolated_root(monkeypatch, tmp_path)
    monkeypatch.setattr(xsc, "compile_and_run", _fake_compile_and_run(missed_substrate=missed_substrate))
    orig_find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, package=None: None if name == "qutip" else orig_find_spec(name, package),
    )

    assert xsc.selftest_run() == 1
    assert selftest_mod.selftest("xsc") == 1

    mut_report = json.loads((tmp_path / "reports" / "mutation" / "selftest_xsc.json").read_text(encoding="utf-8"))
    assert mut_report["planted"] == 3
    assert mut_report["caught"] == 2
    assert mut_report["deferred"] == 1


def test_present_qutip_runs_quantum_and_requires_catch(monkeypatch, tmp_path: Path):
    _patch_isolated_root(monkeypatch, tmp_path)
    orig_find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, package=None: object() if name == "qutip" else orig_find_spec(name, package),
    )

    monkeypatch.setattr(xsc, "compile_and_run", _fake_compile_and_run())
    assert selftest_mod.selftest("xsc") == 0
    mut_report = json.loads((tmp_path / "reports" / "mutation" / "selftest_xsc.json").read_text(encoding="utf-8"))
    assert mut_report["planted"] == 4
    assert mut_report["caught"] == 4
    assert "deferred" not in mut_report

    monkeypatch.setattr(xsc, "compile_and_run", _fake_compile_and_run(missed_substrate="quantum"))
    assert selftest_mod.selftest("xsc") == 1
