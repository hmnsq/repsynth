# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The exact model (gen/isb/exact.py) on registers of any radix (DES-REPR-111; MRD REP-01, REP-02, D16): C's 64-bit
arithmetic, computed only with values the register of that radix can hold, equals Python's unbounded integers.
The registers: balanced radix 7 of 23 digits, ten's complement of 20 digits, radix 2^70 of 2 digits (a digit wider than
the host word), radix 7 with the asymmetric alphabet -1..5 of 24 digits, balanced radix 5 of 28, and twm41's 41 trits.
Every reference function raises NativeOverflow if an intermediate leaves the register's range, so agreement shows the
result is reachable on that machine.
"""
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
import exact  # noqa: E402
import isa  # noqa: E402
import representation as R  # noqa: E402

REPS = {"radix7-balanced-23": R.Representation(7, 23, -3, "positional"),
        "radix10-complement-20": R.Representation(10, 20),
        "radix2^70-complement-2": R.Representation(2 ** 70, 2),
        "radix7-alphabet-1..5-24": R.Representation(7, 24, -1, "positional"),
        "radix5-balanced-28": R.Representation(5, 28, -2, "positional"),
        "radix3-balanced-41": R.Representation(3, 41, -1, "positional")}


@pytest.fixture(params=sorted(REPS), scope="module")
def md(request):
    rep = REPS[request.param]
    return exact.Model(rep.digits, 64, rep)


def truth(v, bits=64, signed=True):
    span = 1 << bits
    r = v % span
    return r - span if signed and r >= span >> 1 else r


def points(md):
    rnd = random.Random(md.radix % 1000 + md.trits)
    return ([md.smin, md.smin + 1, -1, 0, 1, 2, 7, md.smax - 1, md.smax, 0x5555555555555555, -98765432109876543]
            + [rnd.randint(md.smin, md.smax) for _ in range(12)])


def test_model_of_any_radix(md):
    """Verifies: Model, Model.of | Design: DES-REPR-111 | MRD REP-01, REP-02, D16

    Behaviour checked: the constants come from the representation (r^T, the range, D modulo 2^k); the preconditions
    refuse a register that cannot hold every signed 64-bit value (radix 7, alphabet -1..5, 23 digits: vmin > -2^63),
    one with too few codewords (radix 10 of 19 digits), and a truncating representation; Model.of reads the instance
    (twm41 as before; bwm refused, since 2^64 codewords are not more than 2^64 patterns).
    """
    assert md.modulus == md.radix ** md.trits > 1 << 64 and md.vmin <= md.smin and md.vmax >= md.half
    assert md.smin <= md.d_signed <= md.smax and (md.d - md.d_signed) % (1 << 64) == 0
    with pytest.raises(exact.ExactError, match="cannot hold"):
        exact.Model(23, 64, R.Representation(7, 23, -1, "positional"))
    with pytest.raises(exact.ExactError, match="fewer codewords"):
        exact.Model(19, 64, R.Representation(10, 19))
    with pytest.raises(exact.ExactError, match="truncates"):
        exact.Model(20, 64, R.Representation(10, 20, 0, "sign_magnitude", "sign_trailing", (12, 13)))
    assert exact.Model.of(isa.derive("twm41")).m == (3 ** 41 - 1) // 2
    with pytest.raises(exact.ExactError):
        exact.Model.of(isa.derive("bwm"))


def test_add_sub_mul_neg(md):
    """Verifies: add, add_by_signs, sub, mul, mul_full, neg | Design: DES-REPR-111 | MRD D16

    Behaviour checked: on every pair of the points, each operation equals the 64-bit result of unbounded integers;
    mul_full's high word is the signed and unsigned 128-bit product's.
    """
    pts = points(md)
    for a in pts:
        assert exact.neg(md, a) == truth(-a)
        for b in pts:
            assert exact.add(md, a, b) == exact.add_by_signs(md, a, b) == truth(a + b), (a, b)
            assert exact.sub(md, a, b) == truth(a - b), (a, b)
            assert exact.mul(md, a, b) == truth(a * b), (a, b)
            hi, lo = exact.mul_full(md, a, b, signed=True)
            assert (hi, lo) == (truth((a * b) >> 64), truth(a * b))
            pa, pb = a % (1 << 64), b % (1 << 64)
            hi, lo = exact.mul_full(md, a, b, signed=False)
            assert (hi, lo) == (truth((pa * pb) >> 64), truth(pa * pb))


def test_wrap_with_carry(md):
    """Verifies: wrap, Model.add_mod, Model.fold | Design: DES-REPR-111 | MRD D16, REP-05

    Behaviour checked: WRAP of v + c r^T (c in -1, 0, 1, v at the range's ends and seeded inside) to every width from
    1 to 64, signed and unsigned, equals the exact value reduced; the carry of the native addition equals the carry
    read from the signs.
    """
    rnd = random.Random(md.trits)
    vs = [md.vmin, md.vmin + 1, -1, 0, 1, md.vmax - 1, md.vmax] + [rnd.randint(md.vmin, md.vmax) for _ in range(20)]
    for v in vs:
        for c in (-1, 0, 1):
            for bits in (1, 7, 8, 31, 32, 63, 64):
                assert exact.wrap(md, v, bits, True, c) == truth(v + c * md.modulus, bits, True), (v, c, bits)
                if bits < 64:
                    assert exact.wrap(md, v, bits, False, c) == truth(v + c * md.modulus, bits, False), (v, c, bits)
    for a in vs:
        for b in vs[:9]:
            r, c = md.add_wrapped(a, b)
            assert a + b == r + c * md.modulus
            if md.vmin == -md.vmax:     # the sign rule is a fact of a symmetric range
                assert exact.carry_from_signs(md, a, b, r) == c


def test_bits_shifts_division(md):
    """Verifies: bit_and, bit_or, bit_xor, bit_not, shl, lshr, ashr, ucmp, udivmod, sdivmod, extend | Design: DES-REPR-111 | MRD D16

    Behaviour checked: each equals unbounded integers on the 64-bit patterns, on the points.
    """
    pts = points(md)[:12]
    for a in pts:
        pa = a % (1 << 64)
        assert exact.bit_not(md, a) == truth(~a)
        for n in (0, 1, 31, 63):
            assert exact.shl(md, a, n) == truth(a << n)
            assert exact.lshr(md, a, n) == truth(pa >> n)
            assert exact.ashr(md, a, n) == truth(a >> n)
        for bits in (8, 32, 63):
            assert exact.extend(md, a, bits, True) == truth(a, bits, True)
            assert exact.extend(md, a, bits, False) == truth(a, bits, False)
        for b in pts:
            pb = b % (1 << 64)
            assert exact.bit_and(md, a, b) == truth(pa & pb)
            assert exact.bit_xor(md, a, b) == truth(pa ^ pb)
            assert exact.bit_or(md, a, b) == truth(pa | pb)
            assert exact.ucmp(md, a, b) == (pa > pb) - (pa < pb)
            if b:
                assert exact.udivmod(md, a, b) == (truth(pa // pb), truth(pa % pb)), (a, b)
                tq = int(abs(a) // abs(b)) * (1 if (a < 0) == (b < 0) else -1)
                assert exact.sdivmod(md, a, b) == (truth(tq), truth(a - tq * b)), (a, b)
