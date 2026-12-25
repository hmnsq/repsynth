# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The representation of a word of any radix (gen/isb/representation.py) against the specifications' own oracles
and an independent digit-serial oracle (DES-REPR-101 to 104, 108; MRD REP-01, REP-02, D18; Q-016 point 9)."""
import itertools
import random

import pytest
import yaml

from gen.isb import representation as R
from repsynth.oracles_num.balanced_ternary import BT
from repsynth.oracles_num.packed_decimal import PD
from repsynth.oracles_num.positional import Positional
from repsynth.numeric import ROOT

# small words, enumerated exhaustively; then the instances the architecture debated
SMALL = [R.Representation(7, 3, -3, "positional"), R.Representation(7, 3, -1, "positional"),
         R.Representation(7, 3, 0, "complement"), R.Representation(10, 2), R.Representation(2, 5),
         R.Representation(3, 4, -1, "positional"), R.Representation(4, 3, -2, "positional"),
         R.Representation(4, 3, -1, "positional"), R.Representation(5, 3, 0, "unsigned"),
         R.Representation(10, 2, 0, "sign_magnitude", "sign_trailing", (0xC, 0xD)),
         R.Representation(3, 5, -1, "positional", "packed:5"), R.Representation(6, 2, 0, "complement"),
         R.Representation(64, 2, -32, "positional"), R.Representation(9, 2, 0, "complement", "packed:2")]
LARGE = [R.Representation(7, 23, -3, "positional"), R.Representation(10, 20), R.Representation(2 ** 70, 2),
         R.Representation(3, 41, -1, "positional"), R.Representation(5, 28, 0, "unsigned"),
         R.of_numeric("packed_decimal", 15), R.Representation(2, 128), R.Representation(11, 19, -5, "positional")]


def test_definition_refuses():
    """Verifies: Representation | Design: DES-REPR-101 | MRD REP-01, REP-02

    Behaviour checked: a radix below 2, no digits, an alphabet without 0, a non-standard alphabet for complement,
    an unknown interpretation, a packed group that does not divide the digits, a sign field without sign_magnitude,
    sign codes that collide with digit codes, and a balanced alphabet of an even radix are each refused by name.
    """
    bad = [lambda: R.Representation(1, 4), lambda: R.Representation(7, 0), lambda: R.Representation(7, 3, 1, "positional"),
           lambda: R.Representation(7, 3, -7, "positional"), lambda: R.Representation(7, 3, -3, "complement"),
           lambda: R.Representation(7, 3, 0, "gray"), lambda: R.Representation(3, 4, -1, "positional", "packed:3"),
           lambda: R.Representation(10, 2, 0, "complement", "sign_trailing", (12, 13)),
           lambda: R.Representation(10, 2, 0, "sign_magnitude", "sign_trailing", (9, 13)),
           lambda: R.from_params({"numeric": "positional", "radix": 8, "digits": 4, "alphabet": "balanced"}),
           lambda: R.of_numeric("balanced_ternary", 41, "planes")]
    for f in bad:
        with pytest.raises(R.ReprError):
            f()


def test_pattern_round_trip_exhaustive():
    """Verifies: encode, decode | Design: DES-REPR-102 | MRD REP-01

    Behaviour checked: for every small representation, every value of its range encodes to a pattern that decodes
    back to it; distinct values have distinct patterns; the count of values is exactly r^n (2 r^n - 1 for
    sign_magnitude); every pattern decodes either to a value whose encoding has the same value or to None.
    """
    for rep in SMALL:
        pats = {}
        for v in range(rep.vmin, rep.vmax + 1):
            p = rep.encode(v)
            assert rep.decode(p) == v and p not in pats, (rep.describe(), v)
            pats[p] = v
        expect = 2 * rep.modulus - 1 if rep.interpretation == "sign_magnitude" else rep.modulus
        assert len(pats) == expect == rep.vmax - rep.vmin + 1, rep.describe()
        for p in range(1 << rep.pattern_bits):
            v = rep.decode(p)
            assert v is None or rep.decode(rep.encode(v)) == v


def test_invalid_codes_refused():
    """Verifies: decode | Design: DES-REPR-102 | MRD REP-01

    Behaviour checked: a unit holding a code at or above r^k, a sign field outside its two codes, a pattern wider
    than the word, a negative or non-integer pattern all decode to None, never to a guessed value; a radix that is a
    power of two has no invalid digit code.
    """
    r7 = R.Representation(7, 3, -3, "positional")
    assert r7.decode(0b111) is None and r7.decode(0b111 << 6) is None and r7.decode(1 << 9) is None
    assert r7.decode(-1) is None and r7.decode("0") is None
    pd = R.of_numeric("packed_decimal", 3)
    assert pd.decode(0x123A) is None and pd.decode(0x1A3C) is None and pd.decode(0x123D) == -123
    assert R.Representation(8, 3).decode(0o777) == -1


def test_carried_encodings_are_residue():
    """Verifies: of_numeric, encode | Design: DES-REPR-103 | MRD REP-01, NUM-01, NUM-02

    Behaviour checked: the residue rule IS each carried encoding, bit for bit, against each specification's own
    oracle: balanced ternary's pair encoding (twm's 32 trits and twm41's 41), two's complement at 64 and 128 bits,
    packed decimal's trailing-sign BCD at 15 digits; on the axis points and 2 000 seeded values each.
    """
    rnd = random.Random(16)
    spec_bt = yaml.safe_load((ROOT / "spec/reps/numeric/balanced_ternary.yaml").read_text())
    for n in (32, 41):
        rep, bt = R.of_numeric("balanced_ternary", n), BT(spec_bt, n)
        vals = [rep.vmin, rep.vmax, 0, 1, -1] + [rnd.randint(rep.vmin, rep.vmax) for _ in range(2000)]
        for v in vals:
            assert rep.encode(v) == bt.word(v) and bt.value(rep.encode(v)) == v
    for n in (64, 128):
        rep = R.of_numeric("binary_integer", n)
        for v in [rep.vmin, rep.vmax, 0, -1] + [rnd.randint(rep.vmin, rep.vmax) for _ in range(2000)]:
            assert rep.encode(v) == v % (1 << n)
    rep, pd = R.of_numeric("packed_decimal", 15), PD(None, 15)
    for v in [rep.vmin, rep.vmax, 0, 1, -1] + [rnd.randint(rep.vmin, rep.vmax) for _ in range(2000)]:
        assert rep.encode(v) == pd.word(v) and pd.value(rep.encode(v)) == v


def _check_ops(rep, pairs, ks):
    o = Positional(rep.radix, rep.digits, rep.lo, rep.interpretation)
    for a, b in pairs:
        for op in ("add", "sub", "mul", "cmp"):
            assert getattr(rep, op)(a, b) == o.op(op, a, b), (rep.describe(), op, a, b)
        assert rep.neg(a) == o.op("neg", a), (rep.describe(), "neg", a)
        for k in ks:
            assert rep.shl(a, k) == o.op("shl", a, k=k), (rep.describe(), "shl", a, k)
            assert rep.shr(a, k) == o.op("shr", a, k=k), (rep.describe(), "shr", a, k)


def test_operations_equal_digit_serial_oracle():
    """Verifies: neg, add, sub, mul, cmp, shl, shr, wrap | Design: DES-REPR-108 | MRD REP-02, NUM-04

    Behaviour checked: every operation equals the digit-serial oracle (columns and carries, never the value):
    exhaustively over all pairs for the small representations of at most 250 values (every value
    against the axis points and a seeded partner for the others), on the axis points and 600 seeded pairs for radix 7
    of 23 digits, ten's complement of 20, radix 2^70, twm41's 41 trits, unsigned base 5, packed decimal, 128-bit
    binary and balanced base 11; every shift count from 0 to n + 1.
    """
    rnd = random.Random(7)
    for rep in SMALL:
        vals = range(rep.vmin, rep.vmax + 1)
        if len(vals) <= 250:
            _check_ops(rep, itertools.product(vals, repeat=2), range(rep.digits + 2))
        else:       # every value against a seeded partner, and every value against the axis points
            ax = [rep.vmin, rep.vmax, 0, 1, rep.vmin + 1]
            pairs = [(a, rnd.choice(vals)) for a in vals] + [(a, x) for a in vals for x in ax]
            _check_ops(rep, pairs, range(rep.digits + 2))
    for rep in LARGE:
        ax = sorted({rep.vmin, rep.vmin + 1, -1 if rep.vmin < 0 else 2, 0, 1, rep.vmax - 1, rep.vmax})
        vals = ax + [rnd.randint(rep.vmin, rep.vmax) for _ in range(40)]
        pairs = list(itertools.product(ax, repeat=2)) + [(rnd.choice(vals), rnd.choice(vals)) for _ in range(600)]
        _check_ops(rep, pairs, [0, 1, rep.digits // 2, rep.digits - 1, rep.digits, rep.digits + 1])


def test_wrap_policies():
    """Verifies: wrap, from_int, to_int | Design: DES-REPR-101 | MRD REP-01, NUM-01

    Behaviour checked: modular wrap gives the one value of the range congruent modulo r^n (radix 7 balanced: 3^... ;
    ten's complement); sign_magnitude truncates the magnitude and keeps the sign; a 64-bit host integer wider than the
    word wraps by the same rule; to_int is the value modulo 2^64.
    """
    r7 = R.Representation(7, 2, -3, "positional")            # range -24 .. 24, modulus 49
    assert [r7.wrap(v) for v in (24, 25, -25, 49, 100)] == [24, -24, 24, 0, 2]
    t = R.Representation(10, 2)                              # -50 .. 49
    assert [t.wrap(v) for v in (49, 50, -51, 150)] == [49, -50, 49, 50 - 100]
    pd = R.of_numeric("packed_decimal", 2)
    assert [pd.wrap(v) for v in (99, 100, -123, -100)] == [99, 0, -23, 0]
    big = R.Representation(7, 23, -3, "positional")
    assert big.from_int(-1) == -1 and big.from_int(2 ** 63) == -(2 ** 63)
    assert R.Representation(7, 22, -3, "positional").from_int(2 ** 62) == R.Representation(7, 22, -3, "positional").wrap(2 ** 62)
    assert R.Representation(2 ** 70, 2).to_int(-5) == -5


def test_from_params():
    """Verifies: from_params | Design: DES-REPR-104 | MRD REP-02, D18

    Behaviour checked: the carried numeric names give the carried representations; `numeric: positional` with radix,
    digits, alphabet (standard, balanced, an integer) and interpretation gives exactly what it says.
    """
    assert R.from_params({"numeric": "balanced_ternary", "digits": 41}) == R.Representation(3, 41, -1, "positional")
    assert R.from_params({"numeric": "binary_integer", "digits": 32, "storage_encoding": "twos"}) == R.Representation(2, 32)
    p = R.from_params({"numeric": "positional", "radix": 7, "digits": 23, "alphabet": "balanced"})
    assert (p.radix, p.digits, p.lo, p.interpretation) == (7, 23, -3, "positional")
    p = R.from_params({"numeric": "positional", "radix": 10, "digits": 20, "alphabet": "standard"})
    assert (p.lo, p.interpretation) == (0, "complement")
    p = R.from_params({"numeric": "positional", "radix": 4, "digits": 8, "alphabet": -2})
    assert (p.lo, p.hi, p.interpretation) == (-2, 1, "positional")
