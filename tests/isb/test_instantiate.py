# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Executable derivation tests for word-machine instance specifications."""

import yaml

from gen.isb import instantiate, isa


ROOT = isa.ROOT


def test_existing_instances_unchanged():
    """Verifies: the contract | Design: DES-WM-SPEC-104 | MRD REP-01, REP-02"""
    assert instantiate.check_unchanged(("bwm", "twm")) == []


def test_new_instances_validate():
    """Verifies: the contract | Design: DES-WM-INST-101 | MRD REP-02, ENC-01"""
    for name in ("wm128", "wm32l7", "twm41", "bwmh"):
        derived = isa.derive(name, ROOT)
        assert derived["name"] == name
        assert int(derived["digits"]) > 0
        assert int(derived["radix"]) in (2, 3)
        rendered = yaml.safe_load(instantiate.render(name, ROOT))
        assert rendered["identity"]["id"] == name
        assert rendered["structure"]["host_layout"]["limbs"] >= 1


def test_render_any_width():
    """Verifies: the contract | Design: DES-WM-INST-102 | MRD REP-02"""
    for name in ("wm128", "wm32l7", "twm41"):
        rendered = yaml.safe_load(instantiate.render(name, ROOT))
        params = rendered["structure"]["parameters"]
        assert params["digits"] > 0
        assert rendered["structure"]["host_layout"]["value_bits"] >= params["digits"]
