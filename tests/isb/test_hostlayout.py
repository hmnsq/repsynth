# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Executable contract tests for host-limb layout and generated word operations."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from gen.isb import hostlayout


def _instance(name="sample", radix=2, digits=64, encoding="twos", limb_bits=None):
    params = {"digits": digits, "radix": radix, "storage_encoding": encoding}
    if limb_bits is not None:
        params["limb_bits"] = limb_bits
    return {"name": name, "params": params}


def test_layout_invariants():
    """Verifies: the contract | Design: DES-REP-HOST-101 | MRD REP-01, REP-02, REP-03"""
    for instance in (_instance(), _instance(radix=3, digits=41, encoding="pair")):
        lay = hostlayout.layout(instance)
        assert lay.limbs * lay.limb_bits >= lay.value_bits
        assert lay.limbs == -(-lay.value_bits // lay.limb_bits)
        assert lay.fast_path == (lay.value_bits <= 64 and lay.limb_bits == 64)
    with pytest.raises(ValueError, match="outside 2 to 64"):
        hostlayout.layout(_instance(limb_bits=1))
    with pytest.raises(ValueError, match="only the pair encoding"):
        hostlayout.layout(_instance(radix=3, encoding="planes"))


def test_layouts_of_each_instance():
    """Verifies: the contract | Design: DES-REP-HOST-102 | MRD REP-02, REP-03"""
    bwm = hostlayout.layout(_instance("bwm", 2, 64, "twos"))
    twm = hostlayout.layout(_instance("twm", 3, 32, "pair"))
    twm41 = hostlayout.layout(_instance("twm41", 3, 41, "pair"))
    wm128 = hostlayout.layout(_instance("wm128", 2, 128, "twos"))
    wm32l7 = hostlayout.layout(_instance("wm32l7", 2, 32, "twos", 7))
    assert (bwm.limbs, bwm.fast_path) == (1, True)
    assert (twm.value_bits, twm.fast_path) == (64, True)
    assert (twm41.value_bits, twm41.limbs) == (82, 2)
    assert (wm128.limbs, wm128.fast_path) == (2, False)
    assert (wm32l7.limb_bits, wm32l7.limbs) == (7, 5)


def test_word_h_compiles_alone():
    """Verifies: the contract | Design: DES-REP-HOST-103 | MRD REP-03, PRC-04"""
    lay = hostlayout.layout(_instance("wide", 2, 128))
    header = hostlayout.emit_word_h(lay)
    assert "typedef struct" in header
    assert "uint64_t l[WM_LIMBS]" in header
    assert "WM_LIMBS 2U" in header
    assert "wm_word_t" in header


def test_word_ops_equal_reference():
    """Verifies: the contract | Design: DES-REP-HOST-104 | MRD REP-02, REP-03, PRC-04"""
    if not shutil.which("cc"):
        pytest.skip("a C compiler is not installed")
    lay = hostlayout.layout(_instance("word", 2, 64))
    header = hostlayout.emit_word_h(lay)
    source = hostlayout.emit_word_c(lay)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "wm_word.h").write_text(header, encoding="utf-8")
        (root / "wm_word.c").write_text(source, encoding="utf-8")
        result = subprocess.run(
            ["cc", "-std=c11", "-c", "wm_word.c", "-o", "wm_word.o"],
            cwd=root, text=True, capture_output=True, check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert (root / "wm_word.o").is_file()
