# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of gen/isb/exact.py (design Part G.3a; DES-TWM41-106 to DES-TWM41-110; from_ac/Q-016): the pattern
encoding, exact addition, subtraction and multiplication, and WRAP, for twm41 (41 trits, a 64-bit memory word).

Every expected value is computed with Python's unbounded integers; every reference function computes only with
register-range values and raises NativeOverflow otherwise, so agreement shows the result is reachable on the machine.
Points: the ends of the signed 64-bit range and one inside each; the register's bound M with one below and one above
(as exact sums); WRAP's width at 0, 1, a point within, 63, 64 and 65.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
import exact  # noqa: E402
import isa  # noqa: E402


@pytest.fixture(scope="module")
def md():
    return exact.Model.of(isa.derive("twm41"))


def truth(md, v, bits=None, signed=True):
    span = 1 << (bits or md.bits)
    r = v % span
    return r - span if signed and r >= span >> 1 else r


def extrema(md):
    return [md.smin, md.smin + 1, -1, 0, 1, md.smax - 1, md.smax, 12345678901234567, -98765432109876543]


def test_model_of_twm41(md):
    """Verifies: Model | Design: DES-TWM41-106 | MRD REP-01, REP-02, D16

    Behaviour checked: the widths come from the instance (41 trits, a 64-bit memory word from C-DATA); M = (3^41 - 1) / 2 holds every signed 64-bit value but not 2^64 - 1; D = 3^41 - 2^64 is a register value
    """
    assert (md.trits, md.bits, md.m) == (41, 64, (3 ** 41 - 1) // 2)
    assert md.smax <= md.m < 2 ** 64 - 1 and 0 < md.d <= md.m
    with pytest.raises(exact.ExactError):
        exact.Model.of(isa.derive("bwm"))


def test_model_preconditions():
    """Verifies: Model | Design: DES-TWM41-106 | MRD REP-01

    Behaviour checked: the trit count at its bound for 64 bits: 40 trits are refused (3^40 < 2^64), 41 accepted, 42 accepted
    """
    with pytest.raises(exact.ExactError):
        exact.Model(40, 64)
    assert exact.Model(41, 64).trits == 41 and exact.Model(42, 64).trits == 42


def test_pattern_encoding_is_a_bijection(md):
    """Verifies: to_pattern, from_pattern | Design: DES-TWM41-107 | MRD REP-01, D16

    Behaviour checked: pattern and canonical value are inverse at the ends and middle of both domains; one outside each end is refused; the all-ones pattern is the canonical value -1, not the magnitude 2^64 - 1
    """
    for p in (0, 1, 2 ** 63 - 1, 2 ** 63, 2 ** 64 - 2, 2 ** 64 - 1):
        assert exact.to_pattern(md, exact.from_pattern(md, p)) == p
    for s in extrema(md):
        assert exact.from_pattern(md, exact.to_pattern(md, s)) == s
    assert exact.from_pattern(md, 2 ** 64 - 1) == -1 and exact.from_pattern(md, 2 ** 63) == md.smin
    for bad in (-1, 2 ** 64):
        with pytest.raises(exact.ExactError):
            exact.from_pattern(md, bad)
    for bad in (md.smin - 1, md.smax + 1):
        with pytest.raises(exact.ExactError):
            exact.to_pattern(md, bad)


def test_add_sub_extrema(md):
    """Verifies: add, sub | Design: DES-TWM41-109 | MRD D16

    Behaviour checked: every pair of extrema gives the 64-bit result of unbounded arithmetic; exact sums of M - 1, M and M + 1 (the register's bound and its neighbours), positive and negative, are right although M + 1 cannot be held
    """
    for a in extrema(md):
        for b in extrema(md):
            assert exact.add(md, a, b) == truth(md, a + b), (a, b)
            assert exact.sub(md, a, b) == truth(md, a - b), (a, b)
    for target in (md.m - 1, md.m, md.m + 1):
        a, b = md.smax, target - md.smax
        assert exact.add(md, a, b) == truth(md, target) and exact.add(md, -a, -b) == truth(md, -target)
    with pytest.raises(exact.ExactError):
        exact.add(md, md.smax + 1, 0)


def test_premature_reduction_is_wrong(md):
    """Verifies: add | Design: DES-TWM41-109 | MRD D16

    Behaviour checked: the author's point 5. Reducing the exact sum modulo 3^41 and then modulo 2^64 gives another number than reducing the exact sum modulo 2^64; the reference function gives the latter
    """
    a = b = md.smax
    naive = truth(md, ((a + b + md.m) % md.modulus3) - md.m)
    assert naive != truth(md, a + b) and exact.add(md, a, b) == truth(md, a + b) == -2


def test_wrap_width_axis(md):
    """Verifies: wrap | Design: DES-TWM41-108 | MRD D16, REP-05

    Behaviour checked: signed widths 1, 32, 63 and 64 are defined, 0 and 65 refused; unsigned widths 1, 32 and 63 are defined, 0 and 64 refused (2^64 - 1 is not a register value)
    """
    for bits in (1, 32, 63, 64):
        assert exact.wrap(md, -1, bits, True) == -1
    for bits in (1, 32, 63):
        assert exact.wrap(md, -1, bits, False) == 2 ** bits - 1
    for bits, signed in ((0, True), (65, True), (0, False), (64, False), (True, True)):
        with pytest.raises(exact.ExactError):
            exact.wrap(md, 0, bits, signed)


@pytest.mark.parametrize("bits,signed", [(1, True), (1, False), (8, True), (8, False), (32, True), (32, False),
                                         (63, True), (63, False), (64, True)])
def test_wrap_value_points(md, bits, signed):
    """Verifies: wrap | Design: DES-TWM41-108 | MRD D16

    Behaviour checked: for each destination type, the value one below its lower bound, on it, within, on its upper bound and one above; and the register's own extrema -M and M
    """
    lo = -(1 << (bits - 1)) if signed else 0
    hi = (1 << (bits - 1)) - 1 if signed else (1 << bits) - 1
    for v in (lo - 1, lo, (lo + hi) // 2, hi, hi + 1, -md.m, md.m):
        assert exact.wrap(md, v, bits, signed) == truth(md, v, bits, signed), v
    with pytest.raises(exact.NativeOverflow):
        exact.wrap(md, md.m + 1, bits, signed)


def test_wrap_needs_the_carry(md):
    """Verifies: wrap, Model.add_wrapped | Design: DES-TWM41-108 | MRD D16

    Behaviour checked: when the native addition wraps (carry +1 or -1), WRAP with the carry gives the result of the exact sum and WRAP without it does not; a carry outside {-1, 0, 1} is refused
    """
    for a, b in ((md.smax, md.smax), (md.smin, md.smin)):
        r, c = md.add_wrapped(a, b)
        assert c != 0 and a + b == r + c * md.modulus3
        assert exact.wrap(md, r, 64, True, c) == truth(md, a + b)
        assert exact.wrap(md, r, 64, True) != truth(md, a + b)
        assert exact.wrap(md, r, 32, True, c) == truth(md, a + b, 32)
    with pytest.raises(exact.ExactError):
        exact.wrap(md, 0, 64, True, 2)


def test_mul_extrema(md):
    """Verifies: mul_full, mul | Design: DES-TWM41-110 | MRD D16

    Behaviour checked: for every pair of extrema the low word equals the product modulo 2^64 and the high word the upper 64 bits, for the signed and for the unsigned reading; no intermediate left the register's range (NativeOverflow would have been raised); a limb width that does not divide the word is refused
    """
    for a in extrema(md):
        for b in extrema(md):
            high, low = exact.mul_full(md, a, b)
            assert (low, high) == (truth(md, a * b), truth(md, (a * b) >> 64)), (a, b)
            ua, ub = a % 2 ** 64, b % 2 ** 64
            high, low = exact.mul_full(md, a, b, signed=False)
            assert (low, high) == (truth(md, ua * ub), truth(md, (ua * ub) >> 64)), (a, b)
            assert exact.mul(md, a, b) == truth(md, a * b)
    with pytest.raises(exact.ExactError):
        exact.mul_full(md, 1, 1, limb_bits=24)
    with pytest.raises(exact.NativeOverflow):
        exact.mul_full(md, md.smax, md.smax, limb_bits=32)      # 32-bit limbs: a limb product exceeds M


# ---------------------------------------------------------------- Part G.3b (DES-TWM41-111 to 118)
def test_carry_from_signs_equals_native_carry(md):
    """DES-TWM41-111: the carry recovered from the signs equals the native addition's carry at every extremum pair."""
    pts = extrema(md) + [md.m, -md.m, md.m - 1]
    for a in pts:
        for b in pts:
            r, c = md.add_wrapped(a, b)
            assert exact.carry_from_signs(md, a, b, r) == c, (a, b, r, c)


def test_add_by_signs_equals_add(md):
    """DES-TWM41-111: the compiler's shape of addition gives add's result, including the sums that cross 3^T."""
    for a in extrema(md):
        for b in extrema(md):
            assert exact.add_by_signs(md, a, b) == exact.add(md, a, b) == truth(md, a + b)
    assert exact.add_by_signs(md, md.smax, md.smax) == -2          # the Q-016 case: without the carry 420491770248316827


def test_wrap_without_carry_is_the_defect(md):
    """F-28 / D-029: __twm_wrap_s64 took no carry; on the Q-016 case it gives the wrong number G.3a names."""
    r, c = md.add_wrapped(md.smax, md.smax)
    assert c == 1
    assert exact.wrap(md, r, md.bits, True, 0) == 420491770248316827
    assert exact.wrap(md, r, md.bits, True, c) == -2


def test_neg_extrema(md):
    for a in extrema(md):
        assert exact.neg(md, a) == truth(md, -a)


def test_store_load_limbs_equals_pattern(md):
    for a in extrema(md):
        for w in (8, 16, 32):
            limbs = exact.store_load_limbs(md, a, w)
            assert all(0 <= x < 1 << w for x in limbs)
            assert sum(x << (i * w) for i, x in enumerate(limbs)) == exact.to_pattern(md, a)
            assert exact.compose(md, limbs, w) == a
    with pytest.raises(exact.ExactError):
        exact.store_load_limbs(md, 1, 24)


def test_bitwise_extrema(md):
    pts = extrema(md) + [0x5555555555555555, -0x5555555555555556, 0x00FF00FF00FF00FF]
    for a in pts:
        for b in pts:
            pa, pb = exact.to_pattern(md, a), exact.to_pattern(md, b)
            assert exact.bit_and(md, a, b) == truth(md, pa & pb)
            assert exact.bit_or(md, a, b) == truth(md, pa | pb)
            assert exact.bit_xor(md, a, b) == truth(md, pa ^ pb)
        assert exact.bit_not(md, a) == truth(md, ~a)


def test_shift_extrema(md):
    pts = extrema(md) + [0x5555555555555555, 3]
    for a in pts:
        pa = exact.to_pattern(md, a)
        for n in (0, 1, 7, 31, 32, 62, 63):
            assert exact.shl(md, a, n) == truth(md, a << n)
            assert exact.lshr(md, a, n) == truth(md, pa >> n)
            assert exact.ashr(md, a, n) == truth(md, a >> n)
        for n in (-1, 64):
            with pytest.raises(exact.ExactError):
                exact.shl(md, a, n)


def test_ucmp_points(md):
    pts = [0, 1, md.smax, md.smin, -1, md.smin + 1]
    for a in pts:
        for b in pts:
            pa, pb = exact.to_pattern(md, a), exact.to_pattern(md, b)
            assert exact.ucmp(md, a, b) == (pa > pb) - (pa < pb)


def test_udiv_points(md):
    pts = [0, 1, 2, 3, md.smax, md.smin, -1, md.smin + 1, 0x5555555555555555, -98765432109876543]
    for a in pts:
        for b in pts:
            pa, pb = exact.to_pattern(md, a), exact.to_pattern(md, b)
            if b == 0:
                with pytest.raises(exact.ExactError):
                    exact.udivmod(md, a, b)
                continue
            q, r = exact.udivmod(md, a, b)
            assert (q, r) == (truth(md, pa // pb), truth(md, pa % pb)), (a, b)


def test_sdiv_points(md):
    pts = [0, 1, 2, -2, 7, -7, md.smax, md.smin, -1, md.smin + 1, 12345678901234567]
    for a in pts:
        for b in pts:
            if b == 0:
                with pytest.raises(exact.ExactError):
                    exact.sdivmod(md, a, b)
                continue
            q, r = exact.sdivmod(md, a, b)
            tq = int(abs(a) // abs(b)) * (1 if (a < 0) == (b < 0) else -1)   # truncation toward zero
            assert (q, r) == (truth(md, tq), truth(md, a - tq * b)), (a, b)
    assert exact.sdivmod(md, md.smin, -1) == (md.smin, 0)


def test_extend_points(md):
    for a in extrema(md):
        for bits in (1, 8, 16, 32, 63):
            assert exact.extend(md, a, bits, True) == truth(md, a, bits, True)
            assert exact.extend(md, a, bits, False) == truth(md, a, bits, False)
        assert exact.extend(md, a, 64, True) == a == exact.extend(md, a, 64, False)
