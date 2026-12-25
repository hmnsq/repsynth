# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the generator of translators on links (ARC-REP-XLAT): where two connected components declare
different representations, a translator is generated and placed on the link, and neither end knows it is there (the
author's man in the middle, REP-04 to REP-07).

What goes in it: the declarations of ports and links (C-LINK), the reader of a system declaration, the rule that says
when a translator is needed, and the emitters of translators in C (for QEMU) and SystemVerilog (for RTL), with the
atomic compare-and-swap through a translator. What must not: anything about one particular machine; a system
declaration in spec/reps/system/ names the machines.

Why one file: one rule (REP-05) applied to every link; the emitters differ only in target language.
Architecture: ARC-REP-XLAT. Design: DES-REP-XLAT-101 to DES-REP-XLAT-106.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PortDecl:
    """C-LINK: per port number encoding, character encoding, instruction encoding, bus width, digit or byte order; per link the policy for a value with no image (reject, saturate, flag, wrap, wider)

    Errors and invariants: a link with no policy is refused when its ends are not in bijection
    Why a function of its own: the contract as types
    Traces: MRD REP-04 | Design: DES-REP-XLAT-101
    Tested by: tests/isb/test_xlat.py::test_link_needs_policy
    """
    component: str
    port: str
    number_encoding: str
    character_encoding: str
    instruction_encoding: str
    bus_width: int
    order: str


@dataclass(frozen=True)
class LinkDecl:
    """C-LINK: per port number encoding, character encoding, instruction encoding, bus width, digit or byte order; per link the policy for a value with no image (reject, saturate, flag, wrap, wider)

    Errors and invariants: a link with no policy is refused when its ends are not in bijection
    Why a function of its own: the contract as types
    Traces: MRD REP-04 | Design: DES-REP-XLAT-101
    Tested by: tests/isb/test_xlat.py::test_link_needs_policy
    """
    a: PortDecl
    b: PortDecl
    policy: str
    name: str = ""     # the link's name in the system declaration; the translators are named after it (phase 5)


def links(system: dict) -> list:
    """a system declaration → its links

    Errors and invariants: every port belongs to one component
    Why a function of its own: reading is separate from emitting
    Traces: MRD REP-04 | Design: DES-REP-XLAT-102
    Tested by: tests/isb/test_xlat.py::test_links_of_twm41_system
    """
    ports = {}
    for comp in system.get("components", []):
        for pd in comp.get("ports", []):
            key = f"{comp['name']}.{pd['port']}"
            if key in ports:
                raise ValueError(f"{system.get('system', '?')}: port {key} declared twice")
            ports[key] = PortDecl(component=comp["name"], port=pd["port"], number_encoding=str(pd["number_encoding"]),
                                  character_encoding=str(pd.get("character_encoding", "none")),
                                  instruction_encoding=str(pd.get("instruction_encoding", "none")),
                                  bus_width=int(pd["bus_width"]), order=str(pd.get("order", "little")))
    out = []
    for ln in system.get("links", []):
        for end in (ln["a"], ln["b"]):
            if end not in ports:
                raise ValueError(f"{ln.get('name', '?')}: {end} is not a port of any component")
        link = LinkDecl(a=ports[ln["a"]], b=ports[ln["b"]], policy=str(ln.get("policy", "")), name=str(ln["name"]))
        if needs_translator(link) and link.policy not in POLICIES:
            raise ValueError(f"{link.name}: its ends differ and are not in bijection, so it needs a policy, one of {POLICIES}")
        out.append(link)
    return out


def needs_translator(link: LinkDecl) -> bool:
    """→ true when the two ends declare different representations

    Errors and invariants: none beyond the types.
    Why a function of its own: the rule of REP-05 as one predicate
    Traces: MRD REP-05 | Design: DES-REP-XLAT-103
    Tested by: tests/isb/test_xlat.py::test_equal_ends_need_none
    """
    def rep(pd: PortDecl) -> tuple:
        return (pd.number_encoding, pd.character_encoding, pd.instruction_encoding, pd.bus_width, pd.order)
    return rep(link.a) != rep(link.b)


def emit_translator_c(link: LinkDecl) -> str:
    """→ C functions xlat_<link>_in and xlat_<link>_out on wm_word_t and bytes, with the link's policy

    Errors and invariants: pure per transaction, so the order of transactions is the bus's (REP-06); bijective links round-trip exactly
    Why a function of its own: one emitter per target language
    Traces: MRD REP-05, REP-06 | Design: DES-REP-XLAT-104
    Tested by: tests/isb/test_xlat.py::test_round_trip_bijective, tests/isb/test_xlat.py::test_policy_at_bounds
    """
    # End a is the core (its words are wm_word_t, ARC-REP-HOST); end b is binary bytes, little-endian. Loads go in, stores
    # go out; the policy decides what a store does with a value the bytes cannot hold.
    _check_byte_end(link)
    x, pol = f"xlat_{link.name}", link.policy
    if pol == "wrap":
        out_body = """    (void)is_signed;
    wm_store_bytes(bytes, size, wm_to_u64(a));   /* the value modulo 2^(8 x size) */
    return true;"""
    elif pol == "reject":
        out_body = """    if (!xlat_fits(a, size, is_signed)) {
        return false;                              /* nothing written */
    }
    wm_store_bytes(bytes, size, wm_to_u64(a));
    return true;"""
    elif pol == "flag":
        out_body = """    bool fits = xlat_fits(a, size, is_signed);

    wm_store_bytes(bytes, size, wm_to_u64(a));   /* written wrapped; the flag tells the caller */
    return fits;"""
    elif pol == "saturate":
        out_body = """    wm_word_t lo;
    wm_word_t hi;

    xlat_bounds(&lo, &hi, size, is_signed);
    if (wm_cmp(a, &lo) == -1) {
        wm_store_bytes(bytes, size, wm_to_u64(&lo));
    } else if ((wm_cmp(a, &hi) == 1) || (wm_cmp(a, &hi) == 2)) {
        wm_store_bytes(bytes, size, wm_to_u64(&hi));
    } else {
        wm_store_bytes(bytes, size, wm_to_u64(a));
    }
    return true;"""
    else:
        raise ValueError(f"{link.name}: policy {pol!r} has no translator on a fixed-width bus")
    return f"""/* {NOTICE}
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * {x}: the translator on the link {link.name} between {link.a.component}.{link.a.port} ({link.a.number_encoding}) and
 * {link.b.component}.{link.b.port} ({link.b.number_encoding}), policy {pol}. Generated by gen/isb/xlat.py. Do not edit.
 * Pure per transaction: the order of transactions is the bus's (REP-06). A load reads 1, 2, 4 or 8 bytes.
 */
#include <stdbool.h>
#include <stdint.h>
#include "wm_word.h"

static uint64_t wm_load_bytes(const uint8_t *bytes, uint32_t size)
{{
    uint64_t v = 0U;
    uint32_t i;

    for (i = 0U; i < size; i++) {{
        v |= (uint64_t)bytes[i] << (8U * i);
    }}
    return v;
}}

static void wm_store_bytes(uint8_t *bytes, uint32_t size, uint64_t v)
{{
    uint32_t i;

    for (i = 0U; i < size; i++) {{
        bytes[i] = (uint8_t)((v >> (8U * i)) & 0xFFU);
    }}
}}

static int64_t xlat_signed64(uint64_t v)
{{
    return (v > (uint64_t)INT64_MAX) ? (-(int64_t)(~v) - 1) : (int64_t)v;
}}

/* the least and the greatest value of size bytes */
static void xlat_bounds(wm_word_t *lo, wm_word_t *hi, uint32_t size, bool is_signed)
{{
    uint32_t bits = 8U * size;

    if (is_signed) {{
        wm_from_i64(lo, (bits >= 64U) ? INT64_MIN : -(int64_t)(1ULL << (bits - 1U)));
        wm_from_i64(hi, (bits >= 64U) ? INT64_MAX : (int64_t)((1ULL << (bits - 1U)) - 1U));
    }} else {{
        wm_from_u64(lo, 0U);
        wm_from_u64(hi, (bits >= 64U) ? UINT64_MAX : ((1ULL << bits) - 1U));
    }}
}}

static G_UNUSED_XLAT bool xlat_fits(const wm_word_t *a, uint32_t size, bool is_signed)
{{
    wm_word_t lo;
    wm_word_t hi;
    int32_t c_lo;
    int32_t c_hi;

    xlat_bounds(&lo, &hi, size, is_signed);
    c_lo = wm_cmp(a, &lo);
    c_hi = wm_cmp(a, &hi);
    return (c_lo != -1) && (c_lo != 2) && (c_hi != 1) && (c_hi != 2);
}}

/* in (a load): size bytes, signed or unsigned, to the core's word; every 64-bit value has an image */
void {x}_in(wm_word_t *r, const uint8_t *bytes, uint32_t size, bool is_signed)
{{
    uint64_t v = wm_load_bytes(bytes, size);

    if (is_signed && (size < 8U) && (((v >> ((8U * size) - 1U)) & 1U) != 0U)) {{
        v |= ~((1ULL << (8U * size)) - 1U);       /* sign-extend */
    }}
    if (is_signed) {{
        wm_from_i64(r, xlat_signed64(v));
    }} else {{
        wm_from_u64(r, v);
    }}
}}

/* out (a store): the core's word to size bytes, by the policy {pol}; false when the value had no image */
bool {x}_out(uint8_t *bytes, uint32_t size, const wm_word_t *a, bool is_signed)
{{
{out_body}
}}
""".replace("G_UNUSED_XLAT ", "" if pol in ("reject", "flag") else "__attribute__((unused)) ")


def emit_translator_sv(link: LinkDecl) -> str:
    """→ the same as a SystemVerilog module at the bus edge

    Errors and invariants: combinational, one transaction per cycle
    Why a function of its own: it is one element of the design.
    Traces: MRD REP-05, HDL-09 | Design: DES-REP-XLAT-105
    Tested by: tests/isb/test_xlat.py::test_sv_lints
    """
    # Combinational: one transaction per cycle. For a ternary core (pair encoding) the load converts the integer to trits
    # by repeated division by 3 and the store by Horner's rule; for a binary core both are a change of width. The SV
    # follows the store policy wrap only; another policy is refused here, so the RTL never silently differs from the C.
    _check_byte_end(link)
    if link.policy != "wrap":
        raise ValueError(f"{link.name}: the SystemVerilog translator is written for the policy wrap, not {link.policy}")
    numeric, storage, digits = link.a.number_encoding.split(":")
    d = int(digits)
    x = f"xlat_{link.name}"
    head = (f"// {NOTICE}\n// SPDX-License-Identifier: GPL-3.0-only\n"
            f"// {x}: the translator on the link {link.name} ({link.a.number_encoding} <-> {link.b.number_encoding}), "
            "policy wrap; generated by gen/isb/xlat.py. Do not edit.\n")
    if numeric == "balanced_ternary" and storage == "pair":
        w = 2 * d
        return head + f"""module {x} (
    input  logic [63:0]  bus_in,      // from memory: the loaded bytes, little-endian, in the low bytes
    input  logic [1:0]   size_log2,   // 0: 1 byte, 1: 2, 2: 4, 3: 8
    input  logic         is_signed,
    output logic [{w - 1}:0]  word_out,    // to the core: {d} trits, trit i in bits 2i+1..2i (01 is +1, 10 is -1)
    input  logic [{w - 1}:0]  word_in,     // from the core
    output logic [63:0]  bus_out      // to memory: the value modulo 2^64
);
    always_comb begin : load_path
        logic [64:0] mag;
        logic        neg;
        logic [63:0] v;
        logic [1:0]  r;
        int unsigned bits;
        bits = 8 << size_log2;
        v = bus_in;
        if (bits < 64) v = v & ((64'd1 << bits) - 64'd1);
        neg = is_signed && v[bits - 1];
        if (neg && bits < 64) v = v | ~((64'd1 << bits) - 64'd1);
        mag = neg ? {{1'b0, (~v) + 64'd1}} : {{1'b0, v}};
        word_out = '0;
        for (int i = 0; i < {d}; i++) begin
            r = 2'(mag % 65'd3);
            mag = mag / 65'd3;
            if (r == 2'd2) begin
                mag = mag + 65'd1;
                word_out[2*i +: 2] = neg ? 2'b01 : 2'b10;
            end else if (r == 2'd1) begin
                word_out[2*i +: 2] = neg ? 2'b10 : 2'b01;
            end
        end
    end

    always_comb begin : store_path
        logic signed [67:0] acc;
        acc = '0;
        for (int i = {d - 1}; i >= 0; i--) begin
            acc = acc * 68'sd3;
            if (word_in[2*i +: 2] == 2'b01) acc = acc + 68'sd1;
            else if (word_in[2*i +: 2] == 2'b10) acc = acc - 68'sd1;
        end
        bus_out = acc[63:0];
    end
endmodule
"""
    if numeric == "binary_integer":
        return head + f"""module {x} (
    input  logic [63:0]  bus_in,
    input  logic [1:0]   size_log2,
    input  logic         is_signed,
    output logic [{d - 1}:0]  word_out,
    input  logic [{d - 1}:0]  word_in,
    output logic [63:0]  bus_out
);
    always_comb begin : load_path
        logic [63:0] v;
        int unsigned bits;
        bits = 8 << size_log2;
        v = bus_in;
        if (bits < 64) begin
            v = v & ((64'd1 << bits) - 64'd1);
            if (is_signed && v[bits - 1]) v = v | ~((64'd1 << bits) - 64'd1);
        end
        word_out = {d}'(v);
    end
    assign bus_out = 64'({{ {{(64 > {d} ? 64 - {d} : 0){{word_in[{d - 1}]}}}}, word_in }});
endmodule
"""
    raise ValueError(f"{link.name}: no SystemVerilog translator for {link.a.number_encoding}")


def atomic_through(link: LinkDecl) -> str:
    """→ the C of a cas that crosses the link: load and translate in, compare in the core's representation, translate out and store, inside one host atomic operation on the binary bytes

    Errors and invariants: indivisible end to end (REP-06)
    Why a function of its own: atomicity is the one property a per-transaction translator does not give by itself
    Traces: MRD REP-06, WMS-01 | Design: DES-REP-XLAT-106
    Tested by: tests/isb/test_xlat.py::test_cas_through_translator
    """
    # The comparison is on values, in the core's representation: the memory's bytes are translated in and compared with
    # the expected word; only then is the new word translated out and stored, by one host compare-and-swap on the same
    # bytes that were read, retried if another writer changed them. A wrapped image may equal the memory's bytes while the
    # values differ, so comparing images alone would not be the core's cas.
    _check_byte_end(link)
    if link.policy not in ("wrap", "reject", "saturate"):
        raise ValueError(f"{link.name}: atomic CAS has no result channel for policy {link.policy!r}")
    x = f"xlat_{link.name}"
    return f"""/* {NOTICE}
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * {x}_cas: cas across the link {link.name}, indivisible end to end (REP-06). Generated by gen/isb/xlat.py. Do not
 * edit. Uses the translators of the same link ({x}_in, {x}_out) and the host's 64-bit compare-and-swap.
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "wm_word.h"

void {x}_in(wm_word_t *r, const uint8_t *bytes, uint32_t size, bool is_signed);
bool {x}_out(uint8_t *bytes, uint32_t size, const wm_word_t *a, bool is_signed);

/* rd holds the expected word and receives the old one; rb is the new word. True when the swap happened. */
bool {x}_cas(uint64_t *mem, wm_word_t *rd, const wm_word_t *rb)
{{
    uint64_t old = __atomic_load_n(mem, __ATOMIC_SEQ_CST);
    bool done = false;
    bool equal = false;

    while (!done) {{
        uint8_t bytes[8];
        wm_word_t seen;
        uint64_t next;

        memcpy(bytes, &old, sizeof bytes);   /* the host is little-endian, as the memory port declares */
        {x}_in(&seen, bytes, 8U, true);
        equal = (wm_cmp(&seen, rd) == 0);
        if (!equal) {{
            done = true;                      /* no swap: the old value is returned below */
        }} else {{
            if (!{x}_out(bytes, 8U, rb, true)) {{
                *rd = seen;                    /* reject: the value has no image; leave memory unchanged */
                return false;
            }}
            memcpy(&next, bytes, sizeof next);
            done = __atomic_compare_exchange_n(mem, &old, next, false, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
        }}
        if (done) {{
            *rd = seen;
        }}
    }}
    return equal;
}}
"""


NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
POLICIES = ("reject", "saturate", "flag", "wrap", "wider")


def _check_byte_end(link: LinkDecl) -> None:
    """The translators are generated with end a the core (its words) and end b binary bytes, little-endian; any other
    pair is refused here, naming the link, so no translator is generated for a pair it was not written for.

    Traces: MRD REP-05 | Design: DES-REP-XLAT-104
    Tested by: tests/isb/test_xlat.py::test_round_trip_bijective
    """
    if not link.b.number_encoding.startswith("binary_integer:twos:") or link.b.order != "little":
        raise ValueError(f"{link.name}: end b must be two's-complement binary bytes, little-endian, "
                         f"not {link.b.number_encoding} ({link.b.order})")
    if link.b.bus_width not in (8, 16, 32, 64):
        raise ValueError(f"{link.name}: a bus of {link.b.bus_width} bits")
