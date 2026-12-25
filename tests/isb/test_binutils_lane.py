# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""P7.5 lane orchestration retains each per-target acceptance result."""

import json
from pathlib import Path

from repsynth.lanes import isb


def test_each_target_acceptance_is_attached_after_builder_initializes_result(monkeypatch, tmp_path):
    def fake_build(name, pinned, run_dir, results):
        results[name] = {"patch": {"machine": name}}
        return {"image_comparison": {"identical": True}}

    monkeypatch.setattr(isb, "_build_binutils_target", fake_build)
    results = {}
    isb._build_binutils_targets(("bwm", "twm"), Path("/pinned"), tmp_path, results)

    assert results == {
        "bwm": {"patch": {"machine": "bwm"}, "acceptance": {"image_comparison": {"identical": True}}},
        "twm": {"patch": {"machine": "twm"}, "acceptance": {"image_comparison": {"identical": True}}},
    }



def test_roundtrip_expected_reads_little_endian_words(tmp_path):
    expected = tmp_path / "roundtrip.expect"
    expected.write_text("04000000 neg ra=0 rd=0\n04480000 neg ra=2 rd=1\n", encoding="utf-8")

    assert isb._roundtrip_expected(expected) == bytes.fromhex("0000000400004804")


def test_gnu_roundtrip_source_removes_customasm_framing(tmp_path):
    source = tmp_path / "roundtrip.asm"
    output = tmp_path / "out" / "roundtrip.s"
    source.write_text("; comment\n#include \"bwm.cpu.asm\"\n#bank ram\n    neg r0, r0\n    add r1, r2, r3\n",
                      encoding="utf-8")

    isb._gnu_roundtrip_source(source, output)

    assert output.read_text(encoding="utf-8") == "neg r0, r0\nadd r1, r2, r3\n"


def test_copy_binutils_port_inserts_only_after_unique_anchor(monkeypatch, tmp_path):
    generated_root = tmp_path / "generated"
    generated = generated_root / "binutils" / "out" / "bwm"
    generated.mkdir(parents=True)
    (generated / "include" / "opcode").mkdir(parents=True)
    (generated / "include" / "opcode" / "bwm.h").write_text("/* generated opcode header */\n", encoding="utf-8")
    (generated / "patches.json").write_text(json.dumps({
        "machine": "bwm",
        "binutils": "2.47",
        "insertions": [{"file": "gas/configure.tgt", "after": "^moxie-\\*-\\*-\\*\\)$", "line": "bwm-*-*-*)"}],
    }), encoding="utf-8")
    pinned = tmp_path / "pinned"
    (pinned / "gas").mkdir(parents=True)
    (pinned / "gas" / "configure.tgt").write_text("moxie-*-*-*)\n", encoding="utf-8")
    derived = tmp_path / "derived"
    monkeypatch.setattr(isb, "GEN", generated_root)

    result = isb._copy_binutils_port("bwm", pinned, derived)

    assert "gas/configure.tgt" in [row["file"] for row in result["insertions"]]
    assert (derived / "gas" / "configure.tgt").read_text(encoding="utf-8") == "moxie-*-*-*)\nbwm-*-*-*)\n"
    assert (pinned / "gas" / "configure.tgt").read_text(encoding="utf-8") == "moxie-*-*-*)\n"


def test_copy_binutils_port_rejects_non_unique_anchor(monkeypatch, tmp_path):
    generated_root = tmp_path / "generated"
    generated = generated_root / "binutils" / "out" / "bwm"
    generated.mkdir(parents=True)
    (generated / "patches.json").write_text(json.dumps({
        "machine": "bwm",
        "binutils": "2.47",
        "insertions": [{"file": "gas/configure.tgt", "after": "^moxie", "line": "bwm-*-*-*)"}],
    }), encoding="utf-8")
    pinned = tmp_path / "pinned"
    (pinned / "gas").mkdir(parents=True)
    (pinned / "gas" / "configure.tgt").write_text("moxie-*-*-*)\nmoxie-*-*-*)\n", encoding="utf-8")
    monkeypatch.setattr(isb, "GEN", generated_root)

    import pytest

    with pytest.raises(RuntimeError, match="expected one anchor"):
        isb._copy_binutils_port("bwm", pinned, tmp_path / "derived")
