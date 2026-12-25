# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests for ARC-WM-BINUTILS (P7.5).

The split functions are compared with the carried monolithic renderers, not with hand-written approximations.
The config.sub check uses the checksum-pinned binutils 2.47 script in a temporary copy. These tests are run by
the designated testers; the implementer does not run them (BUILD_PROTOCOL.md section 5).
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
sys.path.insert(0, str(ROOT / "gen" / "isb" / "binutils"))
sys.path.insert(0, str(ROOT / "tools"))

import gen_binutils  # noqa: E402
import gen_dynlink  # noqa: E402
import isa  # noqa: E402
import priv  # noqa: E402


def _machines():
    return [(name, priv.derive_priv(name)) for name in sorted(isa.instances())]


def test_split_is_byte_identical():
    """Verifies: gen_binutils.tc_c | Design: DES-WM-BINUTILS-102 | MRD ISB-03

    Behaviour checked: the split gas generator emits exactly the carried tc-<m>.c for bwm and twm.
    Command: python3 -m pytest tests/isb/test_gen_binutils.py::test_split_is_byte_identical
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    for name, machine in _machines():
        assert gen_binutils.tc_c(machine, name.upper()) == gen_binutils._tc_c_0_3_3(machine, name.upper())


def test_backend_split_is_byte_identical():
    """Verifies: gen_dynlink.backend_c | Design: DES-WM-BINUTILS-103 | MRD ISB-03, WMS-02

    Behaviour checked: the split ELF64 backend emits exactly the carried elf64-<m>.c for bwm and twm.
    Command: python3 -m pytest tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    for name, machine in _machines():
        assert gen_dynlink.backend_c(machine, name.upper()) == gen_dynlink._backend_c_0_3_3(machine, name.upper())


def test_elf_class_from_address_bits():
    """Verifies: gen_binutils.elf_class | Design: DES-WM-BINUTILS-104 | MRD ISB-03

    Behaviour checked: ELF32 through 32 address bits, ELF64 above 32 through 64, and refusal above 64.
    Command: python3 -m pytest tests/isb/test_gen_binutils.py::test_elf_class_from_address_bits
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    assert gen_binutils.elf_class({"name": "below", "address_bits": 32}) == 32
    assert gen_binutils.elf_class({"name": "above", "address_bits": 33}) == 64
    assert gen_binutils.elf_class({"name": "upper", "address_bits": 64}) == 64
    for name, machine in _machines():
        assert gen_binutils.elf_class(machine) == (64 if int(machine["address_bits"]) > 32 else 32)
    try:
        gen_binutils.elf_class({"name": "too_wide", "address_bits": 65})
    except ValueError as exc:
        assert "too_wide" in str(exc)
    else:
        raise AssertionError("ELF class selection accepted an address width above 64")


def test_config_sub_accepts_cpu():
    """Verifies: gen_binutils.config_sub_entry | Design: DES-WM-BINUTILS-105 | MRD ISB-03, SELF-01

    Behaviour checked: the shared generated CPU entries make config.sub from pinned binutils 2.47 accept both Linux triples.
    Command: python3 -m pytest tests/isb/test_gen_binutils.py::test_config_sub_accepts_cpu
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    from repsynth.lanes import isb

    pinned, pin = isb._binutils_upstream_tree()
    assert pin["version"] == "2.47"
    original = pinned / "config.sub"
    assert original.is_file(), f"pinned binutils config.sub is absent: {original}"

    lines = original.read_text(encoding="utf-8").splitlines(keepends=True)
    anchor = re.compile(r"^\s*\|\s*moxie\s+\\\s*$")
    matches = [i for i, line in enumerate(lines) if anchor.search(line.rstrip("\r\n"))]
    assert len(matches) == 1, f"expected one moxie CPU anchor in config.sub, found {len(matches)}"
    insert_at = matches[0] + 1
    for name, machine in _machines():
        lines.insert(insert_at, gen_binutils.config_sub_entry(machine))
        insert_at += 1

    with tempfile.TemporaryDirectory(prefix="repsynth-config-sub-") as tmp:
        script = Path(tmp) / "config.sub"
        script.write_text("".join(lines), encoding="utf-8")
        for name, _ in _machines():
            result = subprocess.run(["sh", str(script), f"{name}-linux-gnu"],
                                    capture_output=True, text=True, check=False)
            assert result.returncode == 0, (
                f"config.sub rejected {name}-linux-gnu: {result.stdout}{result.stderr}"
            )
            assert name in result.stdout and "linux-gnu" in result.stdout
