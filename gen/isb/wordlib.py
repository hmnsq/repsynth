# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the host carriage of a word of ANY radix (contract C-HOSTLAYOUT, generic part; MRD REP-01 to
REP-03; design DES-REPR-105 to 107): where each stored unit (a digit, or a packed group) of gen/isb/representation.py
sits on the host's limbs, and the generated C word library that computes on it.

The two cases the architecture names (REP-02: "any word width in any radix on any host width"):

  a unit NARROWER than a limb (b <= L)   floor(L / b) units in each limb, none straddling two limbs; the bits left over
                                         in a limb are padding and must be zero (radix 7: b = 3, so 21 digits in a
                                         64-bit limb, 2 in a 7-bit limb)
  a unit WIDER than a limb (b > L)       each unit spans ceil(b / L) whole limbs of its own, low part first (radix 7 on
                                         2-bit limbs: 2 limbs per digit; radix 2^70 on 64-bit limbs: b = 70, 2 limbs)

A limb is held in uint8_t when L <= 8, else in uint64_t (as gen/isb/hostlayout.py does for the carried radices).

The C library does not compute on digits: it decodes the units to the word's VALUE in a fixed-width two's-complement
integer wide enough for any intermediate (the product of two words and the bias), applies the operation and the
representation's overflow policy, and encodes back. Every constant (radix, modulus, range, alphabet, sign codes,
placement) is generated from the representation; no radix is special-cased. Speed is not its purpose: it is the
reference realisation every faster one (the carried radix-2 and radix-3 paths, QEMU's helpers, RTL) is checked
against, and it is how a new radix runs on day one.

What goes in it: the placement, its Python reference (to_limbs, from_limbs), the C emitters. What must not: the
meaning of a word (representation.py), anything of a particular consumer (QEMU, GCC, RTL).
"""
from __future__ import annotations

from dataclasses import dataclass

try:
    from . import representation as R
except ImportError:                     # imported as a sibling module by the generators (sys.path holds gen/isb)
    import representation as R

NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."


@dataclass(frozen=True)
class Placement:
    """how one word's units sit on host limbs

    Errors and invariants: exactly one of per_limb (b <= L) and limbs_per_unit (b > L) is non-zero; limbs * L >= the
    pattern's bits; used[i] has a bit set exactly where some unit lies in limb i
    Traces: MRD REP-02, REP-03 | Design: DES-REPR-105
    Tested by: tests/isb/test_wordlib.py::test_placement_cases
    """
    unit_bits: int
    units: int
    limb_bits: int
    per_limb: int
    limbs_per_unit: int
    limbs: int
    used: tuple

    @property
    def narrower(self) -> bool:
        return self.per_limb > 0

    def where(self, j: int) -> list:
        """unit j -> [(limb, bit offset in the limb, bits, bit offset in the unit)]"""
        b, L = self.unit_bits, self.limb_bits
        if self.narrower:
            return [(j // self.per_limb, (j % self.per_limb) * b, b, 0)]
        S = self.limbs_per_unit
        return [(j * S + p, 0, min(L, b - p * L), p * L) for p in range(S)]


def placement(rep: R.Representation, limb_bits: int) -> Placement:
    """a representation and a host limb width -> its placement

    Errors and invariants: refuses limb_bits outside 2 to 64 (the limb is a host integer)
    Traces: MRD REP-02, REP-03 | Design: DES-REPR-105
    Tested by: tests/isb/test_wordlib.py::test_placement_cases
    """
    L = int(limb_bits)
    if not 2 <= L <= 64:
        raise R.ReprError("limb_bits %d outside 2 to 64" % L)
    b, u = rep.digit_bits, rep.units
    if b <= L:
        per = L // b
        limbs = -(-u // per)
        used = [0] * limbs
        for j in range(u):
            used[j // per] |= ((1 << b) - 1) << ((j % per) * b)
        return Placement(b, u, L, per, 0, limbs, tuple(used))
    S = -(-b // L)
    used = []
    for _ in range(u):
        for p in range(S):
            used.append((1 << min(L, b - p * L)) - 1)
    return Placement(b, u, L, 0, S, u * S, tuple(used))


def to_limbs(rep: R.Representation, pl: Placement, pattern: int) -> list:
    """a stored pattern (unit j at bits [b*j, b*j + b)) -> its limbs (the Python reference of the C placement)

    Tested by: tests/isb/test_wordlib.py::test_placement_cases
    """
    b = pl.unit_bits
    out = [0] * pl.limbs
    for j in range(pl.units):
        c = (pattern >> (b * j)) & ((1 << b) - 1)
        for limb, off, n, uoff in pl.where(j):
            out[limb] |= ((c >> uoff) & ((1 << n) - 1)) << off
    return out


def from_limbs(rep: R.Representation, pl: Placement, limbs: list):
    """limbs -> the stored pattern, or None when a padding bit is set (the C wm_valid refuses the same words)"""
    if len(limbs) != pl.limbs or any(x & ~u for x, u in zip(limbs, pl.used)):
        return None
    b, p = pl.unit_bits, 0
    for j in range(pl.units):
        c = 0
        for limb, off, n, uoff in pl.where(j):
            c |= ((limbs[limb] >> off) & ((1 << n) - 1)) << uoff
        p |= c << (b * j)
    return p


class InvalidOperandError(ValueError):
    """D-036 / D6: Python exception raised when a wordlib ALU operation receives an invalid operand."""


def alu_eval(rep: R.Representation, pl: Placement, op: str, a_limbs: list, b_limbs: list | None = None):
    """Evaluate a wordlib ALU operation on host-limb operands in Python, raising InvalidOperandError on invalid input.

    Traces: MRD REP-02, D6 (D-036) | Design: DES-REPR-106, DES-REPR-107
    """
    pa = from_limbs(rep, pl, a_limbs)
    va = None if pa is None else rep.decode(pa)
    if b_limbs is not None:
        pb = from_limbs(rep, pl, b_limbs)
        vb = None if pb is None else rep.decode(pb)
        if va is None and vb is None:
            raise InvalidOperandError(f"{op}: invalid operands a and b (status=3)")
        if va is None:
            raise InvalidOperandError(f"{op}: invalid operand a (status=1)")
        if vb is None:
            raise InvalidOperandError(f"{op}: invalid operand b (status=2)")
        if op == "add":
            return to_limbs(rep, pl, rep.encode(rep.add(va, vb)))
        if op == "sub":
            return to_limbs(rep, pl, rep.encode(rep.sub(va, vb)))
        if op == "mul":
            return to_limbs(rep, pl, rep.encode(rep.mul(va, vb)))
        if op == "cmp":
            return rep.cmp(va, vb)
        if op == "alu_cmp":
            return to_limbs(rep, pl, rep.encode(rep.wrap(rep.cmp(va, vb))))
        raise ValueError(f"unknown binary op {op!r}")
    if va is None:
        raise InvalidOperandError(f"{op}: invalid operand a (status=1)")
    if op == "neg":
        return to_limbs(rep, pl, rep.encode(rep.neg(va)))
    if op == "normalise":
        return to_limbs(rep, pl, rep.encode(rep.wrap(va)))
    raise ValueError(f"unknown unary op {op!r}")


# ── the C ────────────────────────────────────────────────────────────────────────────────────────────────────────
def work_words(rep: R.Representation) -> int:
    """32-bit words of the working integer: the product of two words, the bias, a sign bit and the radix all fit"""
    val_bits = max(rep.modulus.bit_length(), abs(rep.vmin).bit_length(), abs(rep.vmax).bit_length())
    need = max(2 * val_bits, rep.unit_radix.bit_length(), rep.pattern_bits, 64) + 3
    return -(-need // 32)


def _big(v: int, nw: int) -> str:
    v %= 1 << (32 * nw)
    return "{ { %s } }" % ", ".join("0x%08XU" % ((v >> (32 * i)) & 0xFFFFFFFF) for i in range(nw))


def emit_word_h(rep: R.Representation, pl: Placement, prefix: str = "wm") -> str:
    """-> the header of the generated word library: the word type and the operations, each returning false (and
    the word of 0) when an operand holds an invalid code, so no consumer ever computes on a guessed value

    Traces: MRD REP-02, REP-03, PRC-04 | Design: DES-REPR-106
    Tested by: tests/isb/test_wordlib.py::test_word_library_equals_representation
    """
    t = "uint8_t" if pl.limb_bits <= 8 else "uint64_t"
    P, U = prefix, prefix.upper()
    return f"""/* {NOTICE}
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * {P}_word.h: one machine word of {rep.describe()},
 * carried as {pl.limbs} limb(s) of {pl.limb_bits} bits in {t}; {"%d unit(s) of %d bits in each limb" % (pl.per_limb, pl.unit_bits) if pl.narrower else "each unit of %d bits across %d limbs" % (pl.unit_bits, pl.limbs_per_unit)}.
 * Generated by gen/isb/wordlib.py from gen/isb/representation.py. Do not edit.
 * Fixed-width types only; no function-like macros (MISRA C:2025 Dir 4.9).
 */
#ifndef {U}_WORD_H
#define {U}_WORD_H

#include <stdbool.h>
#include <stdint.h>

#define {U}_RADIX_BITS {rep.radix.bit_length()}U
#define {U}_DIGITS {rep.digits}U
#define {U}_UNIT_BITS {pl.unit_bits}U
#define {U}_UNITS {pl.units}U
#define {U}_LIMB_BITS {pl.limb_bits}U
#define {U}_LIMBS {pl.limbs}U

typedef struct {{
    {t} l[{U}_LIMBS];
}} {P}_word_t;

#define {U}_VALUE_BITS {rep.pattern_bits}U
#define {U}_WORD_BYTES {-(-rep.pattern_bits // 8)}U

/* every unit holds a valid code and every padding bit is zero */
bool {P}_valid(const {P}_word_t *a);
/* conversions with host integers, by the representation's overflow policy ({rep.overflow}); to_u64 gives the value
 * modulo 2^64 (0x8000000000000000 for an invalid word) */
void {P}_from_i64({P}_word_t *r, int64_t v);
void {P}_from_u64({P}_word_t *r, uint64_t v);
uint64_t {P}_to_u64(const {P}_word_t *a);
bool {P}_to_i64(int64_t *v, const {P}_word_t *a);
/* the host bits of two words are identical (beq, bne) */
bool {P}_bits_equal(const {P}_word_t *a, const {P}_word_t *b);
/* the shift count of word b: its value when in [0, digits), else the digit count (which gives 0) */
uint32_t {P}_shift_count(const {P}_word_t *b);
/* D-036 / D6 out-of-band ALU status: 0 valid, non-zero bitmask naming invalid operand(s) */
typedef enum {{
    {U}_OK = 0,
    {U}_ERR_INVALID_A = 1,
    {U}_ERR_INVALID_B = 2,
    {U}_ERR_INVALID_AB = 3
}} {P}_status_t;
/* D-036 / D6 sentinel-free checked conversions (out-of-band {P}_status_t) */
{P}_status_t {P}_to_u64_checked(uint64_t *out, const {P}_word_t *a);
{P}_status_t {P}_shift_count_checked(uint32_t *out, const {P}_word_t *a);

/* the ALU operations; r may be a or b; return 0 on valid operands, non-zero ({U}_ERR_INVALID_*) on invalid operand */
int32_t {P}_normalise({P}_word_t *r, const {P}_word_t *a);
int32_t {P}_neg({P}_word_t *r, const {P}_word_t *a);
int32_t {P}_add({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b);
int32_t {P}_sub({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b);
int32_t {P}_mul({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b);
int32_t {P}_cmp(int32_t *out, const {P}_word_t *a, const {P}_word_t *b);
int32_t {P}_alu_cmp({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b);
int32_t {P}_shl({P}_word_t *r, const {P}_word_t *a, uint32_t k);
int32_t {P}_shr({P}_word_t *r, const {P}_word_t *a, uint32_t k);
/* from_int and to_int: between the register's host bits (a 64-bit two's complement integer) and the word */
int32_t {P}_from_int({P}_word_t *r, const {P}_word_t *a);
int32_t {P}_to_int({P}_word_t *r, const {P}_word_t *a);
/* memory: the stored pattern in {P.upper()}_WORD_BYTES bytes, little-endian; load is false on an invalid pattern */
bool {P}_load_pattern({P}_word_t *r, const uint8_t *bytes);
void {P}_store_pattern(uint8_t *bytes, const {P}_word_t *a);

#endif
"""


def emit_word_c(rep: R.Representation, pl: Placement, prefix: str = "wm") -> str:
    """-> the body of the generated word library (see emit_word_h)

    Errors and invariants: every shift count below the width of its operand; no signed overflow (the working
    integer is unsigned words in two's complement); every result passes through the overflow policy at once
    Traces: MRD REP-01, REP-02, REP-03, PRC-04 | Design: DES-REPR-107
    Tested by: tests/isb/test_wordlib.py::test_word_library_equals_representation
    """
    P, U = prefix, prefix.upper()
    nw = work_words(rep)
    t = "uint8_t" if pl.limb_bits <= 8 else "uint64_t"
    k = rep.group
    st = rep.storage == "sign_trailing"
    first = 1 if st else 0
    lk = 0
    used = ", ".join("0x%XULL" % u for u in pl.used)
    consts = "\n".join([
        f"static const big_t K_R = {_big(rep.radix, nw)};",
        f"static const big_t K_ASIZE = {_big(rep.alphabet_size, nw)};",
        f"static const big_t K_M = {_big(rep.modulus, nw)};",
        f"static const big_t K_UR = {_big(rep.unit_radix, nw)};",
        f"static const big_t K_LO = {_big(rep.lo, nw)};",
        f"static const big_t K_HI = {_big(rep.hi, nw)};",
    ] + ([f"static const big_t K_LO_POS = {_big(-(rep.radix // 2) + 1, nw)};"] if rep.is_n6 else [])
      + ([f"static const big_t K_VMIN = {_big(rep.canonical_vmin, nw)};"] if rep.overflow == "modular" else [])
      + ([f"static const big_t K_VMAX = {_big(rep.vmax, nw)};"] if rep.interpretation == "complement" else []))
    del lk
    put_bits = "" if pl.narrower else """/* set bits [pos, pos + n) of a from the low n bits of v (they were zero), n <= 64 */
static void big_put_bits(big_t *a, uint32_t pos, uint32_t n, uint64_t v)
{
    uint32_t i;

    for (i = 0U; i < n; i++) {
        uint32_t q = pos + i;

        a->w[q / 32U] |= (uint32_t)((v >> i) & 1U) << (q % 32U);
    }
}
"""
    if pl.narrower:
        get_unit = f"""    uint32_t limb = j / {pl.per_limb}U, off = (j % {pl.per_limb}U) * {pl.unit_bits}U;
    uint64_t c = ((uint64_t)a->l[limb] >> off) & 0x{(1 << pl.unit_bits) - 1:X}ULL;

    big_from_u64(u, c);"""
        set_unit = f"""    uint32_t limb = j / {pl.per_limb}U, off = (j % {pl.per_limb}U) * {pl.unit_bits}U;
    uint64_t m = 0x{(1 << pl.unit_bits) - 1:X}ULL << off;
    uint64_t c = big_bits(u, 0U, {pl.unit_bits}U) << off;

    r->l[limb] = ({t})(((uint64_t)r->l[limb] & ~m) | c);"""
    else:
        S, L, b = pl.limbs_per_unit, pl.limb_bits, pl.unit_bits
        get_unit = f"""    uint32_t p;

    big_zero(u);
    for (p = 0U; p < {S}U; p++) {{
        uint32_t n = ({b}U - p * {L}U < {L}U) ? ({b}U - p * {L}U) : {L}U;
        big_put_bits(u, p * {L}U, n, (uint64_t)a->l[j * {S}U + p]);
    }}"""
        set_unit = f"""    uint32_t p;

    for (p = 0U; p < {S}U; p++) {{
        uint32_t n = ({b}U - p * {L}U < {L}U) ? ({b}U - p * {L}U) : {L}U;
        r->l[j * {S}U + p] = ({t})big_bits(u, p * {L}U, n);
    }}"""
    sign = ""
    if st:
        sign = f"""
static const uint64_t K_SPOS = {rep.sign_codes[0]}U, K_SNEG = {rep.sign_codes[1]}U;"""
    decode_sign = f"""    get_unit(a, 0U, &c);
    if (big_bits(&c, 0U, 64U) == K_SNEG) {{
        neg = true;
    }} else if (big_bits(&c, 0U, 64U) != K_SPOS) {{
        return false;
    }}
""" if st else ""
    decode_tail = {
        "complement": "    if (big_cmp(v, &K_VMAX) > 0) {\n        big_sub(v, v, &K_M);\n    }\n",
        "sign_magnitude": "    if (neg) {\n        big_neg(v, v);   /* minus zero is 0: valid, not canonical */\n    }\n",
    }.get(rep.interpretation, "")
    encode_head = {
        "complement": "    if (big_neg_p(&x)) {\n        big_add(&x, &x, &K_M);\n    }\n",
        "sign_magnitude": f"    {{\n        big_t s;\n\n        big_from_u64(&s, big_neg_p(&x) ? K_SNEG : K_SPOS);\n        set_unit(r, 0U, &s);\n        if (big_neg_p(&x)) {{\n            big_neg(&x, &x);\n        }}\n    }}\n",
    }.get(rep.interpretation, "")
    wrap = ("""    big_t t, q;

    big_sub(&t, v, &K_VMIN);
    big_fdivmod(&q, v, &t, &K_M);
    big_add(v, v, &K_VMIN);""" if rep.overflow == "modular" else """    big_t q;
    bool neg = big_neg_p(v);

    if (neg) {
        big_neg(v, v);
    }
    big_fdivmod(&q, v, v, &K_M);
    if (neg) {
        big_neg(v, v);
    }""")
    shr_lo_decl = "    big_t lo_eff = big_neg_p(&x) ? K_LO : K_LO_POS;\n" if rep.is_n6 else ""
    shr_lo_ref = "&lo_eff" if rep.is_n6 else "&K_LO"
    shr = (f"""    big_t p, lk, q;
{shr_lo_decl}    uint32_t i;

    big_from_u64(&p, 1U);
    big_zero(&lk);
    for (i = 0U; i < k; i++) {{
        big_t t;

        big_mul(&t, {shr_lo_ref}, &p);
        big_add(&lk, &lk, &t);
        big_mul(&p, &p, &K_R);
    }}
    big_sub(&x, &x, &lk);
    big_fdivmod(&q, &x, &x, &p);
    x = q;""" if rep.interpretation != "sign_magnitude" else """    big_t p, q;
    bool neg = big_neg_p(&x);
    uint32_t i;

    big_from_u64(&p, 1U);
    for (i = 0U; i < k; i++) {
        big_mul(&p, &p, &K_R);
    }
    if (neg) {
        big_neg(&x, &x);
    }
    big_fdivmod(&q, &x, &x, &p);
    x = q;
    if (neg) {
        big_neg(&x, &x);
    }""")
    L, b, pbits = pl.limb_bits, pl.unit_bits, rep.pattern_bits
    lmask = (1 << L) - 1
    has_invalid = "true" if (rep.unit_radix != 1 << b or rep.storage == "sign_trailing") else "false"
    inv = (1 << b) - 1 if b <= 64 else 0          # a unit wider than 64 bits has every code valid (r^k = 2^b there)
    if b > 64 and rep.unit_radix != 1 << b:
        raise R.ReprError("units wider than 64 bits whose codes are not all valid: the invalid word is not written "
                          "for them (WI-REPR-WIDE-INVALID)")
    wb = -(-pbits // 8)
    topbad = (0xFF << (pbits - 8 * (wb - 1))) & 0xFF
    if rep.is_n6:
        enc_digit_step = """            big_t lo_eff = big_neg_p(&x) ? K_LO : K_LO_POS;
            big_t t, q, m, res;

            big_sub(&t, &x, &lo_eff);
            big_fdivmod(&q, &m, &t, &K_R);
            x = q;
            res = m;
            big_add(&res, &res, &lo_eff);
            if (big_neg_p(&res)) {
                big_add(&res, &res, &K_ASIZE);
            }
            big_mul(&t, &res, &p);
            big_add(&c, &c, &t);
            big_mul(&p, &p, &K_ASIZE);"""
        wrap_red_x = "    wrap(&x);\n"
        wrap_red_xy = "    wrap(&x);\n    wrap(&y);\n"
    else:
        enc_digit_step = """            big_t t, q, m, res;

            big_sub(&t, &x, &K_LO);
            big_fdivmod(&q, &m, &t, &K_R);
            x = q;
            res = m;                                  /* the residue of the digit m + lo is (m + lo) mod r */
            big_add(&res, &res, &K_LO);
            if (big_neg_p(&res)) {
                big_add(&res, &res, &K_ASIZE);
            }
            big_mul(&t, &res, &p);
            big_add(&c, &c, &t);
            big_mul(&p, &p, &K_ASIZE);"""
        wrap_red_x = ""
        wrap_red_xy = ""
    return f"""/* {NOTICE}
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * {P}_word.c: the operations on one machine word of {rep.describe()}.
 * Generated by gen/isb/wordlib.py from gen/isb/representation.py. Do not edit.
 * The value is computed in a working integer of {nw} 32-bit words, two's complement, wide enough for any product.
 */
#include "{P}_word.h"

#define NW {nw}U

typedef struct {{
    uint32_t w[NW];
}} big_t;

{consts}{sign}
static const uint64_t K_USED[{U}_LIMBS] = {{ {used} }};

/* ── the working integer ───────────────────────────────────────────────────────────────────────────────── */
static void big_zero(big_t *a)
{{
    uint32_t i;

    for (i = 0U; i < NW; i++) {{
        a->w[i] = 0U;
    }}
}}

static void big_from_u64(big_t *a, uint64_t v)
{{
    big_zero(a);
    a->w[0] = (uint32_t)v;
    a->w[1] = (uint32_t)(v >> 32);
}}

static bool big_neg_p(const big_t *a)
{{
    return (a->w[NW - 1U] >> 31) != 0U;
}}

static bool big_is_zero(const big_t *a)
{{
    uint32_t i;

    for (i = 0U; i < NW; i++) {{
        if (a->w[i] != 0U) {{
            return false;
        }}
    }}
    return true;
}}

static void big_add(big_t *r, const big_t *a, const big_t *b)
{{
    uint64_t c = 0U;
    uint32_t i;

    for (i = 0U; i < NW; i++) {{
        c += (uint64_t)a->w[i] + (uint64_t)b->w[i];
        r->w[i] = (uint32_t)c;
        c >>= 32;
    }}
}}

static void big_neg(big_t *r, const big_t *a)
{{
    uint64_t c = 1U;
    uint32_t i;

    for (i = 0U; i < NW; i++) {{
        c += (uint64_t)(uint32_t)~a->w[i];
        r->w[i] = (uint32_t)c;
        c >>= 32;
    }}
}}

static void big_sub(big_t *r, const big_t *a, const big_t *b)
{{
    big_t n;

    big_neg(&n, b);
    big_add(r, a, &n);
}}

/* the low NW words of a * b: exact for two's complement operands whose product fits */
static void big_mul(big_t *r, const big_t *a, const big_t *b)
{{
    uint32_t t[NW];
    uint32_t i, j;

    for (i = 0U; i < NW; i++) {{
        t[i] = 0U;
    }}
    for (i = 0U; i < NW; i++) {{
        uint64_t c = 0U;

        for (j = 0U; (i + j) < NW; j++) {{
            c += (uint64_t)t[i + j] + (uint64_t)a->w[i] * (uint64_t)b->w[j];
            t[i + j] = (uint32_t)c;
            c >>= 32;
        }}
    }}
    for (i = 0U; i < NW; i++) {{
        r->w[i] = t[i];
    }}
}}

/* signed order */
static int32_t big_cmp(const big_t *a, const big_t *b)
{{
    uint32_t i;
    bool na = big_neg_p(a), nb = big_neg_p(b);

    if (na != nb) {{
        return na ? -1 : 1;
    }}
    for (i = NW; i > 0U; i--) {{
        if (a->w[i - 1U] != b->w[i - 1U]) {{
            return (a->w[i - 1U] < b->w[i - 1U]) ? -1 : 1;
        }}
    }}
    return 0;
}}

/* OR the low n bits of v into bits [pos, pos + n) of a, n <= 64 */
static void big_put_bits_any(big_t *a, uint32_t pos, uint32_t n, uint64_t v)
{{
    uint32_t i;

    for (i = 0U; i < n; i++) {{
        uint32_t q = pos + i;

        a->w[q / 32U] |= (uint32_t)((v >> i) & 1U) << (q % 32U);
    }}
}}

/* bits [pos, pos + n) of a, n <= 64 */
static uint64_t big_bits(const big_t *a, uint32_t pos, uint32_t n)
{{
    uint64_t v = 0U;
    uint32_t i;

    for (i = 0U; i < n; i++) {{
        uint32_t q = pos + i;

        v |= (uint64_t)((a->w[q / 32U] >> (q % 32U)) & 1U) << i;
    }}
    return v;
}}

{put_bits}
/* floor division by d > 0: q = floor(a / d), m = a - q d in [0, d); m may be a */
static void big_fdivmod(big_t *q, big_t *m, const big_t *a, const big_t *d)
{{
    big_t x, r;
    bool neg = big_neg_p(a);
    uint32_t i;

    if (neg) {{
        big_neg(&x, a);
    }} else {{
        x = *a;
    }}
    big_zero(q);
    big_zero(&r);
    for (i = 32U * NW; i > 0U; i--) {{
        uint32_t bit = i - 1U, j;

        for (j = NW - 1U; j > 0U; j--) {{
            r.w[j] = (r.w[j] << 1) | (r.w[j - 1U] >> 31);
        }}
        r.w[0] = (r.w[0] << 1) | ((x.w[bit / 32U] >> (bit % 32U)) & 1U);
        if (big_cmp(&r, d) >= 0) {{
            big_sub(&r, &r, d);
            q->w[bit / 32U] |= 1U << (bit % 32U);
        }}
    }}
    if (neg) {{
        big_neg(q, q);
        if (!big_is_zero(&r)) {{
            big_t one;

            big_from_u64(&one, 1U);
            big_sub(q, q, &one);
            big_sub(&r, d, &r);
        }}
    }}
    *m = r;
}}

/* ── the placement ─────────────────────────────────────────────────────────────────────────────────────── */
static void get_unit(const {P}_word_t *a, uint32_t j, big_t *u)
{{
{get_unit}
}}

static void set_unit({P}_word_t *r, uint32_t j, const big_t *u)
{{
{set_unit}
}}

/* ── the representation ───────────────────────────────────────────────────────────────────────────────── */
/* a digit's residue -> the alphabet's digit congruent to it */
static void digit_of(big_t *d, const big_t *res)
{{
    *d = *res;
    if (big_cmp(d, &K_HI) > 0) {{
        big_sub(d, d, &K_ASIZE);
    }}
}}

static bool decode(big_t *v, const {P}_word_t *a)
{{
    big_t c;
    bool neg = false;
    uint32_t j, i;

    for (j = 0U; j < {U}_LIMBS; j++) {{
        if (((uint64_t)a->l[j] & ~K_USED[j]) != 0U) {{
            return false;
        }}
    }}
{decode_sign}    big_zero(v);
    for (j = {U}_UNITS; j > {first}U; j--) {{
        big_t res[{k}];

        get_unit(a, j - 1U, &c);
        if (big_cmp(&c, &K_UR) >= 0) {{
            return false;
        }}
        for (i = 0U; i < {k}U; i++) {{
            big_t q;

            big_fdivmod(&q, &res[i], &c, &K_ASIZE);
            c = q;
        }}
        for (i = {k}U; i > 0U; i--) {{
            big_t d;

            digit_of(&d, &res[i - 1U]);
            big_mul(v, v, &K_R);
            big_add(v, v, &d);
        }}
    }}
{decode_tail}    (void)neg;
    return true;
}}

/* the representation's overflow policy: any working integer -> a value of the word */
static void wrap(big_t *v)
{{
{wrap}
}}

/* a value of the word -> the word */
static void encode({P}_word_t *r, const big_t *v)
{{
    big_t x = *v;
    uint32_t j, i;

    for (j = 0U; j < {U}_LIMBS; j++) {{
        r->l[j] = 0U;
    }}
{encode_head}    for (j = {first}U; j < {U}_UNITS; j++) {{
        big_t c, p;

        big_zero(&c);
        big_from_u64(&p, 1U);
        for (i = 0U; i < {k}U; i++) {{
{enc_digit_step}
        }}
        set_unit(r, j, &c);
    }}
}}

/* the word of the value 0 (for a stored sign, the sign of plus with zero digits) */
static void zero({P}_word_t *r)
{{
    big_t z;

    big_zero(&z);
    encode(r, &z);
}}

/* ── the interface (the API of gen/isb/hostlayout.py's word library, so every consumer reads one) ─────── */
/* the invalid word: every unit holds its largest code; where every code is valid there is none, and the word of 0
 * stands in (no valid operand can produce it there) */
static void invalid({P}_word_t *r)
{{
    big_t c;
    uint32_t j;

    zero(r);
    big_from_u64(&c, 0x{inv:X}ULL);
    if ({has_invalid}) {{
        for (j = 0U; j < {U}_UNITS; j++) {{
            set_unit(r, j, &c);
        }}
    }}
}}

bool {P}_valid(const {P}_word_t *a)
{{
    big_t v;

    return decode(&v, a);
}}

static void from_big_host(big_t *x, uint64_t u, bool negative)
{{
    uint32_t i;

    big_from_u64(x, u);
    for (i = 2U; i < NW; i++) {{
        x->w[i] = negative ? 0xFFFFFFFFU : 0U;
    }}
}}

void {P}_from_i64({P}_word_t *r, int64_t v)
{{
    big_t x;

    from_big_host(&x, (uint64_t)v, v < 0);
    wrap(&x);
    encode(r, &x);
}}

void {P}_from_u64({P}_word_t *r, uint64_t v)
{{
    big_t x;

    from_big_host(&x, v, false);
    wrap(&x);
    encode(r, &x);
}}

{P}_status_t {P}_to_u64_checked(uint64_t *out, const {P}_word_t *a)
{{
    big_t x;

    if (!decode(&x, a)) {{
        *out = 0ULL;
        return {U}_ERR_INVALID_A;
    }}
{wrap_red_x}    *out = big_bits(&x, 0U, 64U);
    return {U}_OK;
}}

uint64_t {P}_to_u64(const {P}_word_t *a)
{{
    uint64_t v = 0ULL;

    if ({P}_to_u64_checked(&v, a) != {U}_OK) {{
        return 0x8000000000000000ULL;
    }}
    return v;
}}

bool {P}_to_i64(int64_t *v, const {P}_word_t *a)
{{
    big_t x;
    uint64_t u;

    if (!decode(&x, a)) {{
        *v = 0;
        return false;
    }}
{wrap_red_x}    u = big_bits(&x, 0U, 64U);
    *v = (u >> 63) != 0U ? -(int64_t)(~u) - 1 : (int64_t)u;
    return true;
}}

bool {P}_bits_equal(const {P}_word_t *a, const {P}_word_t *b)
{{
    uint32_t j;

    for (j = 0U; j < {U}_LIMBS; j++) {{
        if (a->l[j] != b->l[j]) {{
            return false;
        }}
    }}
    return true;
}}

/* the shift count of word b: its value when in [0, {U}_DIGITS), else {U}_DIGITS (which gives 0). Every working word
 * above the lowest is read: a count of 2^96 + 1 shifts every digit out, it is not a shift by 1 */
{P}_status_t {P}_shift_count_checked(uint32_t *out, const {P}_word_t *a)
{{
    big_t x;
    uint32_t i;

    if (!decode(&x, a)) {{
        *out = 0U;
        return {U}_ERR_INVALID_A;
    }}
{wrap_red_x}    if (big_neg_p(&x)) {{
        *out = {U}_DIGITS;
        return {U}_OK;
    }}
    for (i = 1U; i < NW; i++) {{
        if (x.w[i] != 0U) {{
            *out = {U}_DIGITS;
            return {U}_OK;
        }}
    }}
    *out = (x.w[0] < {U}_DIGITS) ? x.w[0] : {U}_DIGITS;
    return {U}_OK;
}}

uint32_t {P}_shift_count(const {P}_word_t *b)
{{
    uint32_t k = 0U;

    if ({P}_shift_count_checked(&k, b) != {U}_OK) {{
        return {U}_DIGITS;
    }}
    return k;
}}

static int32_t bin({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b, uint32_t op)
{{
    big_t x, y;
    bool ok_a = decode(&x, a);
    bool ok_b = decode(&y, b);

    if (!ok_a || !ok_b) {{
        invalid(r);
        return (!ok_a ? (int32_t){U}_ERR_INVALID_A : 0) | (!ok_b ? (int32_t){U}_ERR_INVALID_B : 0);
    }}
    if (op == 0U) {{
        big_add(&x, &x, &y);
    }} else if (op == 1U) {{
        big_sub(&x, &x, &y);
    }} else {{
        big_mul(&x, &x, &y);
    }}
    wrap(&x);
    encode(r, &x);
    return (int32_t){U}_OK;
}}

int32_t {P}_add({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b)
{{
    return bin(r, a, b, 0U);
}}

int32_t {P}_sub({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b)
{{
    return bin(r, a, b, 1U);
}}

int32_t {P}_mul({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b)
{{
    return bin(r, a, b, 2U);
}}

int32_t {P}_normalise({P}_word_t *r, const {P}_word_t *a)
{{
    big_t x;

    if (!decode(&x, a)) {{
        invalid(r);
        return (int32_t){U}_ERR_INVALID_A;
    }}
    wrap(&x);
    encode(r, &x);
    return (int32_t){U}_OK;
}}

int32_t {P}_neg({P}_word_t *r, const {P}_word_t *a)
{{
    big_t x;

    if (!decode(&x, a)) {{
        invalid(r);
        return (int32_t){U}_ERR_INVALID_A;
    }}
    big_neg(&x, &x);
    wrap(&x);
    encode(r, &x);
    return (int32_t){U}_OK;
}}

/* D-036: -1, 0 or 1 via *out; returns 0 on valid operands, non-zero naming invalid operand(s) */
int32_t {P}_cmp(int32_t *out, const {P}_word_t *a, const {P}_word_t *b)
{{
    big_t x, y;
    bool ok_a = decode(&x, a);
    bool ok_b = decode(&y, b);

    if (!ok_a || !ok_b) {{
        *out = 0;
        return (!ok_a ? (int32_t){U}_ERR_INVALID_A : 0) | (!ok_b ? (int32_t){U}_ERR_INVALID_B : 0);
    }}
{wrap_red_xy}    *out = big_cmp(&x, &y);
    return (int32_t){U}_OK;
}}

/* the ALU's cmp: native word of -1, 0 or 1 via *r; non-zero status on invalid operand (D-036, D-040) */
int32_t {P}_alu_cmp({P}_word_t *r, const {P}_word_t *a, const {P}_word_t *b)
{{
    int32_t c = 0;
    int32_t st = {P}_cmp(&c, a, b);

    if (st != (int32_t){U}_OK) {{
        invalid(r);
        return st;
    }}
    {P}_from_i64(r, (int64_t)c);
    return (int32_t){U}_OK;
}}

int32_t {P}_shl({P}_word_t *r, const {P}_word_t *a, uint32_t k)
{{
    big_t x;
    uint32_t i;

    if (!decode(&x, a)) {{
        invalid(r);
        return (int32_t){U}_ERR_INVALID_A;
    }}
    if (k >= {U}_DIGITS) {{
        zero(r);
        return (int32_t){U}_OK;
    }}
    for (i = 0U; i < k; i++) {{
        big_mul(&x, &x, &K_R);
    }}
    wrap(&x);
    encode(r, &x);
    return (int32_t){U}_OK;
}}

int32_t {P}_shr({P}_word_t *r, const {P}_word_t *a, uint32_t k)
{{
    big_t x;

    if (!decode(&x, a)) {{
        invalid(r);
        return (int32_t){U}_ERR_INVALID_A;
    }}
{wrap_red_x}    if (k >= {U}_DIGITS) {{
        zero(r);
        return (int32_t){U}_OK;
    }}
    {{
{shr}
    }}
    encode(r, &x);
    return (int32_t){U}_OK;
}}

/* the register's host bits: the low 64 bits of the limbs read as one binary number, limb j at bit {L} x j */
static uint64_t host_bits(const {P}_word_t *a)
{{
    uint64_t u = 0U;
    uint32_t j;

    for (j = 0U; (j < {U}_LIMBS) && ((j * {L}U) < 64U); j++) {{
        u |= ((uint64_t)a->l[j] & 0x{lmask:X}ULL) << (j * {L}U);
    }}
    return u;
}}

/* from_int: the register's host bits read as a two's complement 64-bit integer -> the word, by the overflow policy */
int32_t {P}_from_int({P}_word_t *r, const {P}_word_t *a)
{{
    uint64_t u = host_bits(a);

    {P}_from_i64(r, (u >> 63) != 0U ? -(int64_t)(~u) - 1 : (int64_t)u);
    return (int32_t){U}_OK;
}}

/* to_int: the value modulo 2^64 written as the register's host bits (the inverse of from_int for every value in
 * range); the result is a host integer in a register, not a word of the representation */
int32_t {P}_to_int({P}_word_t *r, const {P}_word_t *a)
{{
    big_t x;
    uint64_t u;
    uint32_t j;

    if (!decode(&x, a)) {{
        for (j = 0U; j < {U}_LIMBS; j++) {{
            r->l[j] = 0U;
        }}
        return (int32_t){U}_ERR_INVALID_A;
    }}
{wrap_red_x}    u = big_bits(&x, 0U, 64U);
    for (j = 0U; j < {U}_LIMBS; j++) {{
        r->l[j] = ((j * {L}U) < 64U) ? ({t})((u >> (j * {L}U)) & 0x{lmask:X}ULL) : 0U;
    }}
    return (int32_t){U}_OK;
}}

/* memory: the stored pattern of the word, {U}_WORD_BYTES bytes, little-endian (unit j at bits b j); false and the
 * invalid word when the bytes hold an invalid code or set a bit above the pattern */
bool {P}_load_pattern({P}_word_t *r, const uint8_t *bytes)
{{
    big_t p, c;
    uint32_t i, j;

    big_zero(&p);
    if ((bytes[{U}_WORD_BYTES - 1U] & 0x{topbad:X}U) != 0U) {{   /* a bit above the pattern */
        invalid(r);
        return false;
    }}
    for (i = 0U; i < {U}_WORD_BYTES; i++) {{
        big_put_bits_any(&p, i * 8U, 8U, bytes[i]);
    }}
    zero(r);
    for (j = 0U; j < {U}_UNITS; j++) {{
        big_zero(&c);
        for (i = 0U; i < {b}U; i++) {{
            big_put_bits_any(&c, i, 1U, big_bits(&p, (j * {b}U) + i, 1U));
        }}
        set_unit(r, j, &c);
    }}
    if (!{P}_valid(r)) {{
        invalid(r);
        return false;
    }}
    return true;
}}

void {P}_store_pattern(uint8_t *bytes, const {P}_word_t *a)
{{
    big_t p, c;
    uint32_t i, j;

    big_zero(&p);
    for (j = 0U; j < {U}_UNITS; j++) {{
        get_unit(a, j, &c);
        for (i = 0U; i < {b}U; i++) {{
            big_put_bits_any(&p, (j * {b}U) + i, 1U, big_bits(&c, i, 1U));
        }}
    }}
    for (i = 0U; i < {U}_WORD_BYTES; i++) {{
        bytes[i] = (uint8_t)big_bits(&p, i * 8U, 8U);
    }}
}}
"""
