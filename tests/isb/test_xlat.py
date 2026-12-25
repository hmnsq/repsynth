# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Executable contract tests for the representation-link translator generator."""

from pathlib import Path

import pytest
import yaml

from gen.isb import xlat


ROOT = Path(__file__).resolve().parents[2]


def _link(policy="wrap", a_encoding="balanced_ternary:pair:41", b_encoding="binary_integer:twos:64",
          a_width=64, b_width=64, a_order="little", b_order="little"):
    a = xlat.PortDecl("core", "mem", a_encoding, "none", "none", a_width, a_order)
    b = xlat.PortDecl("memory", "data", b_encoding, "none", "none", b_width, b_order)
    return xlat.LinkDecl(a, b, policy, "core_mem")


def test_link_needs_policy():
    """Verifies: the contract | Design: DES-REP-XLAT-101 | MRD REP-04"""
    system = {
        "system": "policy-test",
        "components": [
            {"name": "core", "ports": [{"port": "mem", "number_encoding": "balanced_ternary:pair:41", "bus_width": 64}]},
            {"name": "memory", "ports": [{"port": "data", "number_encoding": "binary_integer:twos:64", "bus_width": 64}]},
        ],
        "links": [{"name": "core_mem", "a": "core.mem", "b": "memory.data"}],
    }
    with pytest.raises(ValueError, match="needs a policy"):
        xlat.links(system)


def test_links_of_twm41_system():
    """Verifies: the contract | Design: DES-REP-XLAT-102 | MRD REP-04"""
    with (ROOT / "spec/reps/system/twm41.yaml").open(encoding="utf-8") as stream:
        system = yaml.safe_load(stream)
    result = xlat.links(system)
    assert [link.name for link in result] == ["core_mem", "core_fetch"]
    assert result[0].policy == "wrap"
    assert xlat.needs_translator(result[0])
    assert not xlat.needs_translator(result[1])


def test_equal_ends_need_none():
    """Verifies: the contract | Design: DES-REP-XLAT-103 | MRD REP-05"""
    link = _link(a_encoding="binary_integer:twos:64", b_encoding="binary_integer:twos:64")
    assert not xlat.needs_translator(link)
    assert xlat.needs_translator(_link())


def test_round_trip_bijective():
    """Verifies: the contract | Design: DES-REP-XLAT-104 | MRD REP-05, REP-06"""
    generated = xlat.emit_translator_c(_link())
    assert "xlat_core_mem_in" in generated
    assert "xlat_core_mem_out" in generated
    assert "wm_load_bytes" in generated
    assert "wm_store_bytes" in generated
    assert "the value modulo 2^(8 x size)" in generated


def test_policy_at_bounds():
    """Verifies: the contract | Design: DES-REP-XLAT-104 | MRD REP-05, REP-06"""
    assert "if (!xlat_fits" in xlat.emit_translator_c(_link("reject"))
    flag = xlat.emit_translator_c(_link("flag"))
    assert "bool fits = xlat_fits" in flag and "return fits;" in flag
    assert "xlat_bounds" in xlat.emit_translator_c(_link("saturate"))
    with pytest.raises(ValueError, match="no translator"):
        xlat.emit_translator_c(_link("wider"))


def test_sv_lints():
    """Verifies: the contract | Design: DES-REP-XLAT-105 | MRD REP-05, HDL-09"""
    generated = xlat.emit_translator_sv(_link())
    assert "module xlat_core_mem" in generated
    assert "always_comb" in generated
    assert "bus_out = acc[63:0]" in generated
    with pytest.raises(ValueError, match="policy wrap"):
        xlat.emit_translator_sv(_link("reject"))


def test_cas_through_translator():
    """Verifies: the contract | Design: DES-REP-XLAT-106 | MRD REP-06, WMS-01"""
    generated = xlat.atomic_through(_link())
    assert "xlat_core_mem_in(&seen" in generated
    assert "wm_cmp(&seen, rd)" in generated
    assert "__atomic_compare_exchange_n" in generated
    assert "if (!xlat_core_mem_out(bytes, 8U, rb, true))" in generated
    assert "*rd = seen" in generated
    assert "(void)xlat_core_mem_out" not in generated
    assert "memory_order" not in generated
    assert "bool xlat_core_mem_cas" in generated
    with pytest.raises(ValueError, match="no result channel"):
        xlat.atomic_through(_link("flag"))
