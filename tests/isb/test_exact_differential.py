# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the differential test of gen/isb/exact.py over many representations: every reference function,
on every model the Model constructor accepts in a grid of radices, alphabets (balanced, offset both ways, complement)
and memory-word widths, against Python's integers, which are a complete oracle for C semantics on k-bit patterns.

What goes in it: the grid, the oracle and the comparisons. What must not: any fix; a failure here is a defect of the
reference functions (or of the Model's acceptance), never of this test's oracle.
Why this resolution: tests/isb/test_exact.py and test_exact_radix.py check twm41 and chosen radices at their
extrema; this file checks that a function accepted for a model is exact on it, the property the generic model
(DES-REPR-111) promises for any radix. It found three defects (26 November 2026): the carry rule from the signs alone
(wrong for even moduli and offset alphabets), the fixed 16-bit limb (refused 8- and 24-bit words and overflowed
narrow registers), and the byte path on registers that cannot hold a byte.
Architecture and design: DES-TWM41-106 to DES-TWM41-116, DES-REPR-111.
"""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
import exact as E  # noqa: E402
import representation as R  # noqa: E402

RADICES = (2, 3, 4, 5, 6, 7, 10, 16, 27)
WIDTHS = (8, 16, 24, 32, 64)


def _models():
    for r in RADICES:
        los = sorted({-(r - 1), -(r - 1) // 2, -(r // 2), -1}) if r > 2 else []
        reps = [("positional", lo) for lo in los if lo < 0] + ([("complement", 0)] if r % 2 == 0 else [])
        for interp, lo in reps:
            for k in WIDTHS:
                for T in range(1, 4 * k + 8):
                    try:
                        yield E.Model(T, k, R.Representation(r, T, lo, interp))
                        break                       # the narrowest register the Model accepts: the hardest case
                    except E.ExactError:
                        continue


def _s(x, k):
    return ((x + (1 << (k - 1))) % (1 << k)) - (1 << (k - 1))


def test_every_operation_on_every_accepted_model():
    """Verifies: gen/isb/exact.py::carry_from_signs, mul_full, default_limb_bits, _bitwise, _bits | Design:
    DES-TWM41-109 to DES-TWM41-116, DES-REPR-111 | MRD D16, REP-02

    Behaviour checked: on each accepted model, the native carry rule over register values of the whole range, and
    add, sub, add_by_signs, neg, mul, mul_full (signed and unsigned), bit_and, bit_xor, shl, lshr, ashr and the
    divisions over canonical operands at the axis and at seeded random points, each equal to Python's integers
    modulo 2^k, and no NativeOverflow on a model that was accepted.
    """
    rnd = random.Random(20261126)
    bad, models = [], 0
    for md in _models():
        models += 1
        k, h = md.bits, 1 << (md.bits - 1)
        ops = [-h, -h + 1, -1, 0, 1, h - 2, h - 1] + [rnd.randrange(-h, h) for _ in range(10)]
        pairs = [(a, b) for a in ops[:7] for b in ops[:7]] + [(rnd.choice(ops), rnd.choice(ops)) for _ in range(20)]
        regs = [md.vmin, md.vmin + 1, -1, 0, 1, md.vmax - 1, md.vmax] + [rnd.randint(md.vmin, md.vmax) for _ in range(20)]
        try:
            for a in regs:
                for b in regs:
                    rr, c = md.add_wrapped(a, b)
                    if E.carry_from_signs(md, a, b, rr) != c:
                        bad.append(("carry_from_signs", k, md.radix, md.vmin, a, b))
            for a, b in pairs:
                checks = [("add", E.add(md, a, b), _s(a + b, k)), ("sub", E.sub(md, a, b), _s(a - b, k)),
                          ("add_by_signs", E.add_by_signs(md, a, b), _s(a + b, k)),
                          ("mul", E.mul(md, a, b), _s(a * b, k)),
                          ("mul_full", E.mul_full(md, a, b, True), (_s((a * b) >> k, k), _s(a * b, k))),
                          ("mul_full_u", E.mul_full(md, a, b, False),
                           (_s(((a % (1 << k)) * (b % (1 << k))) >> k, k), _s(a * b, k))),
                          ("bit_and", E.bit_and(md, a, b), _s((a & b) % (1 << k), k)),
                          ("bit_xor", E.bit_xor(md, a, b), _s((a ^ b) % (1 << k), k))]
                bad += [(n, k, md.radix, md.vmin, a, b) for n, got, want in checks if got != want]
            for a in ops:
                n = rnd.randrange(k)
                checks = [("neg", E.neg(md, a), _s(-a, k)), ("shl", E.shl(md, a, n), _s(a << n, k)),
                          ("lshr", E.lshr(md, a, n), _s((a % (1 << k)) >> n, k)), ("ashr", E.ashr(md, a, n), _s(a >> n, k))]
                bad += [(x, k, md.radix, md.vmin, a, n) for x, got, want in checks if got != want]
            for a, b in pairs[:6]:
                if b:
                    ua, ub = a % (1 << k), b % (1 << k)
                    if E.udivmod(md, a, b) != (_s(ua // ub, k), _s(ua % ub, k)):
                        bad.append(("udivmod", k, md.radix, md.vmin, a, b))
                    q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
                    if E.sdivmod(md, a, b) != (_s(q, k), _s(a - q * b, k)):
                        bad.append(("sdivmod", k, md.radix, md.vmin, a, b))
        except (E.NativeOverflow, E.ExactError) as e:
            bad.append(("raised", k, md.radix, md.vmin, type(e).__name__, str(e)[:60]))
    assert models >= 100, models
    assert not bad, "%d failures, first: %r" % (len(bad), bad[:3])


def test_twm41_keeps_its_limb_width():
    """Verifies: gen/isb/exact.py::default_limb_bits | Design: DES-TWM41-110 | MRD D16

    Behaviour checked: the carried design's 16-bit limbs are what the default gives twm41 (41 balanced trits, 64-bit
    memory word), so its compiler helpers and their proofs are unchanged; a narrow register gets narrower limbs.
    """
    assert E.default_limb_bits(E.Model(41, 64)) == 16
    assert E.default_limb_bits(E.Model(9, 8, R.Representation(2, 9, 0, "complement"))) == 2
