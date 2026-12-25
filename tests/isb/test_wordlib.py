# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The host carriage of a word of any radix and its generated C library (gen/isb/wordlib.py) against the
representation (DES-REPR-105 to 107; MRD REP-02, REP-03): a unit narrower than a limb and a unit wider than one."""
import math
import random
import shutil
import subprocess

import pytest

from gen.isb import representation as R
from gen.isb import wordlib as W

DRIVER = r'''
#include <stdio.h>
#include <inttypes.h>
#include "wm_word.h"
static int rd(wm_word_t *w)
{
    unsigned i;
    for (i = 0; i < WM_LIMBS; i++) {
        unsigned long long x;
        if (scanf("%llx", &x) != 1) { return 0; }
        w->l[i] = x;
    }
    return 1;
}
static void wr(int ok, const wm_word_t *w)
{
    unsigned i;
    printf("%d", ok);
    for (i = 0; i < WM_LIMBS; i++) { printf(" %llx", (unsigned long long)w->l[i]); }
    printf("\n");
}
int main(void) { char op[8]; wm_word_t a, b, r;
  while (scanf("%7s", op) == 1) {
    if (op[0] == 'I') { long long v; if (scanf("%lld", &v) != 1) return 1; wm_from_i64(&r, v); wr(wm_valid(&r), &r); continue; }
    if (op[0] == 'U') { unsigned long long v; if (scanf("%llu", &v) != 1) return 1; wm_from_u64(&r, v); wr(wm_valid(&r), &r); continue; }
    if (op[0] == 'P') { unsigned char by[WM_WORD_BYTES]; unsigned i; for (i = 0; i < WM_WORD_BYTES; i++) { unsigned x;
        if (scanf("%x", &x) != 1) return 1; by[i] = (unsigned char)x; }
      { int ok = wm_load_pattern(&r, by); wr(ok, &r); } continue; }
    if (!rd(&a)) return 1;
    if (op[0] == 'V') { printf("%d\n", wm_valid(&a)); continue; }
    if (op[0] == 'T') { int64_t v; int ok = wm_to_i64(&v, &a); printf("%d %lld %llx\n", ok, (long long)v, (unsigned long long)wm_to_u64(&a)); continue; }
    if (op[0] == 'N') { int32_t st = wm_neg(&r, &a); wr(st == 0 && wm_valid(&r), &r); continue; }
    if (op[0] == 'H') { wm_word_t h; int32_t s1 = wm_to_int(&h, &a); int32_t s2 = wm_from_int(&r, &h); wr(s1 == 0 && s2 == 0 && wm_valid(&r), &r); continue; }
    if (op[0] == 'W') { unsigned char by[WM_WORD_BYTES]; unsigned i; wm_store_pattern(by, &a);
      for (i = 0; i < WM_WORD_BYTES; i++) { printf("%02x", by[i]); } printf("\n"); continue; }
    if (op[0] == 'L' || op[0] == 'R') { unsigned k; if (scanf("%u", &k) != 1) return 1;
      { int32_t st = (op[0] == 'L') ? wm_shl(&r, &a, k) : wm_shr(&r, &a, k); wr(st == 0 && wm_valid(&r), &r); } continue; }
    if (!rd(&b)) return 1;
    if (op[0] == 'C') { int32_t c = 0; int32_t st = wm_cmp(&c, &a, &b); printf("%d %d %d\n", (int)st, (int)c, (int)wm_shift_count(&b)); continue; }
    if (op[0] == 'K') { int32_t st = wm_alu_cmp(&r, &a, &b); wr(st == 0 && wm_valid(&r), &r); continue; }
    { int32_t st = (op[0] == 'A') ? wm_add(&r, &a, &b) : (op[0] == 'S') ? wm_sub(&r, &a, &b) : wm_mul(&r, &a, &b);
      wr(st == 0 && wm_valid(&r), &r); }
  }
  return 0; }
'''

# (representation, limb width): radix 7 with a digit narrower than a 64-bit limb, than a 7-bit limb, and WIDER than
# a 2-bit limb; radix 2^70, whose digit is wider than the host word; and the carried radices through the same path
CASES = [(R.Representation(7, 23, -3, "positional"), 64), (R.Representation(7, 23, -3, "positional"), 7),
         (R.Representation(7, 23, -3, "positional"), 2), (R.Representation(10, 20), 64),
         (R.Representation(2 ** 70, 2), 64), (R.Representation(2 ** 70, 2), 16),
         (R.Representation(5, 9, 0, "unsigned"), 8), (R.of_numeric("packed_decimal", 15), 64),
         (R.of_numeric("balanced_ternary", 41), 64), (R.Representation(3, 40, -1, "positional", "packed:5"), 8),
         (R.of_numeric("binary_integer", 64), 64), (R.of_numeric("binary_integer", 32), 7),
         (R.Representation(4, 8, -2, "positional"), 64), (R.Representation(7, 23, -1, "positional"), 64)]

# A wider grid, generated and seeded (26 November 2026): every kind of alphabet of each radix (standard, balanced, the
# offsets either side, and the all-negative [-(r-1), 0], whose largest value is 0), complement, unsigned and packed
# storage, on limb widths from 2 to 64 bits. One case in three is kept, to hold the suite's time.
WIDE_CASES = []
_rw = random.Random(20261126)
for _r in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 16, 27, 31, 64, 100):
    _n = max(2, int(90 / math.log2(_r)))
    for _lo in sorted({0, -1, -(_r - 1) // 2, -(_r // 2), -(_r - 1), -(_r - 2) if _r > 2 else 0}):
        if -(_r - 1) <= _lo <= 0:
            WIDE_CASES.append((R.Representation(_r, _rw.randint(1, _n), _lo, "positional"), _rw.choice((2, 3, 5, 7, 8, 13, 16, 32, 64))))
    WIDE_CASES.append((R.Representation(_r, _rw.randint(1, _n), 0, "complement"), _rw.choice((3, 8, 16, 64))))
    WIDE_CASES.append((R.Representation(_r, _rw.randint(1, _n), 0, "unsigned"), _rw.choice((5, 8, 32, 64))))
    if _r <= 10:
        _k = _rw.choice((2, 3))
        WIDE_CASES.append((R.Representation(_r, _k * _rw.randint(1, max(1, _n // _k)), -(_r - 1) // 2, "positional", "packed:%d" % _k), _rw.choice((8, 16, 64))))
WIDE_CASES = WIDE_CASES[::3]


def test_placement_cases():
    """Verifies: placement, to_limbs, from_limbs | Design: DES-REPR-105 | MRD REP-02, REP-03

    Behaviour checked: radix 7 (3-bit digits) puts 21 digits in a 64-bit limb and 2 in a 7-bit limb, and spreads
    each digit over 2 limbs of 2 bits; radix 2^70 spreads each 70-bit digit over 2 limbs of 64 and 5 of 16; no unit
    straddles in the narrow case; the pattern survives limbs and back; a padding bit makes the limbs refused.
    """
    r7 = R.Representation(7, 23, -3, "positional")
    assert (W.placement(r7, 64).per_limb, W.placement(r7, 64).limbs) == (21, 2)
    assert (W.placement(r7, 7).per_limb, W.placement(r7, 7).limbs) == (2, 12)
    assert (W.placement(r7, 2).limbs_per_unit, W.placement(r7, 2).limbs) == (2, 46)
    big = R.Representation(2 ** 70, 2)
    assert (W.placement(big, 64).limbs_per_unit, W.placement(big, 64).limbs) == (2, 4)
    assert (W.placement(big, 16).limbs_per_unit, W.placement(big, 16).limbs) == (5, 10)
    with pytest.raises(R.ReprError):
        W.placement(r7, 65)
    rnd = random.Random(3)
    for rep, L in CASES:
        pl = W.placement(rep, L)
        for _ in range(200):
            p = rep.encode(rnd.randint(rep.vmin, rep.vmax))
            limbs = W.to_limbs(rep, pl, p)
            assert all(0 <= x < 1 << L for x in limbs) and W.from_limbs(rep, pl, limbs) == p
        pad = [i for i, u in enumerate(pl.used) if u != (1 << L) - 1]
        if pad:
            limbs = [0] * pl.limbs
            limbs[pad[0]] = ((1 << L) - 1) & ~pl.used[pad[0]]
            assert W.from_limbs(rep, pl, limbs) is None


def _limbs(rep, pl, v):
    return " ".join("%x" % x for x in W.to_limbs(rep, pl, rep.encode(v)))


@pytest.mark.parametrize("rep,L", CASES + WIDE_CASES, ids=["r%s-n%d-lo%d-%s-%s-L%d" % (r.radix if r.radix < 1000 else "2^70", r.digits, r.lo,
                                                                         r.interpretation, r.storage, L) for r, L in CASES + WIDE_CASES])
def test_word_library_equals_representation(rep, L, tmp_path):
    """Verifies: emit_word_h, emit_word_c | Design: DES-REPR-106, DES-REPR-107 | MRD REP-02, REP-03, PRC-04

    Behaviour checked: the generated C, compiled with -std=c11 -Wall -Wextra -Werror, gives the representation's
    result, bit for bit on the limbs, for add, sub, mul, cmp, neg, shl and shr at a seeded shift count, to_i64 and
    from_i64 (a full 64-bit integer and a small one), from_u64, alu_cmp, shift_count, to_int then from_int (the host
    bits), store_pattern and load_pattern (memory), on the axis points and 300 seeded operands; wm_valid accepts
    exactly the limbs the Python placement and decode accept, on 200 random limb vectors; an invalid operand gives an
    invalid result and cmp 2.
    """
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("no C compiler")
    pl = W.placement(rep, L)
    (tmp_path / "wm_word.h").write_text(W.emit_word_h(rep, pl))
    (tmp_path / "wm_word.c").write_text(W.emit_word_c(rep, pl))
    (tmp_path / "drv.c").write_text(DRIVER)
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-c", "-o", str(tmp_path / "wm_word.o"),
                    str(tmp_path / "wm_word.c")], check=True)          # the library: every warning an error
    subprocess.run([cc, "-std=c11", "-O1", "-o", str(tmp_path / "drv"), str(tmp_path / "drv.c"),
                    str(tmp_path / "wm_word.o")], check=True)          # the test's own driver
    rnd = random.Random(rep.radix + rep.digits + L)
    one = 1 if rep.vmax >= 1 else -1          # a small nonzero value of the range ([-(r-1), 0] has vmax = 0)
    ax = [rep.vmin, rep.vmax, 0, one, rep.vmin + 1, rep.vmax - 1, -1 if rep.vmin < 0 else 2]
    vals = ax + [rnd.randint(rep.vmin, rep.vmax) for _ in range(300)]
    lines, exp = [], []

    def res(v):
        return "1 " + _limbs(rep, pl, v)
    wb = -(-rep.pattern_bits // 8)

    def sc(b):      # the shift count of word b
        return b if 0 <= b < rep.digits else rep.digits
    for a in vals:
        b = rnd.choice(vals)
        la, lb = _limbs(rep, pl, a), _limbs(rep, pl, b)
        for op, f in (("A", rep.add), ("S", rep.sub), ("M", rep.mul)):
            lines.append("%s %s %s" % (op, la, lb))
            exp.append(res(f(a, b)))
        lines.append("C %s %s" % (la, lb))
        exp.append("0 %d %d" % (rep.cmp(a, b), sc(b)))
        lines.append("K %s %s" % (la, lb))
        exp.append(res(rep.wrap(rep.cmp(a, b))))
        lines.append("N " + la)
        exp.append(res(rep.neg(a)))
        k = rnd.randrange(rep.digits + 2)
        lines += ["L %s %d" % (la, k), "R %s %d" % (la, k), "T " + la, "H " + la, "W " + la]
        exp += [res(rep.shl(a, k)), res(rep.shr(a, k)),
                "1 %d %x" % (rep.to_int(a), a % (1 << 64)),
                res(rep.from_int(a % (1 << 64) if (rep.pattern_bits >= 64 or L * pl.limbs >= 64) else
                                 (a % (1 << 64)) % (1 << (L * pl.limbs)))),
                rep.encode(a).to_bytes(wb, "little").hex()]
        lines.append("P " + " ".join("%x" % x for x in rep.encode(a).to_bytes(wb, "little")))
        exp.append(res(a))
        for h in (rnd.randint(-2 ** 63, 2 ** 63 - 1), rnd.randint(-1000, 1000)):
            lines.append("I %d" % h)
            exp.append(res(rep.from_int(h)))
        u = rnd.getrandbits(64)
        lines.append("U %d" % u)
        exp.append(res(rep.wrap(u)))
    has_invalid = rep.unit_radix != 1 << rep.digit_bits or rep.storage == "sign_trailing"
    for _ in range(200):
        limbs = [rnd.getrandbits(L) & (u if rnd.random() < 0.8 else (1 << L) - 1) for u in pl.used]
        p = W.from_limbs(rep, pl, limbs)
        good = p is not None and rep.decode(p) is not None
        lines.append("V " + " ".join("%x" % x for x in limbs))
        exp.append("1" if good else "0")
        if not good:                       # D-036: every invalid operand (even radix 2^b padding) gives non-zero status
            lv = " ".join("%x" % x for x in limbs)
            lines += ["A %s %s" % (lv, _limbs(rep, pl, one)), "C %s %s" % (_limbs(rep, pl, one), lv)]
            exp += [None, "2 0 %d" % rep.digits]
    for b in (2 ** 32 + 1, 2 ** 64 + 1, 2 ** 96 + 1, 2 ** 128 + 1):    # counts whose low 32 bits are small
        if rep.vmin <= b <= rep.vmax:
            lines.append("C %s %s" % (_limbs(rep, pl, 0), _limbs(rep, pl, b)))
            exp.append("0 %d %d" % (rep.cmp(0, b), sc(b)))
    out = subprocess.run([str(tmp_path / "drv")], input="\n".join(lines) + "\n", capture_output=True, text=True,
                         check=True).stdout.split("\n")
    bad = [(l, e, o) for l, e, o in zip(lines, exp, out) if (o.split()[0] != "0" if e is None else e != o)]
    assert not bad and len(out) >= len(exp), bad[:5]
