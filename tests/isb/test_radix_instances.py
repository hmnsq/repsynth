# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Instances of any radix through the spine (gen/isb/isa.py, hostlayout.py, instantiate.py, gen_radix.py;
DES-REPR-104, 105, 109; MRD REP-01, REP-02, REP-03, D18)."""
import subprocess
import sys

import pytest

from gen.isb import gen_radix, isa
from gen.isb import representation as R


def test_radix_instances_derive():
    """Verifies: radix_instances, _positional_instance, layout | Design: DES-REPR-104, DES-REPR-105 | MRD REP-02, REP-03

    Behaviour checked: radix 7 balanced of 23 digits (digit narrower than the limb: 21 to a 64-bit limb), the same on
    2-bit limbs (digit wider than the limb: 2 limbs each), ten's complement of 20 digits, and radix 2^70 (digit wider
    than the host word: 2 limbs each) derive to instance models whose layout, register width and data model follow
    from the representation alone; the value bits do not depend on the limb width (REP-01); every 64-bit address is
    addressable on each.
    """
    want = {"wr7b23": (7, 3, 69, 2, 128), "wr7b23l2": (7, 3, 69, 46, 368), "wr10c20": (10, 4, 80, 2, 128),
            "wr2p70x2": (2 ** 70, 70, 140, 4, 256)}
    assert set(isa.radix_instances()) == set(want)
    for name, (r, b, vbits, limbs, regbits) in want.items():
        m = isa.derive(name)
        h = m["host"]
        assert (m["radix"], h["bits_per_digit"], h["value_bits"], h["limbs"], m["register_bits"]) == (r, b, vbits, limbs, regbits)
        assert m["numeric"]["identity"]["id"] == "positional" and not m["fast_path"]
        assert m["data"]["addressable_bits"] == 64
        assert isa.representation_of(m).decode(0) == 0


def test_refusals_name_the_reason():
    """Verifies: _positional_instance, _params_instance | Design: DES-REPR-104 | MRD REP-02

    Behaviour checked: a balanced alphabet of an even radix, a limb wider than the host word, and a representation
    whose all-zero word is not 0 (a stored sign) are refused, each by name.
    """
    with pytest.raises(ValueError, match="even"):
        isa._positional_instance("x", {"numeric": "positional", "radix": 8, "digits": 4, "alphabet": "balanced"}, isa.ROOT)
    with pytest.raises(ValueError, match="outside 2 to 64"):
        isa._positional_instance("x", {"numeric": "positional", "radix": 7, "digits": 4, "limb_bits": 128}, isa.ROOT)
    with pytest.raises(ValueError, match="all-zero word"):
        isa._positional_instance("x", {"numeric": "positional", "radix": 10, "digits": 4, "interpretation": "sign_magnitude",
                                       "storage_encoding": "sign_trailing", "sign_codes": [12, 13]}, isa.ROOT)


def test_carried_instances_are_representations():
    """Verifies: representation_of | Design: DES-REPR-103 | MRD REP-01

    Behaviour checked: bwm is radix 2 complement of 64 digits, twm radix 3 balanced of 32, twm41 radix 3 balanced of
    41, wm32l7 radix 2 of 32: the carried instances are cases of the one representation.
    """
    def key(r):     # isa imports the module as a sibling, so compare the parameters, not the class
        return (r.radix, r.digits, r.lo, r.interpretation, r.storage)
    got = {n: key(isa.representation_of(isa.derive(n))) for n in ("bwm", "twm", "twm41", "wm32l7")}
    assert got["bwm"] == key(R.Representation(2, 64))
    assert got["twm"] == key(R.Representation(3, 32, -1, "positional"))
    assert got["twm41"] == key(R.Representation(3, 41, -1, "positional"))
    assert got["wm32l7"] == key(R.Representation(2, 32))


def test_generated_files_current():
    """Verifies: gen_radix.outputs, main --check | Design: DES-REPR-109 | MRD REP-02, D18

    Behaviour checked: every file generated for the instances of any radix (instance specification, wm_word.h,
    wm_word.c) is equal to its regeneration; the carried instances are refused by this generator.
    """
    assert subprocess.run([sys.executable, str(isa.ROOT / "gen/isb/gen_radix.py"), "--check"], cwd=isa.ROOT).returncode == 0
    with pytest.raises(ValueError, match="not an instance"):
        gen_radix.outputs("twm41")


def test_consumers_not_yet_generic_are_named():
    """Verifies: RADIX_WORK_ITEMS | Design: DES-REPR-110 | MRD REP-02

    Behaviour checked: every generator that does not yet take an instance of any radix is named with its work item,
    and the generators that list instances do not reach the radix folder (so nothing they produce changes).
    """
    assert all(v.startswith("WI-RADIX-") for v in isa.RADIX_WORK_ITEMS.values())
    assert not set(isa.radix_instances()) & set(isa.param_instances())
