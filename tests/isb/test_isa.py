# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of DES-WM-SPEC, written in phase 4 as skeletons that refuse, filled in phase 5, and run by the testers, never by the implementer (BUILD_PROTOCOL.md section 5).

Why this resolution: one test file per component module, as the design names it.
"""
import dataclasses
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
import hostlayout  # noqa: E402
import isa  # noqa: E402


def test_derive_has_width_keys():
    """Verifies: derive, _params_instance | Design: DES-WM-SPEC-105 | MRD REP-02

    Behaviour checked: derive returns C-INSTANCE with radix, digits, storage_encoding, address_bits,
    and the host layout of ARC-REP-HOST across carried, parameter-file, and positional-radix instances.
    Command: python3 -m pytest tests/isb/test_isa.py::test_derive_has_width_keys
    """
    required_host_keys = {
        "radix",
        "digits",
        "encoding",
        "bits_per_digit",
        "value_bits",
        "container_bits",
        "limbs",
        "limb_bits",
        "fast_path",
        "normalise",
    }
    all_names = sorted(isa.instances()) + sorted(isa.param_instances()) + sorted(isa.radix_instances())
    assert {"bwm", "twm", "twm41", "wm32l7", "wm128", "wm64e40"}.issubset(all_names)

    for name in all_names:
        d = isa.derive(name)
        assert isinstance(d["radix"], int) and d["radix"] >= 2
        assert isinstance(d["digits"], int) and d["digits"] >= 2
        assert isinstance(d["storage_encoding"], str) and d["storage_encoding"]
        assert isinstance(d["address_bits"], int) and d["address_bits"] > 0
        assert isinstance(d["register_bits"], int) and d["register_bits"] > 0
        assert isinstance(d["host"], dict)
        assert required_host_keys.issubset(d["host"].keys())
        assert d["host"] == dataclasses.asdict(hostlayout.layout(d))
        assert d["fast_path"] is d["host"]["fast_path"]
        assert d["host"]["radix"] == d["radix"]
        assert d["host"]["digits"] == d["digits"]

    # Spot-check concrete C-INSTANCE width contracts for carried and parameter-file instances.
    expected = {
        "bwm": (2, 64, "twos", 64, 64, True),
        "twm": (3, 32, "pair", 64, 64, True),
        "twm41": (3, 41, "pair", 64, 128, False),
        "wm32l7": (2, 32, "twos", 64, 32, False),
        "wm128": (2, 128, "twos", 64, 128, False),
    }
    for name, (radix, digits, enc, addr_bits, reg_bits, fast) in expected.items():
        d = isa.derive(name)
        assert (d["radix"], d["digits"], d["storage_encoding"], d["address_bits"], d["register_bits"], d["fast_path"]) == (
            radix, digits, enc, addr_bits, reg_bits, fast
        )

    # Unknown instance name must be refused by _params_instance / derive.
    with pytest.raises(ValueError, match="no_such_instance"):
        isa.derive("no_such_instance")
