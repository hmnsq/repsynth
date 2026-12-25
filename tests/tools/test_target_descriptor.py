# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of tools/target_descriptor.py (design DES-LANE-DESC-101 and 102; architecture AD-23; contract J5).
Checks: DES-LANE-DESC-101, DES-LANE-DESC-102
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "lanes"))
sys.path.insert(0, str(ROOT / "gen" / "isb"))

import target_descriptor  # noqa: E402
import wmselfhost  # noqa: E402


def test_descriptor_schema_axis(tmp_path):
    """DES-LANE-DESC-101: the five points of the descriptor against the schema:
    (1) emitted for bwm without evidence, valid;
    (2) evidence added without sysroot and toolchain_bin, invalid (the schema's `then`);
    (3) complete with evidence, sysroot and toolchain_bin, valid;
    (4) `word.register_bits` edited to another number, refused by comparison with datamodel.definition;
    (5) an unknown extra key, valid.
    Command: python3 -m pytest tests/tools/test_target_descriptor.py::test_descriptor_schema_axis
    """
    # Point 1: emitted for bwm without evidence -> valid, and --check reports identical.
    out_path = target_descriptor.emit("bwm", out_dir=tmp_path)
    assert out_path == tmp_path / "bwm.yaml"
    assert out_path.is_file()
    doc = yaml.safe_load(out_path.read_text(encoding="utf-8"))
    assert "evidence" not in doc
    assert doc["name"] == "bwm"
    assert doc["triple"] == "bwm-unknown-linux-gnu"
    target_descriptor.validate_descriptor(doc)
    target_descriptor.check_against_datamodel(doc, "bwm")
    assert target_descriptor.main(["bwm", "--check", "--out-dir", str(tmp_path)]) == 0

    # Point 2: evidence added without sysroot and toolchain_bin -> refused by schema's if/then.
    bad_ev = copy.deepcopy(doc)
    bad_ev["evidence"] = {
        "host": "builder-01",
        "date": "2026-11-27T10:00:00Z",
        "build_log": str(tmp_path / "build.log"),
        "toolchain_sha256": "a" * 64,
    }
    with pytest.raises(jsonschema.ValidationError):
        target_descriptor.validate_descriptor(bad_ev)

    # Point 3: complete with evidence, sysroot, and toolchain_bin -> valid.
    complete = copy.deepcopy(bad_ev)
    complete["sysroot"] = str(tmp_path / "sysroot")
    complete["toolchain_bin"] = str(tmp_path / "toolchain/bin")
    target_descriptor.validate_descriptor(complete)

    # Point 4: word.register_bits edited to another number -> refused by datamodel comparison.
    drifted = copy.deepcopy(doc)
    drifted["word"]["register_bits"] = 32
    with pytest.raises(ValueError, match="register_bits"):
        target_descriptor.check_against_datamodel(drifted, "bwm")

    # Point 5: unknown extra key -> valid (schema allows extension keys).
    extra = copy.deepcopy(doc)
    extra["vendor_note"] = "optional metadata"
    target_descriptor.validate_descriptor(extra)

    # Unknown instance is refused by emit().
    with pytest.raises(ValueError, match="unknown"):
        target_descriptor.emit("nonexistent_machine_xyz", out_dir=tmp_path)

    # Modifying tracked descriptor causes --check to exit 1.
    out_path.write_text(out_path.read_text(encoding="utf-8") + "# drift\n", encoding="utf-8")
    assert target_descriptor.main(["bwm", "--check", "--out-dir", str(tmp_path)]) == 1


def test_evidence_written_by_the_lane_only(tmp_path):
    """DES-LANE-DESC-102: emit() never writes `evidence`; record_evidence() of lanes/wmselfhost.py writes it
    with the host, the date, the logs, and the toolchain's SHA-256; a descriptor whose `evidence` was
    written without the logs present is refused.
    Command: python3 -m pytest tests/tools/test_target_descriptor.py::test_evidence_written_by_the_lane_only
    """
    desc_path = target_descriptor.emit("bwm", out_dir=tmp_path)
    initial = yaml.safe_load(desc_path.read_text(encoding="utf-8"))
    assert "evidence" not in initial

    # Missing build_log must be refused before modifying the descriptor.
    missing_log = tmp_path / "does_not_exist.log"
    with pytest.raises(FileNotFoundError, match="build_log"):
        wmselfhost.record_evidence("bwm", missing_log, descriptor_dir=tmp_path)
    assert "evidence" not in yaml.safe_load(desc_path.read_text(encoding="utf-8"))

    # Create mock build_log, boot_log, and mock toolchain directory.
    build_log = tmp_path / "build.log"
    boot_log = tmp_path / "boot.log"
    build_log.write_text("native binutils and gcc build complete\n", encoding="utf-8")
    boot_log.write_text("bwm login: root\n", encoding="utf-8")

    tc_dir = tmp_path / "toolchain_bin"
    tc_dir.mkdir()
    (tc_dir / "bwm-linux-gnu-gcc").write_bytes(b"ELF-mock-compiler")
    sysroot_dir = tmp_path / "sysroot"
    sysroot_dir.mkdir()

    # Missing boot_log when explicitly supplied must also be refused.
    with pytest.raises(FileNotFoundError, match="boot_log"):
        wmselfhost.record_evidence(
            "bwm",
            build_log,
            boot_log=tmp_path / "missing_boot.log",
            descriptor_dir=tmp_path,
            toolchain_dir=tc_dir,
            sysroot=sysroot_dir,
        )

    # Valid call records evidence and updates the descriptor cleanly.
    updated_path = wmselfhost.record_evidence(
        "bwm",
        build_log,
        boot_log=boot_log,
        descriptor_dir=tmp_path,
        toolchain_dir=tc_dir,
        sysroot=sysroot_dir,
    )
    assert updated_path == desc_path
    updated = yaml.safe_load(updated_path.read_text(encoding="utf-8"))
    target_descriptor.validate_descriptor(updated)
    target_descriptor.verify_evidence(updated)

    ev = updated["evidence"]
    assert isinstance(ev["host"], str) and ev["host"]
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", ev["date"])
    assert ev["build_log"] == str(build_log)
    assert ev["boot_log"] == str(boot_log)
    assert re.match(r"^[0-9a-f]{64}$", ev["toolchain_sha256"])
    assert updated["sysroot"] == str(sysroot_dir)
    assert updated["toolchain_bin"] == str(tc_dir)

    # A descriptor whose evidence references a missing log file is refused by verify_evidence().
    forged = copy.deepcopy(updated)
    forged["evidence"]["build_log"] = str(tmp_path / "removed_build.log")
    with pytest.raises(FileNotFoundError, match="build_log"):
        target_descriptor.verify_evidence(forged)
