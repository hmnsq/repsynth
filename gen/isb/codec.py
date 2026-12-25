# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the instruction encoding as a definition (C-ENCODING), and the codec generator for the class of
fixed-width field encodings (ARC-ENC; AD-15 to AD-17).

An encoding lays an instruction set down in bits. Everything a tool needs to know about that (the instruction's
length, the unit and step of the program counter, the alignment, the unit of branch offsets, the range of every
field) is derived here from the encoding's table, once, and read from here by every consumer. The family's 32-bit
encoding is one value of the table; a consumer that writes 32 or 4 itself is a defect (REP-02).

What goes in it: `definition` (the derived constants), the Python codec used as the oracle, and `emit_c` (the
generated C codec, with its crystallised whole-word form). What must not: any instruction set (operations and
opcodes are the family's), and the coded class, which is gen/isb/codetable.py.

Why this resolution: one codec generator serves a class of encodings, parameterised by the encoding's table; the
definition and the two codecs sit together because they must agree bit for bit.
Architecture and design: ARC-ENC; AD-15, AD-16, AD-17; DES-ENC-201 to DES-ENC-205.
"""
from __future__ import annotations

FIELD_VALUE_BITS = 64      # a field's value travels in a 64-bit host integer in both codecs (the codec's carrier)
WHOLE_WORD_BITS = (8, 16, 32, 64)   # widths at which the generated C reads and writes one host integer (DES-ENC-204)


class EncodingError(ValueError):
    """An encoding table that cannot be laid down, or a field value outside its range."""


class UnsupportedEncoding(NotImplementedError):
    """A consumer that has not yet been made to derive from the code definition was given an encoding other than the
    one it was written for. It refuses instead of emitting text that would be wrong (rule A.4: refuse, never pretend)."""


def require(m: dict, who: str, work_item: str, insn_bits: tuple = (32,), classes: tuple = ("fixed",)) -> None:
    """refuse instance m in consumer `who` unless its code definition is one the consumer already derives from

    Errors and invariants: raises UnsupportedEncoding naming the consumer and the work item that removes the limit
    Why a function of its own: every consumer not yet reworked refuses in the same words, and the list of such
    consumers is found by searching for this call
    Traces: MRD REP-02 | Design: DES-ENC-206
    Tested by: tests/isb/test_codec.py::test_unreworked_consumer_refuses
    """
    code = m["code"]
    if code["class"] not in classes or (code["class"] == "fixed" and code["insn_bits"] not in insn_bits):
        raise UnsupportedEncoding("%s: %s still assumes %s-bit %s instructions; encoding %s is refused until work item %s is done"
                                  % (m["name"], who, "/".join(map(str, insn_bits)), "/".join(classes), code["id"], work_item))


def definition(enc: dict, branch_unit: str = "instruction") -> dict:
    """an encoding's table → the code definition (C-ENCODING) that every consumer reads

    Errors and invariants: refuses a class other than fixed; a width that is not a positive whole number of bytes
    (the address convention for other widths is open: from_ac/Q-017 to Q-020); a byte order other than little or big;
    a field outside the word, wider than the codec's carrier or overlapping another; a format that leaves bits of the
    word unassigned
    Why a function of its own: one producer of every constant that follows from the encoding
    Traces: MRD REP-02, ENC-01 | Design: DES-ENC-201
    Tested by: tests/isb/test_codec.py::test_definition_of_family_encoding, tests/isb/test_codec.py::test_definition_width_axis, tests/isb/test_codec.py::test_definition_refuses_bad_tables
    """
    cls = enc.get("class", "fixed")
    if cls != "fixed":
        raise EncodingError("encoding class %r is not 'fixed' (coded streams: gen/isb/codetable.py)" % cls)
    w = enc.get("word_bits")
    if not isinstance(w, int) or isinstance(w, bool) or w < 8 or w % 8:
        raise EncodingError("word_bits %r is not a positive whole number of bytes" % (w,))
    order = enc.get("byte_order", "little")
    if order not in ("little", "big"):
        raise EncodingError("byte_order %r is neither little nor big" % (order,))
    if branch_unit not in ("instruction", "byte"):
        raise EncodingError("branch_unit %r is neither instruction nor byte" % (branch_unit,))
    formats = {}
    for fname, layout in enc["formats"].items():
        used, fields = 0, {}
        for field, rng in layout.items():
            hi, lo = rng[0], rng[1]
            signed = len(rng) > 2 and rng[2] == "signed"
            if not (isinstance(hi, int) and isinstance(lo, int)) or not 0 <= lo <= hi < w:
                raise EncodingError("format %s field %s: [%r, %r] is not a bit range of a %d-bit word" % (fname, field, hi, lo, w))
            bits = hi - lo + 1
            if bits > FIELD_VALUE_BITS:
                raise EncodingError("format %s field %s: %d bits exceed the codec's %d-bit carrier" % (fname, field, bits, FIELD_VALUE_BITS))
            mask = ((1 << bits) - 1) << lo
            if used & mask:
                raise EncodingError("format %s field %s overlaps another field" % (fname, field))
            used |= mask
            fields[field] = {"hi": hi, "lo": lo, "bits": bits, "signed": signed,
                             "min": -(1 << (bits - 1)) if signed else 0,
                             "max": (1 << (bits - 1)) - 1 if signed else (1 << bits) - 1}
        if used != (1 << w) - 1:
            raise EncodingError("format %s leaves bits of the %d-bit word unassigned" % (fname, w))
        formats[fname] = fields
    nbytes = w // 8
    return {"class": "fixed", "id": enc.get("id", "fixed%d" % w), "insn_bits": w, "insn_bytes": nbytes,
            "byte_order": order, "pc_unit": "byte", "pc_step": nbytes,
            # the largest power of two that divides the length: where an instruction may start
            "insn_align": nbytes & -nbytes,
            "branch_unit": branch_unit, "branch_scale": nbytes if branch_unit == "instruction" else 1,
            "whole_word": w in WHOLE_WORD_BITS, "formats": formats}


def coded_definition(table: dict) -> dict:
    """a code table (gen/isb/codetable.py) → the code definition of a coded stream: bit-counted program counter (AD-14),
    no constant step

    Errors and invariants: none beyond the table's own (codetable.validate)
    Why a function of its own: the two classes give consumers the same keys, so a consumer asks one question
    Traces: MRD ENC-01, ENC-02 | Design: DES-ENC-202
    Tested by: tests/isb/test_codec.py::test_coded_definition_has_no_step
    """
    lengths = sorted({len(c) for c in table["codes"].values()})
    return {"class": "coded", "id": table.get("instance", "coded"), "insn_bits": None, "insn_bytes": None,
            "byte_order": None, "pc_unit": "bit", "pc_step": None, "insn_align": 1, "branch_unit": "bit",
            "branch_scale": 1, "whole_word": False, "formats": None,
            "code_bits": {"shortest": lengths[0], "longest": lengths[-1]}}


def _check(code: dict, fmt: str, values: dict) -> dict:
    fields = code["formats"].get(fmt)
    if fields is None:
        raise EncodingError("no format %r in encoding %s" % (fmt, code["id"]))
    extra = set(values) - set(fields)
    if extra:
        raise EncodingError("format %s has no field %s" % (fmt, sorted(extra)))
    return fields


def encode(code: dict, fmt: str, values: dict) -> bytes:
    """field values → the instruction's bytes (the Python codec, the oracle of the generated C)

    Errors and invariants: refuses a value that is not an integer (nothing is coerced: C-REV-02) and a value outside its field's range (never truncates); a field not given is zero
    Why a function of its own: the oracle is written on whole integers, independently of the C's byte arithmetic
    Traces: MRD ENC-01, NUM-04 | Design: DES-ENC-203
    Tested by: tests/isb/test_codec.py::test_field_axis_five_points, tests/isb/test_codec.py::test_round_trip
    """
    word = 0
    for field, f in _check(code, fmt, values).items():
        v = values.get(field, 0)
        # C-REV-02: a value is an integer or it is refused; nothing is coerced (True, 3.0 and "3" are not integers
        # here), because a coerced value is a value the caller did not write
        if isinstance(v, bool) or not isinstance(v, int):
            raise EncodingError("format %s field %s: %r is not an integer" % (fmt, field, v))
        if not f["min"] <= v <= f["max"]:
            raise EncodingError("format %s field %s: %d is outside [%d, %d]" % (fmt, field, v, f["min"], f["max"]))
        word |= (v & ((1 << f["bits"]) - 1)) << f["lo"]
    return word.to_bytes(code["insn_bytes"], code["byte_order"])


def decode(code: dict, fmt: str, data: bytes) -> dict:
    """the instruction's bytes → field values, signed fields sign-extended

    Errors and invariants: refuses data of another length than the instruction's
    Why a function of its own: the other direction of the codec
    Traces: MRD ENC-01, NUM-04 | Design: DES-ENC-203
    Tested by: tests/isb/test_codec.py::test_round_trip
    """
    if not isinstance(data, (bytes, bytearray)):
        raise EncodingError("the instruction's bytes must be bytes, not %s" % type(data).__name__)
    if len(data) != code["insn_bytes"]:
        raise EncodingError("%d bytes given, the instruction has %d" % (len(data), code["insn_bytes"]))
    word = int.from_bytes(data, code["byte_order"])
    out = {}
    for field, f in _check(code, fmt, {}).items():
        v = (word >> f["lo"]) & ((1 << f["bits"]) - 1)
        if f["signed"] and v >> (f["bits"] - 1):
            v -= 1 << f["bits"]
        out[field] = v
    return out


def emit_c(code: dict, prefix: str) -> str:
    """the code definition → a C header: the constants, and for every format `<prefix>_enc_<F>` and `<prefix>_dec_<F>`

    Errors and invariants: a signed field is passed and returned as int64_t, an unsigned one as uint64_t (C-REV-01), so every field carries its whole declared range; the encoder returns 0 and writes nothing when a value is outside its field's range. The
    general form moves each field bit range through the instruction's bytes; when the width is that of a host
    integer (8, 16, 32 or 64 bits) the crystallised form reads and writes one integer, selected by the definition's
    `whole_word`, never by the generator's choice, and the general form stays available under
    `<PREFIX>_CODEC_GENERAL`
    Why a function of its own: every place that writes or patches an instruction calls this encoder
    Traces: MRD ENC-01, ENC-02, REP-02 | Design: DES-ENC-204
    Tested by: tests/isb/test_codec.py::test_c_agrees_with_oracle, tests/isb/test_codec.py::test_c_forms_agree
    """
    if code["class"] != "fixed":
        raise EncodingError("emit_c is the codec of fixed-width encodings; %s is %s" % (code["id"], code["class"]))
    P, n, w = prefix.upper(), code["insn_bytes"], code["insn_bits"]
    little = code["byte_order"] == "little"
    out = ["""/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: GPL-3.0-only
 * The instruction codec of encoding %s: %d-bit words, %s-endian. Generated by gen/isb/codec.py (emit_c) from the
 * encoding's table. Do not edit.
 * Traces: MRD ENC-01, ENC-02, REP-02 | Design: DES-ENC-204 */
#ifndef %s_CODEC_H
#define %s_CODEC_H
#include <stdint.h>

#define %s_INSN_BITS %d
#define %s_INSN_BYTES %d
#define %s_INSN_ALIGN %d
#define %s_PC_STEP %d
#define %s_BRANCH_SCALE %d
""" % (code["id"], w, code["byte_order"], P, P, P, w, P, n, P, code["insn_align"], P, code["pc_step"], P, code["branch_scale"])]
    # the instruction as an array of bytes; bit k of the word lives in byte (k / 8) counted from the low end
    idx = "(k) / 8u" if little else "%du - (k) / 8u" % (n - 1)
    out.append("""
/* general form: bit k of the instruction word is bit (k %% 8) of byte %s_BYTE_OF(k) */
#define %s_BYTE_OF(k) (%s)

static inline uint64_t %s_get_general(const uint8_t *b, unsigned hi, unsigned lo)
{
    uint64_t v = 0;
    unsigned k;

    for (k = hi + 1u; k-- > lo; ) {
        v = (v << 1) | (uint64_t) ((b[%s_BYTE_OF(k)] >> (k %% 8u)) & 1u);
    }
    return v;
}

static inline void %s_put_general(uint8_t *b, unsigned hi, unsigned lo, uint64_t v)
{
    unsigned k;

    for (k = lo; k <= hi; k++) {
        uint8_t bit = (uint8_t) (1u << (k %% 8u));

        if ((v >> (k - lo)) & 1u) {
            b[%s_BYTE_OF(k)] |= bit;
        } else {
            b[%s_BYTE_OF(k)] &= (uint8_t) ~bit;
        }
    }
}
""" % (P, P, idx, prefix, P, prefix, P, P))
    if code["whole_word"]:
        t = "uint%d_t" % w
        loads = " | ".join("((%s) b[%d] << %d)" % (t, i if little else n - 1 - i, 8 * i) for i in range(n))
        stores = "\n".join("    b[%d] = (uint8_t) (x >> %d);" % (i if little else n - 1 - i, 8 * i) for i in range(n))
        out.append("""
/* crystallised form (the width is a host integer's): one load, shifts and masks, one store */
static inline uint64_t %s_get_word(const uint8_t *b, unsigned hi, unsigned lo)
{
    %s x = (%s) (%s);
    unsigned bits = hi - lo + 1u;

    return (uint64_t) (x >> lo) & (bits == 64u ? ~UINT64_C(0) : ((UINT64_C(1) << bits) - 1u));
}

static inline void %s_put_word(uint8_t *b, unsigned hi, unsigned lo, uint64_t v)
{
    unsigned bits = hi - lo + 1u;
    uint64_t mask = (bits == 64u ? ~UINT64_C(0) : ((UINT64_C(1) << bits) - 1u)) << lo;
    %s x = (%s) (%s);

    x = (%s) ((x & (%s) ~mask) | (%s) ((v << lo) & mask));
%s
}

#ifdef %s_CODEC_GENERAL
#define %s_get %s_get_general
#define %s_put %s_put_general
#else
#define %s_get %s_get_word
#define %s_put %s_put_word
#endif
""" % (prefix, t, t, loads, prefix, t, t, loads, t, t, t, stores, P, prefix, prefix, prefix, prefix, prefix, prefix, prefix, prefix))
    else:
        out.append("\n#define %s_get %s_get_general\n#define %s_put %s_put_general\n" % (prefix, prefix, prefix, prefix))
    def ctype(fd: dict) -> str:
        # C-REV-01: a field's C type follows its signedness, so that an unsigned 64-bit field carries its whole
        # range (up to 2^64 - 1) and a signed one its whole range (from -2^63); int64_t for both could not
        return "int64_t" if fd["signed"] else "uint64_t"

    def literal(v: int, fd: dict) -> str:
        if not fd["signed"]:
            return "UINT64_C(%d)" % v
        return "(-INT64_C(%d) - 1)" % (-(v + 1)) if v < 0 else "INT64_C(%d)" % v

    for fname, fields in code["formats"].items():
        names = [f for f in fields if f != "zero"]
        args = "".join(", %s %s" % (ctype(fields[f]), f) for f in names)
        checks = ""
        for f in names:
            fd = fields[f]
            if fd["bits"] == FIELD_VALUE_BITS:
                continue          # the type's range is the field's range: every value is accepted, no test is written
            cond = "%s > %s" % (f, literal(fd["max"], fd))
            if fd["signed"]:
                cond = "%s < %s || %s" % (f, literal(fd["min"], fd), cond)
            checks += "    if (%s) {\n        return 0;\n    }\n" % cond
        puts = "".join("    %s_put(b, %du, %du, (uint64_t) %s);\n" % (prefix, fields[f]["hi"], fields[f]["lo"],
                                                                     "0" if f == "zero" else f) for f in fields)
        out.append("""
/* format %s: 1 when written, 0 when a value is outside its field (nothing is written then) */
static inline int %s_enc_%s(uint8_t *b%s)
{
%s%s    return 1;
}
""" % (fname, prefix, fname, args, checks, puts))
        gets = ""
        for f in names:
            fd = fields[f]
            raw = "%s_get(b, %du, %du)" % (prefix, fd["hi"], fd["lo"])
            if fd["signed"] and fd["bits"] < FIELD_VALUE_BITS:
                sign = "UINT64_C(1) << %d" % (fd["bits"] - 1)
                gets += "    *%s = (int64_t) ((%s ^ (%s)) - (%s));\n" % (f, raw, sign, sign)
            elif fd["signed"]:
                gets += "    *%s = (int64_t) %s;\n" % (f, raw)
            else:
                gets += "    *%s = %s;\n" % (f, raw)
        out.append("""
static inline void %s_dec_%s(const uint8_t *b%s)
{
%s}
""" % (prefix, fname, "".join(", %s *%s" % (ctype(fields[f]), f) for f in names), gets))
    out.append("\n#endif\n")
    return "".join(out)

import sys as _sys; _sys.modules.setdefault('codec', _sys.modules[__name__]); _sys.modules.setdefault('gen.isb.codec', _sys.modules[__name__])
