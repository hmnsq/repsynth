# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the host-container layer (ARC-REP-HOST). From a machine's definition (its radix, its digit count,
its storage encoding) and a host limb width, it computes how a host carries one machine word, and it writes the C of
the word operations on that carriage.

What goes in it: the layout value (C-HOSTLAYOUT), the function that computes it, and the emitters of wm_word.h and
wm_word.c. What must not: anything that changes a definition to fit a host (REP-01), and anything specific to QEMU,
GCC or RTL; those read the layout.

Why one file: one concern, read by the QEMU generator, the GCC port, newlib's machine headers and the accelerator
design alike; held apart, no generator carries a host width of its own (AD-06).
Architecture: ARC-REP-HOST. Design: DES-REP-HOST-101 to DES-REP-HOST-105.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HostLayout:
    """radix, digits, encoding, bits_per_digit, value_bits, limb_bits, limbs, container_bits, fast_path, normalise

    Errors and invariants: limbs × limb_bits ≥ value_bits; fast_path only when value_bits ≤ 64 and limb_bits = 64
    Why a function of its own: C-HOSTLAYOUT as one value
    Traces: MRD REP-01 to REP-03 | Design: DES-REP-HOST-101
    Tested by: tests/isb/test_hostlayout.py::test_layout_invariants
    """
    radix: int
    digits: int
    encoding: str
    bits_per_digit: int
    value_bits: int
    limb_bits: int
    limbs: int
    container_bits: int
    fast_path: bool
    normalise: str


def layout(instance: dict, limb_bits: int = 64) -> HostLayout:
    """an instance → its layout (bwm: 1 limb, fast path; twm: 2 bits per trit, 64 bits, fast path; twm41: 82 bits, 2 limbs; wm128: 2 limbs; wm32l7: 5 limbs of 7 bits)

    Errors and invariants: refuses limb_bits outside 2 to 64
    Why a function of its own: one function, many instances
    Traces: MRD REP-02, REP-03 | Design: DES-REP-HOST-102
    Tested by: tests/isb/test_hostlayout.py::test_layouts_of_each_instance
    """
    # The definition gives radix, digits and storage encoding; the host gives the limb width. An instance may name its own
    # limb width (wm32l7: 7 bits), which wins over the default. Every other field is computed, never declared.
    params = instance.get("params", {})
    lb = int(params.get("limb_bits", limb_bits))
    if not 2 <= lb <= 64:
        raise ValueError(f"{instance.get('name', '?')}: limb_bits {lb} outside 2 to 64")
    radix = int(instance.get("radix", params.get("radix", 2)))
    digits = int(instance.get("digits", params["digits"]))
    encoding = str(instance.get("storage_encoding", params.get("storage_encoding", "twos" if radix == 2 else "pair")))
    if params.get("numeric") == "positional":
        return _positional_layout(instance, params, lb)
    if radix == 2:
        if encoding != "twos":
            raise ValueError(f"{instance.get('name', '?')}: radix 2 is stored as twos, not {encoding}")
        bits_per_digit, normalise = 1, "wrap"
    elif radix == 3:
        if encoding != "pair":
            raise ValueError(f"{instance.get('name', '?')}: only the pair encoding of radix 3 is laid out on limbs, not {encoding}")
        if lb % 2 != 0:
            raise ValueError(f"{instance.get('name', '?')}: a trit of the pair encoding must not straddle limbs; limb_bits {lb} is odd")
        bits_per_digit, normalise = 2, "invalid_word"
    else:
        raise ValueError(f"{instance.get('name', '?')}: radix {radix} has no host layout")
    value_bits = digits * bits_per_digit
    limbs = -(-value_bits // lb)
    container_bits = limbs * (8 if lb <= 8 else 64)
    return HostLayout(radix=radix, digits=digits, encoding=encoding, bits_per_digit=bits_per_digit, value_bits=value_bits,
                      limb_bits=lb, limbs=limbs, container_bits=container_bits,
                      fast_path=(value_bits <= 64 and lb == 64), normalise=normalise)


def _positional_layout(instance: dict, params: dict, lb: int) -> HostLayout:
    """an instance of any radix (`numeric: positional`) -> its layout, from its representation and the placement of
    gen/isb/wordlib.py: units narrower than a limb packed floor(L/b) to a limb, never straddling; units wider than a
    limb spread over ceil(b/L) limbs each. The word library is wordlib.emit_word_h/c; this value is what the rest
    of the spine reads (register_bits = container_bits, as for radix 3)

    Errors and invariants: what representation.from_params and wordlib.placement refuse; fast_path is false (the
    single-word fast path is the carried radices' optimisation); normalise is invalid_word unless every code is valid
    Traces: MRD REP-01, REP-02, REP-03 | Design: DES-REPR-105
    Tested by: tests/isb/test_radix_instances.py::test_radix_instances_derive
    """
    try:
        from . import representation, wordlib
    except ImportError:
        import representation
        import wordlib
    rep = representation.from_params(params, instance.get("name", "?"))
    pl = wordlib.placement(rep, lb)
    every = rep.storage != "sign_trailing" and rep.unit_radix == 1 << rep.digit_bits
    return HostLayout(radix=rep.radix, digits=rep.digits, encoding=rep.storage, bits_per_digit=pl.unit_bits,
                      value_bits=rep.pattern_bits, limb_bits=lb, limbs=pl.limbs,
                      container_bits=pl.limbs * (8 if lb <= 8 else 64), fast_path=False,
                      normalise="none" if every else "invalid_word")


def emit_word_h(lay: HostLayout) -> str:
    """→ wm_word.h: typedef struct { uint64_t l[N]; } wm_word_t; (or uint8_t limbs at 8 bits or fewer) and the prototypes of the word operations

    Errors and invariants: fixed-width types only; no function-like macros (MISRA Dir 4.9)
    Why a function of its own: header separate from body
    Traces: MRD REP-03, PRC-04 | Design: DES-REP-HOST-103
    Tested by: tests/isb/test_hostlayout.py::test_word_h_compiles_alone
    """
    t = _limb_type(lay)
    ops = _PROTOS_COMMON + (_PROTOS_RADIX2 if lay.radix == 2 else _PROTOS_RADIX3)
    return f"""/* {NOTICE}
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * wm_word.h: one machine word of radix {lay.radix}, {lay.digits} digits ({lay.encoding}), carried by the host as {lay.limbs} limb(s)
 * of {lay.limb_bits} bits in {t} (C-HOSTLAYOUT). Generated by gen/isb/hostlayout.py. Do not edit.
 * Fixed-width types only; no function-like macros (MISRA C:2025 Dir 4.9).
 */
#ifndef WM_WORD_H
#define WM_WORD_H

#include <stdbool.h>
#include <stdint.h>

#define WM_RADIX {lay.radix}U
#define WM_DIGITS {lay.digits}U
#define WM_VALUE_BITS {lay.value_bits}U
#define WM_LIMB_BITS {lay.limb_bits}U
#define WM_LIMBS {lay.limbs}U
#define WM_CONTAINER_BITS {lay.container_bits}U

typedef struct {{
    {t} l[WM_LIMBS];
}} wm_word_t;

{chr(10).join(ops)}

#endif
"""


def emit_word_c(lay: HostLayout) -> str:
    """→ wm_word.c: for radix 2, add, subtract, negate, multiply (low half), compare signed and unsigned, shifts, AND, OR, XOR, from and to int64_t, load and store little-endian, all with carries between limbs and wrap at value_bits; for radix 3 (pair encoding), negate (swap the two bits of each trit), add with trit carries, compare by value, shift by trits, from and to integers

    Errors and invariants: every shift count below the limb width; no signed overflow; the invalid code 11 handled by the normalise rule
    Why a function of its own: one emitter per file; the operations are the semantic functions of the specification on limbs
    Traces: MRD REP-02, REP-03, PRC-04 | Design: DES-REP-HOST-104
    Tested by: tests/isb/test_hostlayout.py::test_word_ops_equal_reference
    """
    if lay.limb_bits != 64 and lay.limb_bits > 31:
        raise ValueError(f"limb_bits {lay.limb_bits}: the products of two limbs must fit 64 bits (limbs of 64 or of at most 31 bits)")
    body = _word_c_radix2(lay) if lay.radix == 2 else _word_c_radix3(lay)
    return f"""/* {NOTICE}
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * wm_word.c: the operations of the specification on one machine word of radix {lay.radix}, {lay.digits} digits, carried as
 * {lay.limbs} limb(s) of {lay.limb_bits} bits. Generated by gen/isb/hostlayout.py. Do not edit.
 * Every shift count is below the limb width; no signed overflow; every result is reduced at once
 * ({'wrap at the value bits' if lay.radix == 2 else 'the invalid code 11 gives the invalid word'}).
 */
#include "wm_word.h"

{_word_c_common(lay)}
{body}"""


def fast_path_text(instance: dict) -> bool:
    """→ whether the generators emit the single-word code of today

    Errors and invariants: true for bwm and twm, so their outputs stay byte-identical
    Why a function of its own: the optimisation is chosen by the generator, never assumed (AD-06)
    Traces: MRD REP-02 | Design: DES-REP-HOST-105
    Tested by: tests/isb/test_instantiate.py::test_existing_instances_unchanged
    """
    # The single-word code of today is emitted exactly when the whole word fits one 64-bit host word; that holds for bwm
    # and twm, whose outputs must not change (AD-06), and for bwmh, whose data path is bwm's.
    return layout(instance).fast_path


# ---------------------------------------------------------------- the C text of wm_word.h and wm_word.c (phase 5)
# The parts below are the text of the two emitters, kept apart so that each operation reads as one C function with its
# reason beside it. They belong to DES-REP-HOST-103 and 104 and have no callers outside this file.

NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."

_PROTOS_COMMON = [
    "/* conversions with host integers (the machine functions imm, val, word and ea) */",
    "void wm_from_i64(wm_word_t *r, int64_t v);",
    "void wm_from_u64(wm_word_t *r, uint64_t v);",
    "uint64_t wm_to_u64(const wm_word_t *a);",
    "/* the host bits of two words are identical (beq, bne) */",
    "bool wm_bits_equal(const wm_word_t *a, const wm_word_t *b);",
    "/* the shift count of word b: its low host bits modulo the width the specification names */",
    "uint32_t wm_shift_count(const wm_word_t *b);",
    "/* the ALU operations of the numeric specification; r may be a or b */",
    "void wm_neg(wm_word_t *r, const wm_word_t *a);",
    "void wm_add(wm_word_t *r, const wm_word_t *a, const wm_word_t *b);",
    "void wm_sub(wm_word_t *r, const wm_word_t *a, const wm_word_t *b);",
    "void wm_mul(wm_word_t *r, const wm_word_t *a, const wm_word_t *b);",
    "int32_t wm_cmp(const wm_word_t *a, const wm_word_t *b);",
    "void wm_alu_cmp(wm_word_t *r, const wm_word_t *a, const wm_word_t *b);",
    "void wm_shl(wm_word_t *r, const wm_word_t *a, uint32_t k);",
    "void wm_shr(wm_word_t *r, const wm_word_t *a, uint32_t k);",
]
_PROTOS_RADIX2 = [
    "/* radix 2 only */",
    "int32_t wm_cmp_u(const wm_word_t *a, const wm_word_t *b);",
    "void wm_and(wm_word_t *r, const wm_word_t *a, const wm_word_t *b);",
    "void wm_or(wm_word_t *r, const wm_word_t *a, const wm_word_t *b);",
    "void wm_xor(wm_word_t *r, const wm_word_t *a, const wm_word_t *b);",
]
_PROTOS_RADIX3 = [
    "/* radix 3 only: the conversions of the numeric specification (from_int, to_int) on the register's host bits */",
    "void wm_from_int(wm_word_t *r, const wm_word_t *a);",
    "void wm_to_int(wm_word_t *r, const wm_word_t *a);",
    "bool wm_valid(const wm_word_t *a);",
]


def _limb_type(lay: HostLayout) -> str:
    """the C type of one limb: uint8_t at 8 bits or fewer, uint64_t otherwise (DES-REP-HOST-103)

    Traces: MRD REP-03 | Design: DES-REP-HOST-103
    Tested by: tests/isb/test_hostlayout.py::test_word_h_compiles_alone
    """
    return "uint8_t" if lay.limb_bits <= 8 else "uint64_t"


def _mask(bits: int) -> str:
    """a C constant with the low `bits` bits set (bits from 1 to 64)

    Traces: MRD REP-03 | Design: DES-REP-HOST-104
    Tested by: tests/isb/test_hostlayout.py::test_word_ops_equal_reference
    """
    return "0x%XULL" % ((1 << bits) - 1)


def _word_c_common(lay: HostLayout) -> str:
    """the private helpers both radices use: limb masks, one bit of the container, the raw two's complement of the
    container (used by cmp, to_int and from_int, which work on host bits), and multiplication of limbs

    Traces: MRD REP-02, REP-03 | Design: DES-REP-HOST-104
    Tested by: tests/isb/test_hostlayout.py::test_word_ops_equal_reference
    """
    t, L, N, V = _limb_type(lay), lay.limb_bits, lay.limbs, lay.value_bits
    top = V - (N - 1) * L
    top_mask = f"static const uint64_t wm_top_mask = {_mask(top)};\n" if lay.radix == 2 else ""
    # emitted only where it is called (64-bit limbs), so no unused static function is left (-Wunused-function)
    mul64 = """
/* x * y as a 128-bit product (hi, lo), from 32-bit halves, so no wider type is needed */
static uint64_t wm_mul64(uint64_t x, uint64_t y, uint64_t *hi)
{
    uint64_t xl = x & 0xFFFFFFFFULL, xh = x >> 32, yl = y & 0xFFFFFFFFULL, yh = y >> 32;
    uint64_t ll = xl * yl, lh = xl * yh, hl = xh * yl, hh = xh * yh;
    uint64_t mid = (ll >> 32) + (lh & 0xFFFFFFFFULL) + (hl & 0xFFFFFFFFULL);

    *hi = hh + (lh >> 32) + (hl >> 32) + (mid >> 32);
    return (mid << 32) | (ll & 0xFFFFFFFFULL);
}
""" if L == 64 else ""
    return f"""/* each limb holds WM_LIMB_BITS bits; the top limb holds the rest of the value bits */
static const uint64_t wm_limb_mask = {_mask(L)};
{top_mask}
static uint32_t wm_bit(const wm_word_t *a, uint32_t i)
{{
    return (uint32_t)(((uint64_t)a->l[i / WM_LIMB_BITS] >> (i % WM_LIMB_BITS)) & 1U);
}}

static void wm_set_bit(wm_word_t *r, uint32_t i, uint32_t v)
{{
    uint64_t one = (uint64_t)1U << (i % WM_LIMB_BITS);
    uint64_t x = (uint64_t)r->l[i / WM_LIMB_BITS];

    x = (v != 0U) ? (x | one) : (x & ~one);
    r->l[i / WM_LIMB_BITS] = ({t})(x & wm_limb_mask);
}}

static void wm_zero(wm_word_t *r)
{{
    uint32_t i;

    for (i = 0U; i < WM_LIMBS; i++) {{
        r->l[i] = 0U;
    }}
}}

/* the raw bits of the container as a two's complement integer of WM_CONTAINER_BITS: set from a host integer
 * (sign-extended) and read back modulo 2^64; used where the specification works on host bits, not on the value */
static void wm_raw_from_i64(wm_word_t *r, int64_t v)
{{
    uint64_t u = (uint64_t)v;
    uint32_t s = (v < 0) ? 1U : 0U;
    uint32_t i;

    wm_zero(r);
    for (i = 0U; i < (WM_LIMBS * WM_LIMB_BITS); i++) {{
        wm_set_bit(r, i, (i < 64U) ? (uint32_t)((u >> i) & 1U) : s);
    }}
}}

static uint64_t wm_raw_low_u64(const wm_word_t *a)
{{
    uint64_t u = 0U;
    uint32_t i;

    for (i = 0U; (i < 64U) && (i < (WM_LIMBS * WM_LIMB_BITS)); i++) {{
        u |= (uint64_t)wm_bit(a, i) << i;
    }}
    return u;
}}

{mul64}
bool wm_bits_equal(const wm_word_t *a, const wm_word_t *b)
{{
    bool same = true;
    uint32_t i;

    for (i = 0U; i < WM_LIMBS; i++) {{
        if (a->l[i] != b->l[i]) {{
            same = false;
        }}
    }}
    return same;
}}
"""


def _word_c_radix2(lay: HostLayout) -> str:
    """the operations of binary_integer on limbs: two's complement of WM_VALUE_BITS bits, every result wrapped there

    Traces: MRD REP-02, REP-03 | Design: DES-REP-HOST-104
    Tested by: tests/isb/test_hostlayout.py::test_word_ops_equal_reference
    """
    t, L, V = _limb_type(lay), lay.limb_bits, lay.value_bits
    if V & (V - 1):
        raise ValueError(f"value_bits {V}: the shift count 'b modulo w' is taken from the low bits, so w must be a power of two")
    if L == 64:
        add_step = """        uint64_t s = x + y;
        uint64_t c1 = (s < x) ? 1U : 0U;
        uint64_t s2 = s + carry;
        uint64_t c2 = (s2 < s) ? 1U : 0U;

        r->l[i] = s2;
        carry = c1 | c2;"""
        mul_step = """            uint64_t hi;
            uint64_t lo = wm_mul64((uint64_t)a->l[i], (uint64_t)b->l[j], &hi);
            uint64_t s = lo + (uint64_t)acc.l[i + j];
            uint64_t c1 = (s < lo) ? 1U : 0U;
            uint64_t s2 = s + carry;
            uint64_t c2 = (s2 < s) ? 1U : 0U;

            acc.l[i + j] = s2;
            carry = hi + c1 + c2;   /* t + x*y + c < 2^128: never overflows */"""
    else:
        add_step = f"""        uint64_t s = x + y + carry;

        r->l[i] = ({t})(s & wm_limb_mask);
        carry = s >> WM_LIMB_BITS;"""
        mul_step = f"""            uint64_t s = ((uint64_t)a->l[i] * (uint64_t)b->l[j]) + (uint64_t)acc.l[i + j] + carry;

            acc.l[i + j] = ({t})(s & wm_limb_mask);
            carry = s >> WM_LIMB_BITS;"""
    return f"""/* wrap at the value bits: every limb to its width, the top limb to the rest */
static void wm_norm(wm_word_t *r)
{{
    uint32_t i;

    for (i = 0U; i < (WM_LIMBS - 1U); i++) {{
        r->l[i] = ({t})((uint64_t)r->l[i] & wm_limb_mask);
    }}
    r->l[WM_LIMBS - 1U] = ({t})((uint64_t)r->l[WM_LIMBS - 1U] & wm_top_mask);
}}

void wm_from_i64(wm_word_t *r, int64_t v)
{{
    wm_raw_from_i64(r, v);
    wm_norm(r);
}}

void wm_from_u64(wm_word_t *r, uint64_t v)
{{
    uint32_t i;

    wm_zero(r);
    for (i = 0U; (i < 64U) && (i < WM_VALUE_BITS); i++) {{
        wm_set_bit(r, i, (uint32_t)((v >> i) & 1U));
    }}
    wm_norm(r);
}}

/* the two's complement value modulo 2^64: sign-extended when the word is narrower than 64 bits */
uint64_t wm_to_u64(const wm_word_t *a)
{{
    uint64_t u = 0U;
    uint32_t i;

    for (i = 0U; i < 64U; i++) {{
        uint32_t bit = (i < WM_VALUE_BITS) ? wm_bit(a, i) : wm_bit(a, WM_VALUE_BITS - 1U);

        u |= (uint64_t)bit << i;
    }}
    return u;
}}

uint32_t wm_shift_count(const wm_word_t *b)
{{
    return (uint32_t)(wm_raw_low_u64(b) & (uint64_t)(WM_VALUE_BITS - 1U));
}}

void wm_add(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{{
    uint64_t carry = 0U;
    uint32_t i;

    for (i = 0U; i < WM_LIMBS; i++) {{
        uint64_t x = (uint64_t)a->l[i];
        uint64_t y = (uint64_t)b->l[i];
{add_step}
    }}
    wm_norm(r);
}}

void wm_neg(wm_word_t *r, const wm_word_t *a)
{{
    wm_word_t inv;
    wm_word_t one;
    uint32_t i;

    for (i = 0U; i < WM_LIMBS; i++) {{
        inv.l[i] = ({t})(~(uint64_t)a->l[i] & wm_limb_mask);
    }}
    wm_norm(&inv);
    wm_from_u64(&one, 1U);
    wm_add(r, &inv, &one);
}}

void wm_sub(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{{
    wm_word_t nb;

    wm_neg(&nb, b);
    wm_add(r, a, &nb);
}}

/* the low WM_VALUE_BITS of the product, by limbs; the result is built apart, so r may be a or b */
void wm_mul(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{{
    wm_word_t acc;
    uint32_t i;
    uint32_t j;

    wm_zero(&acc);
    for (i = 0U; i < WM_LIMBS; i++) {{
        uint64_t carry = 0U;

        for (j = 0U; (i + j) < WM_LIMBS; j++) {{
{mul_step}
        }}
    }}
    wm_norm(&acc);
    *r = acc;
}}

int32_t wm_cmp_u(const wm_word_t *a, const wm_word_t *b)
{{
    int32_t c = 0;
    uint32_t i;

    for (i = WM_LIMBS; (i > 0U) && (c == 0); i--) {{
        if (a->l[i - 1U] != b->l[i - 1U]) {{
            c = (a->l[i - 1U] < b->l[i - 1U]) ? -1 : 1;
        }}
    }}
    return c;
}}

/* signed order: by the sign bits first; for equal signs the unsigned order of the bits is the signed order */
int32_t wm_cmp(const wm_word_t *a, const wm_word_t *b)
{{
    uint32_t sa = wm_bit(a, WM_VALUE_BITS - 1U);
    uint32_t sb = wm_bit(b, WM_VALUE_BITS - 1U);
    int32_t c;

    if (sa != sb) {{
        c = (sa != 0U) ? -1 : 1;
    }} else {{
        c = wm_cmp_u(a, b);
    }}
    return c;
}}

/* the cmp operation of binary_integer: -1, 0 or +1 as a word */
void wm_alu_cmp(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{{
    wm_from_i64(r, (int64_t)wm_cmp(a, b));
}}

void wm_shl(wm_word_t *r, const wm_word_t *a, uint32_t k)
{{
    wm_word_t s;
    uint32_t i;

    wm_zero(&s);
    for (i = k; i < WM_VALUE_BITS; i++) {{
        wm_set_bit(&s, i, wm_bit(a, i - k));
    }}
    *r = s;
}}

/* arithmetic: the sign bit fills from the top */
void wm_shr(wm_word_t *r, const wm_word_t *a, uint32_t k)
{{
    wm_word_t s;
    uint32_t sign = wm_bit(a, WM_VALUE_BITS - 1U);
    uint32_t i;

    wm_zero(&s);
    for (i = 0U; i < WM_VALUE_BITS; i++) {{
        wm_set_bit(&s, i, ((i + k) < WM_VALUE_BITS) ? wm_bit(a, i + k) : sign);
    }}
    *r = s;
}}

void wm_and(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{{
    uint32_t i;

    for (i = 0U; i < WM_LIMBS; i++) {{
        r->l[i] = ({t})((uint64_t)a->l[i] & (uint64_t)b->l[i]);
    }}
}}

void wm_or(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{{
    uint32_t i;

    for (i = 0U; i < WM_LIMBS; i++) {{
        r->l[i] = ({t})((uint64_t)a->l[i] | (uint64_t)b->l[i]);
    }}
}}

void wm_xor(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{{
    uint32_t i;

    for (i = 0U; i < WM_LIMBS; i++) {{
        r->l[i] = ({t})((uint64_t)a->l[i] ^ (uint64_t)b->l[i]);
    }}
}}
"""


def _word_c_radix3(lay: HostLayout) -> str:
    """the operations of balanced_ternary on limbs, pair encoding (trit i at bits 2i+1..2i: 00 is 0, 01 is +1, 10 is
    -1, 11 is invalid), each as the reference spec/ref/balanced_ternary/balanced_ternary.c defines it: an operand with
    an invalid code gives the invalid word (all bits set), cmp gives 2, to_int the most negative integer; arithmetic
    wraps modulo 3^n; shift counts and the results of cmp and to_int are host bits of the register width

    Traces: MRD REP-02, REP-03 | Design: DES-REP-HOST-104
    Tested by: tests/isb/test_hostlayout.py::test_word_ops_equal_reference
    """
    C = lay.container_bits
    if lay.limb_bits != 64:
        raise ValueError(f"limb_bits {lay.limb_bits}: the ternary operations are written for 64-bit limbs")
    if C & (C - 1):
        raise ValueError(f"container_bits {C}: the shift count 'b modulo the register width' needs a power of two")
    return """/* the trit at i: -1, 0 or 1, or 2 for the invalid code */
static int32_t wm_trit(const wm_word_t *a, uint32_t i)
{
    uint32_t c = (wm_bit(a, (2U * i) + 1U) << 1) | wm_bit(a, 2U * i);

    return (c == 0U) ? 0 : ((c == 1U) ? 1 : ((c == 2U) ? -1 : 2));
}

static void wm_put_trit(wm_word_t *r, uint32_t i, int32_t v)
{
    wm_set_bit(r, 2U * i, (v == 1) ? 1U : 0U);
    wm_set_bit(r, (2U * i) + 1U, (v == -1) ? 1U : 0U);
}

static void wm_invalid(wm_word_t *r)
{
    uint32_t i;

    wm_zero(r);
    for (i = 0U; i < WM_VALUE_BITS; i++) {
        wm_set_bit(r, i, 1U);
    }
}

bool wm_valid(const wm_word_t *a)
{
    bool ok = true;
    uint32_t i;

    for (i = 0U; i < WM_DIGITS; i++) {
        if (wm_trit(a, i) == 2) {
            ok = false;
        }
    }
    return ok;
}

/* trit-wise addition with carries; the last carry is dropped, which is the wrap modulo 3^n */
static void wm_add_valid(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{
    wm_word_t s;
    int32_t carry = 0;
    uint32_t i;

    wm_zero(&s);
    for (i = 0U; i < WM_DIGITS; i++) {
        int32_t d = wm_trit(a, i) + wm_trit(b, i) + carry;

        if (d > 1) {
            d -= 3;
            carry = 1;
        } else if (d < -1) {
            d += 3;
            carry = -1;
        } else {
            carry = 0;
        }
        wm_put_trit(&s, i, d);
    }
    *r = s;
}

/* negation swaps the two bits of every trit */
static void wm_neg_valid(wm_word_t *r, const wm_word_t *a)
{
    wm_word_t s;
    uint32_t i;

    wm_zero(&s);
    for (i = 0U; i < WM_DIGITS; i++) {
        wm_put_trit(&s, i, -wm_trit(a, i));
    }
    *r = s;
}

/* multiply by 3^k, dropping the trits above n (modulo 3^n) */
static void wm_shl_trits(wm_word_t *r, const wm_word_t *a, uint32_t k)
{
    wm_word_t s;
    uint32_t i;

    wm_zero(&s);
    for (i = k; i < WM_DIGITS; i++) {
        wm_put_trit(&s, i, wm_trit(a, i - k));
    }
    *r = s;
}

/* the value of a host integer, in trits: the magnitude is divided by 3 limb half by limb half (each step fits 64
 * bits); a remainder of 2 is the trit -1 with a carry into the quotient; the sign is applied last */
static void wm_from_magnitude(wm_word_t *r, uint32_t *half, uint32_t halves, bool negative)
{
    wm_word_t s;
    uint32_t i;
    uint32_t j;

    wm_zero(&s);
    for (i = 0U; i < WM_DIGITS; i++) {
        uint64_t rem = 0U;
        int32_t d;

        for (j = halves; j > 0U; j--) {
            uint64_t cur = (rem << 32) | (uint64_t)half[j - 1U];

            half[j - 1U] = (uint32_t)(cur / 3U);
            rem = cur % 3U;
        }
        d = (rem == 2U) ? -1 : (int32_t)rem;
        if (d == -1) {
            for (j = 0U; j < halves; j++) {   /* add the carry of the -1 trit */
                half[j] += 1U;
                if (half[j] != 0U) {
                    break;
                }
            }
        }
        wm_put_trit(&s, i, negative ? -d : d);
    }
    *r = s;
}

void wm_from_u64(wm_word_t *r, uint64_t v)
{
    uint32_t half[2];

    half[0] = (uint32_t)(v & 0xFFFFFFFFULL);
    half[1] = (uint32_t)(v >> 32);
    wm_from_magnitude(r, half, 2U, false);
}

void wm_from_i64(wm_word_t *r, int64_t v)
{
    uint64_t u = (uint64_t)v;
    bool negative = (v < 0);
    uint32_t half[2];

    if (negative) {
        u = (~u) + 1U;   /* the magnitude, as an unsigned integer (INT64_MIN included) */
    }
    half[0] = (uint32_t)(u & 0xFFFFFFFFULL);
    half[1] = (uint32_t)(u >> 32);
    wm_from_magnitude(r, half, 2U, negative);
}

/* the value as a two's complement integer of the container, by Horner's rule from the top trit; |value| < 2^(bits - 1) */
static void wm_value_raw(wm_word_t *raw, const wm_word_t *a)
{
    uint64_t acc[WM_CONTAINER_BITS / 64U];
    uint32_t n = WM_CONTAINER_BITS / 64U;
    uint32_t i;
    uint32_t j;

    for (j = 0U; j < n; j++) {
        acc[j] = 0U;
    }
    for (i = WM_DIGITS; i > 0U; i--) {
        int32_t d = wm_trit(a, i - 1U);
        uint64_t carry = 0U;

        for (j = 0U; j < n; j++) {   /* acc = acc * 3, modulo 2^bits */
            uint64_t hi;
            uint64_t lo = wm_mul64(acc[j], 3U, &hi);
            uint64_t s = lo + carry;

            carry = hi + ((s < lo) ? 1U : 0U);
            acc[j] = s;
        }
        if (d == 1) {                 /* acc = acc + 1 */
            for (j = 0U; j < n; j++) {
                acc[j] += 1U;
                if (acc[j] != 0U) {
                    break;
                }
            }
        } else if (d == -1) {        /* acc = acc - 1 */
            for (j = 0U; j < n; j++) {
                acc[j] -= 1U;
                if (acc[j] != UINT64_MAX) {
                    break;
                }
            }
        } else {
            /* 0: nothing to add */
        }
    }
    wm_zero(raw);
    for (i = 0U; i < (WM_LIMBS * WM_LIMB_BITS); i++) {
        wm_set_bit(raw, i, (uint32_t)((acc[i / 64U] >> (i % 64U)) & 1U));
    }
}

/* val(a): the value modulo 2^64 (the integer is always representable in the container) */
uint64_t wm_to_u64(const wm_word_t *a)
{
    wm_word_t raw;

    wm_value_raw(&raw, a);
    return wm_raw_low_u64(&raw);
}

uint32_t wm_shift_count(const wm_word_t *b)
{
    return (uint32_t)(wm_raw_low_u64(b) & (uint64_t)(WM_CONTAINER_BITS - 1U));
}

void wm_neg(wm_word_t *r, const wm_word_t *a)
{
    if (!wm_valid(a)) {
        wm_invalid(r);
    } else {
        wm_neg_valid(r, a);
    }
}

void wm_add(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{
    if (!wm_valid(a) || !wm_valid(b)) {
        wm_invalid(r);
    } else {
        wm_add_valid(r, a, b);
    }
}

void wm_sub(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{
    wm_word_t nb;

    if (!wm_valid(a) || !wm_valid(b)) {
        wm_invalid(r);
    } else {
        wm_neg_valid(&nb, b);
        wm_add_valid(r, a, &nb);
    }
}

/* the low n trits of the product: for each trit of b, add or subtract a * 3^i */
void wm_mul(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{
    wm_word_t acc;
    wm_word_t p;
    wm_word_t np;
    uint32_t i;

    if (!wm_valid(a) || !wm_valid(b)) {
        wm_invalid(r);
    } else {
        wm_zero(&acc);
        p = *a;
        for (i = 0U; i < WM_DIGITS; i++) {
            int32_t d = wm_trit(b, i);

            if (d == 1) {
                wm_add_valid(&acc, &acc, &p);
            } else if (d == -1) {
                wm_neg_valid(&np, &p);
                wm_add_valid(&acc, &acc, &np);
            } else {
                /* 0: nothing to add */
            }
            wm_shl_trits(&p, &p, 1U);
        }
        *r = acc;
    }
}

/* by value: the first differing trit from the top decides; 2 when either word is invalid */
int32_t wm_cmp(const wm_word_t *a, const wm_word_t *b)
{
    int32_t c = 0;
    uint32_t i;

    if (!wm_valid(a) || !wm_valid(b)) {
        c = 2;
    } else {
        for (i = WM_DIGITS; (i > 0U) && (c == 0); i--) {
            int32_t x = wm_trit(a, i - 1U);
            int32_t y = wm_trit(b, i - 1U);

            if (x != y) {
                c = (x < y) ? -1 : 1;
            }
        }
    }
    return c;
}

/* the cmp operation of balanced_ternary: -1, 0, +1 or 2 as host bits of the register width */
void wm_alu_cmp(wm_word_t *r, const wm_word_t *a, const wm_word_t *b)
{
    wm_raw_from_i64(r, (int64_t)wm_cmp(a, b));
}

void wm_shl(wm_word_t *r, const wm_word_t *a, uint32_t k)
{
    if (!wm_valid(a)) {
        wm_invalid(r);
    } else if (k >= WM_DIGITS) {
        wm_zero(r);
    } else {
        wm_shl_trits(r, a, k);
    }
}

/* drop the low k trits: division by 3^k rounding to nearest */
void wm_shr(wm_word_t *r, const wm_word_t *a, uint32_t k)
{
    wm_word_t s;
    uint32_t i;

    if (!wm_valid(a)) {
        wm_invalid(r);
    } else if (k >= WM_DIGITS) {
        wm_zero(r);
    } else {
        wm_zero(&s);
        for (i = 0U; (i + k) < WM_DIGITS; i++) {
            wm_put_trit(&s, i, wm_trit(a, i + k));
        }
        *r = s;
    }
}

/* from_int: the host bits of a as a two's complement integer of the register width, wrapped modulo 3^n */
void wm_from_int(wm_word_t *r, const wm_word_t *a)
{
    uint32_t half[WM_CONTAINER_BITS / 32U];
    uint32_t halves = WM_CONTAINER_BITS / 32U;
    bool negative = (wm_bit(a, (WM_LIMBS * WM_LIMB_BITS) - 1U) != 0U);
    uint32_t i;

    for (i = 0U; i < halves; i++) {
        half[i] = 0U;
    }
    for (i = 0U; i < (WM_LIMBS * WM_LIMB_BITS); i++) {
        half[i / 32U] |= (uint32_t)wm_bit(a, i) << (i % 32U);
    }
    if (negative) {                     /* the magnitude: invert and add one */
        uint32_t c = 1U;

        for (i = 0U; i < halves; i++) {
            uint64_t s = (uint64_t)(uint32_t)(~half[i]) + c;

            half[i] = (uint32_t)(s & 0xFFFFFFFFULL);
            c = (uint32_t)(s >> 32);
        }
    }
    wm_from_magnitude(r, half, halves, negative);
}

/* to_int: the value as host bits of the register width; the invalid word gives the most negative integer */
void wm_to_int(wm_word_t *r, const wm_word_t *a)
{
    if (!wm_valid(a)) {
        wm_zero(r);
        wm_set_bit(r, (WM_LIMBS * WM_LIMB_BITS) - 1U, 1U);
    } else {
        wm_value_raw(r, a);
    }
}
"""
