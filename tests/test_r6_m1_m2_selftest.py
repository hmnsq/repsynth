# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Unit tests for r6-M1 (absent ISB/QEMU and HDL/cocotb preconditions) and r6-M2 (absent XSC
sibling checkouts such as ../subcore), plus negative control ensuring missed runnable mutants
still exit 1."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

from repsynth import records
from repsynth import selftest as selftest_mod
from repsynth.lanes import hdl, isb, selftest_hdl, selftest_isb, xsc


def _patch_isolated_root(monkeypatch, tmp_path: Path) -> None:
    """Redirect report and run-record writes into tmp_path."""
    monkeypatch.setattr(records, "ROOT", tmp_path)
    monkeypatch.setattr(selftest_mod, "ROOT", tmp_path)
    monkeypatch.setattr(xsc, "ROOT", tmp_path)

    orig_write_record = records.write_record
    orig_write_status = records.write_status

    def _write_record(*args, **kwargs):
        kwargs.setdefault("root", tmp_path)
        return orig_write_record(*args, **kwargs)

    def _write_status(*args, **kwargs):
        kwargs.setdefault("root", tmp_path)
        return orig_write_status(*args, **kwargs)

    monkeypatch.setattr(selftest_mod, "write_record", _write_record)
    monkeypatch.setattr(xsc, "write_record", _write_record)
    monkeypatch.setattr(xsc, "write_status", _write_status)
    monkeypatch.setattr(selftest_isb, "write_record", _write_record)


def test_r6_m1_absent_isb_qemu_reports_not_established_without_file_not_found(monkeypatch, tmp_path: Path):
    """Absent .cache/isb/qemu must not raise FileNotFoundError and must report QEMU mutants as not established."""
    _patch_isolated_root(monkeypatch, tmp_path)
    monkeypatch.setattr(isb, "QTREE", tmp_path / ".cache" / "isb" / "qemu")
    monkeypatch.setattr(isb, "QBUILD", tmp_path / ".cache" / "isb" / "qemu-build")

    # Stub spec_mutants so this unit test exercises qemu_mutants + aggregator deterministically and fast.
    monkeypatch.setattr(
        selftest_isb,
        "spec_mutants",
        lambda: {
            "spec-drift": {"caught": True, "refusal": "instance_derivation: FAIL"},
            "ref-swapped": {"caught": True, "refusal": "homomorphism: FAIL"},
            "asm-opcode": {
                "caught": False,
                "status": "not established",
                "not_established": True,
                "refusal": "not established: missing precondition .cache/isb/customasm/bin/customasm",
            },
        },
    )

    rc = selftest_mod.selftest("isb")
    assert rc == 0

    rep = json.loads((tmp_path / "reports" / "mutation" / "selftest_isb.json").read_text(encoding="utf-8"))
    assert rep["planted"] == 2
    assert rep["caught"] == 2
    assert rep["not_established"] == 9
    isb_entries = rep["lanes"]["isb"]
    for machine in ("bwm", "twm"):
        for mid, _, _ in selftest_isb.QM:
            entry = isb_entries[f"qemu:{machine}:{mid}"]
            assert entry["caught"] is False
            assert entry["not_established"] is True
            assert entry["status"] == "not established"
            assert ".cache/isb/qemu" in entry["refusal"]


def test_r6_m1_absent_isb_qemu_build_reports_not_established(monkeypatch, tmp_path: Path):
    """When .cache/isb/qemu exists but .cache/isb/qemu-build is absent, report .cache/isb/qemu-build missing."""
    _patch_isolated_root(monkeypatch, tmp_path)
    qtree = tmp_path / ".cache" / "isb" / "qemu"
    (qtree / "target" / "bwm").mkdir(parents=True)
    (qtree / "target" / "twm").mkdir(parents=True)
    monkeypatch.setattr(isb, "QTREE", qtree)
    monkeypatch.setattr(isb, "QBUILD", tmp_path / ".cache" / "isb" / "qemu-build")

    res = selftest_isb.qemu_mutants()
    assert len(res) == 8
    for key, entry in res.items():
        assert entry["caught"] is False
        assert entry["not_established"] is True
        assert entry["status"] == "not established"
        assert ".cache/isb/qemu-build" in entry["refusal"], key


def test_r6_m1_absent_cocotb_reports_hdl_not_established(monkeypatch, tmp_path: Path):
    """Absent cocotb environment must report all 14 HDL mutants as not established and exit 0."""
    _patch_isolated_root(monkeypatch, tmp_path)
    monkeypatch.setattr(hdl, "VENV", tmp_path / ".cache" / "hdl" / "cocotb19")
    orig_which = shutil.which
    monkeypatch.setattr(
        shutil,
        "which",
        lambda cmd, *a, **kw: None if cmd == "cocotb-config" else orig_which(cmd, *a, **kw),
    )

    rc = selftest_mod.selftest("hdl")
    assert rc == 0

    rep = json.loads((tmp_path / "reports" / "mutation" / "selftest_hdl.json").read_text(encoding="utf-8"))
    assert rep["planted"] == 0
    assert rep["caught"] == 0
    assert rep["not_established"] == 14
    hdl_entries = rep["lanes"]["hdl"]
    assert len(hdl_entries) == 14
    for key, entry in hdl_entries.items():
        assert entry["caught"] is False
        assert entry["not_established"] is True
        assert entry["status"] == "not established"
        assert "cocotb" in entry["refusal"], key


def test_r6_m1_absent_verilator_and_ghdl_reports_simulator_precondition(monkeypatch, tmp_path: Path):
    """Absent verilator and ghdl must name the missing simulator preconditions."""
    _patch_isolated_root(monkeypatch, tmp_path)
    monkeypatch.setattr(hdl, "VENV", tmp_path / ".cache" / "hdl" / "cocotb19")
    orig_which = shutil.which
    monkeypatch.setattr(
        shutil,
        "which",
        lambda cmd, *a, **kw: None if cmd in ("verilator", "ghdl") else orig_which(cmd, *a, **kw),
    )

    res = selftest_hdl.selftest()
    assert len(res) == 14
    for key, entry in res.items():
        assert entry["not_established"] is True
        assert entry["status"] == "not established"
        expected_sim = "verilator" if "on verilator" in key else "ghdl"
        assert expected_sim in entry["refusal"], key


def test_r6_m2_absent_subcore_returns_not_established_without_system_exit(monkeypatch, tmp_path: Path):
    """Absent ../subcore (and REPSYNTH_SUBCORE) must not raise SystemExit; report is written and exits 0."""
    _patch_isolated_root(monkeypatch, tmp_path)
    monkeypatch.setattr(xsc, "SUBCORE", tmp_path / "missing_subcore")
    monkeypatch.setattr(xsc, "MECHSIM", tmp_path / "missing_mechsim")
    monkeypatch.setattr(xsc, "ANASIM", tmp_path / "missing_anasim")
    orig_find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, package=None: None if name == "qutip" else orig_find_spec(name, package),
    )

    rc = selftest_mod.selftest("xsc")
    assert rc == 0

    xsc_rep = json.loads((tmp_path / "reports" / "xsc" / "selftest.json").read_text(encoding="utf-8"))
    for sub in ("mechanical", "analogue", "digital"):
        entry = xsc_rep[f"wrong scale factor ({sub})"]
        assert entry["caught"] is False
        assert entry["not_established"] is True
        assert entry["status"] == "not established"
        assert "subcore" in entry["refusal"]

    q_entry = xsc_rep["reversed qubit order (quantum)"]
    assert q_entry["deferred"] is True
    assert q_entry["status"] == "deferred"
    assert q_entry["refusal"] == xsc.QNT01_DEFERRED_REASON

    mut_rep = json.loads((tmp_path / "reports" / "mutation" / "selftest_xsc.json").read_text(encoding="utf-8"))
    assert mut_rep["planted"] == 0
    assert mut_rep["caught"] == 0
    assert mut_rep["deferred"] == 1
    assert mut_rep["not_established"] == 3


def test_r6_m1_m2_negative_control_missed_runnable_mutant_still_exits_1(monkeypatch, tmp_path: Path):
    """Negative control: even when other mutants are not established or deferred, a missed runnable mutant exits 1."""
    _patch_isolated_root(monkeypatch, tmp_path)
    monkeypatch.setattr(isb, "QTREE", tmp_path / ".cache" / "isb" / "qemu")
    monkeypatch.setattr(isb, "QBUILD", tmp_path / ".cache" / "isb" / "qemu-build")
    monkeypatch.setattr(
        selftest_isb,
        "spec_mutants",
        lambda: {
            "spec-drift": {"caught": True, "refusal": "instance_derivation: FAIL"},
            "ref-swapped": {"caught": False, "refusal": "missed planted defect (negative control)"},
        },
    )

    rc = selftest_mod.selftest("isb")
    assert rc == 1

    rep = json.loads((tmp_path / "reports" / "mutation" / "selftest_isb.json").read_text(encoding="utf-8"))
    assert rep["planted"] == 2
    assert rep["caught"] == 1
    assert rep["not_established"] == 8
