# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests for gen/isb/ayedrive_bridge.py and the C11 RepSynth <-> AyeDrive v6.1.1 bridge.

Verifies: ayedrive_bridge.ayedrive_board_nodes, ayedrive_bridge.render_c_header, ayedrive_bridge.target_header_path | Design: DES-WM-AYEDRIVE-101 | MRD ISB-01, REP-02, REP-04, REP-05, WMS-01
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT / "gen" / "isb"))

import ayedrive_bridge  # noqa: E402


def _find_ayedrive_shared() -> Path | None:
    env_dir = os.environ.get("AYEDRIVE_SHARED_DIR")
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.extend([
        REPO / "ayedrive" / "Shared",
    ])
    for cand in candidates:
        if (cand / "include" / "aye_repsynth_bridge.h").is_file():
            return cand
    return None


def test_target_header_path_respects_j1_invariant_3(tmp_path):
    """Verifies: ayedrive_bridge.target_header_path | Design: DES-WM-AYEDRIVE-101 | J1 Invariant 3

    Behaviour checked: default and --out-dir paths stay outside AyeDrive's zseal tree, and any path inside ayedrive/ is refused.
    """
    default_out = ayedrive_bridge.target_header_path(ROOT)
    assert "ayedrive" not in [p.lower() for p in default_out.parts]
    assert default_out.name == "aye_repsynth_generated_machines.h"

    custom_dir = tmp_path / "j1_generated"
    assert ayedrive_bridge.main(["--out-dir", str(custom_dir)]) == 0
    assert (custom_dir / "aye_repsynth_generated_machines.h").is_file()
    assert ayedrive_bridge.main(["--check", "--out-dir", str(custom_dir)]) == 0

    sealed_dir = tmp_path / "ayedrive" / "Shared" / "include"
    with pytest.raises(ValueError, match="J1 Invariant 3"):
        ayedrive_bridge.target_header_path(ROOT, out_dir=sealed_dir)


def test_bridge_maps_all_instances_and_compiles(tmp_path):
    """Verifies: ayedrive_bridge.ayedrive_board_nodes, ayedrive_bridge.render_c_header | Design: DES-WM-AYEDRIVE-101 | MRD ISB-01, REP-02, REP-04, REP-05, WMS-01

    Behaviour checked: every declared RepSynth machine maps its C-BOARD regions into AyeDrive's 6 physical primitives without hardcoded widths, emits outside AyeDrive's zseal tree, passes --check, and compiles and passes the C11 integration test with AyeDrive's spine.
    """
    names = ayedrive_bridge.all_machine_names(ROOT)
    assert {"bwm", "twm", "bwmh", "twm41", "wm128", "wm32l7", "wm64e40"} <= set(names)
    for n in names:
        spec = ayedrive_bridge.ayedrive_board_nodes(n, ROOT)
        assert spec["name"] == n
        assert len(spec["nodes"]) >= 12
        if n == "wm64e40":
            assert (spec["insn_bits"], spec["insn_bytes"], spec["pc_step"]) == (40, 5, 5)
        if n == "twm41":
            assert spec["has_xlat"] is True and spec["register_bits"] == 82 and spec["memory_word_bits"] == 64
        if n == "twm":
            assert spec["addressable_bits"] == 50

    default_out = ayedrive_bridge.target_header_path(ROOT)
    if not default_out.is_file():
        assert ayedrive_bridge.main([]) == 0
    assert ayedrive_bridge.main(["--check"]) == 0

    gen_dir = tmp_path / "generated_include"
    assert ayedrive_bridge.main(["--out-dir", str(gen_dir)]) == 0
    assert ayedrive_bridge.main(["--check", "--out-dir", str(gen_dir)]) == 0

    if shutil.which("gcc") is None:
        pytest.skip("gcc absent on host")
    aye_shared = _find_ayedrive_shared()
    if aye_shared is None:
        pytest.skip("ayedrive/Shared absent on host")
    exe = tmp_path / "test_repsynth_ayedrive_integration"
    cmd = [
        "gcc",
        "-std=c11",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Wno-unused-function",
        "-Werror",
        "-I",
        str(gen_dir),
        "-I",
        str(aye_shared / "include"),
        str(aye_shared / "tests" / "test_repsynth_ayedrive_integration.c"),
        str(aye_shared / "core" / "aye_repsynth_bridge.c"),
        str(aye_shared / "core" / "ayedrive_spine.c"),
        str(aye_shared / "core" / "device_virtual_model.c"),
        str(aye_shared / "core" / "device_protocol.c"),
        str(aye_shared / "core" / "device_store.c"),
        "-o",
        str(exe),
    ]
    subprocess.run(cmd, check=True)
    res = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    assert "PASS: test_repsynth_ayedrive_integration" in res.stdout
