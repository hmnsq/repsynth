# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of gen/isb/codec.py (ARC-ENC; AD-15 to AD-17; DES-ENC-201 to DES-ENC-206): the instruction encoding as
a definition, and the generated codec of fixed-width encodings.

The axes and their points (skills/systems-build-process/references/axes-and-bounds.md):
- instruction width w, decomposed as w = 8q + r. r has the carrier [0, 7]: r = 0 is accepted, r = 1, a point within
  and r = 7 are refused (no point above 7 exists: the carrier collapse). q: 0 refused, 1 the lower bound, points
  within (3, 4, 5, 8), and 9 (72 bits) to show that no upper bound comes from a host integer.
- each field's value: one below its minimum, the minimum, a point within, the maximum, one above.
The C codec is compiled and run here and compared with the Python oracle; both forms of the C (general and
whole-word) are compared with each other where the whole-word form exists.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
import codec  # noqa: E402
import isa  # noqa: E402


def table(bits: int, order: str = "little") -> dict:
    """A two-format encoding of any width: an opcode, two registers and a signed immediate filling the rest."""
    if bits < 24:   # narrow words: an opcode and one small signed field
        op = max(1, bits // 2)
        return {"class": "fixed", "word_bits": bits, "byte_order": order, "id": "t%d" % bits,
                "formats": {"S": {"op": [bits - 1, bits - op], "imm": [bits - op - 1, 0, "signed"]}}}
    imm_hi = min(bits - 15, 63)
    fmt = {"op": [bits - 1, bits - 6], "rd": [bits - 7, bits - 10], "ra": [bits - 11, bits - 14]}
    if imm_hi < bits - 15:
        fmt["zero"] = [bits - 15, imm_hi + 1]
    return {"class": "fixed", "word_bits": bits, "byte_order": order, "id": "t%d%s" % (bits, order[0]),
            "formats": {"I": dict(fmt, imm=[imm_hi, 0, "signed"]),
                        "R": dict({k: v for k, v in fmt.items() if k != "zero"}, zero=[bits - 15, 0])}}


def five_points(f: dict) -> list:
    """(value, accepted) at the five points of a field's range."""
    mid = (f["min"] + f["max"]) // 2
    return [(f["min"] - 1, False), (f["min"], True), (mid, True), (f["max"], True), (f["max"] + 1, False)]


def test_definition_of_family_encoding():
    """Verifies: definition | Design: DES-ENC-201 | MRD REP-02, ENC-01

    Behaviour checked: the family's 32-bit encoding gives the constants that the generators have written by hand until now (4 bytes, step 4, alignment 4, branch offsets counted in instructions), so deriving them changes nothing for bwm and twm
    """
    d = codec.definition(isa.family()["encoding"]["encodings"]["fixed32"])
    assert (d["insn_bits"], d["insn_bytes"], d["pc_unit"], d["pc_step"], d["insn_align"], d["branch_scale"]) == (32, 4, "byte", 4, 4, 4)
    assert d["whole_word"] and d["formats"]["I"]["imm"] == {"hi": 17, "lo": 0, "bits": 18, "signed": True, "min": -131072, "max": 131071}


@pytest.mark.parametrize("bits,accepted", [(0, False), (8, True), (9, False), (12, False), (15, False), (16, True),
                                           (24, True), (32, True), (40, True), (64, True), (72, True)])
def test_definition_width_axis(bits, accepted):
    """Verifies: definition | Design: DES-ENC-201 | MRD REP-02

    Behaviour checked: the width axis w = 8q + r at its points: whole bytes of any count are accepted and give step q; any r from 1 to 7, and q = 0, are refused by name
    """
    if not accepted:
        with pytest.raises(codec.EncodingError):
            codec.definition(table(bits) if bits >= 8 else dict(table(8), word_bits=bits))
        return
    d = codec.definition(table(bits))
    q = bits // 8
    assert (d["insn_bytes"], d["pc_step"], d["insn_align"], d["whole_word"]) == (q, q, q & -q, bits in (8, 16, 32, 64))


def test_definition_refuses_bad_tables():
    """Verifies: definition | Design: DES-ENC-201 | MRD ENC-01

    Behaviour checked: overlapping fields, a field outside the word, bits left unassigned, an unknown class and an unknown byte order are each refused
    """
    good = table(32)
    bad = [dict(good, formats={"X": {"op": [31, 26], "a": [27, 0]}}), dict(good, formats={"X": {"op": [32, 0]}}),
           dict(good, formats={"X": {"op": [31, 26]}}), dict(good, **{"class": "coded"}), dict(good, byte_order="middle")]
    for t in bad:
        with pytest.raises(codec.EncodingError):
            codec.definition(t)


def test_coded_definition_has_no_step():
    """Verifies: coded_definition | Design: DES-ENC-202 | MRD ENC-01, ENC-02

    Behaviour checked: a coded stream counts its program counter in bits and has no constant step (AD-14)
    """
    t = yaml.safe_load((ROOT / "spec/reps/machine/codes/bwmh.yaml").read_text(encoding="utf-8"))
    d = codec.coded_definition(t)
    assert (d["class"], d["pc_unit"], d["pc_step"], d["branch_unit"]) == ("coded", "bit", None, "bit")
    assert d["code_bits"] == {"shortest": 2, "longest": 7}


@pytest.mark.parametrize("bits,order", [(8, "little"), (16, "big"), (24, "little"), (32, "little"), (40, "little"),
                                        (40, "big"), (64, "little"), (72, "big")])
def test_field_axis_five_points(bits, order):
    """Verifies: encode | Design: DES-ENC-203 | MRD ENC-01

    Behaviour checked: every field at its five points: one below the minimum and one above the maximum are refused, the bounds and a point within are encoded and read back
    """
    d = codec.definition(table(bits, order))
    for fmt, fields in d["formats"].items():
        for name, f in fields.items():
            for value, ok in five_points(f):
                if name == "zero" and value != 0:
                    continue
                if ok:
                    assert codec.decode(d, fmt, codec.encode(d, fmt, {name: value}))[name] == value
                else:
                    with pytest.raises(codec.EncodingError):
                        codec.encode(d, fmt, {name: value})


def test_round_trip():
    """Verifies: encode, decode | Design: DES-ENC-203 | MRD ENC-01, NUM-04

    Behaviour checked: decode(encode(x)) = x for the 40-bit encoding of the repository with every field set at once, and the bytes are those of the word in the declared byte order
    """
    d = codec.definition(yaml.safe_load((ROOT / "spec/reps/machine/encodings/fixed40.yaml").read_text(encoding="utf-8")))
    v = {"op": 33, "rd": 3, "ra": 14, "imm": -8}
    b = codec.encode(d, "I", v)
    assert b.hex() == "f8fffffb84" and codec.decode(d, "I", b) == v
    with pytest.raises(codec.EncodingError):
        codec.decode(d, "I", b[:4])


def test_instance_selects_encoding():
    """Verifies: isa.derive, isa._encoding | Design: DES-ENC-205 | MRD REP-02, ENC-01

    Behaviour checked: bwm and twm keep the family's encoding and its constants; wm64e40 takes the 40-bit encoding from its parameter file with the family's instruction set unchanged; the coded instance has the stream's definition with the decoded words' beneath it
    """
    for n in ("bwm", "twm"):
        m = isa.derive(n)
        assert (m["encoding_id"], m["word_bits"], m["code"]["pc_step"]) == ("fixed32", 32, 4)
    m = isa.derive("wm64e40")
    assert (m["encoding_id"], m["word_bits"], m["code"]["insn_bytes"], m["code"]["pc_step"], m["code"]["insn_align"]) == ("fixed40", 40, 5, 5, 1)
    assert [(i["name"], i["opcode"], i["format"]) for i in m["instructions"]] == \
        [(i["name"], i["opcode"], i["format"]) for i in isa.derive("bwm")["instructions"]]
    h = isa.derive("bwmh")["code"]
    assert (h["class"], h["pc_unit"], h["decoded"]["insn_bits"]) == ("coded", "bit", 32)


def test_unreworked_consumer_refuses():
    """Verifies: require | Design: DES-ENC-206 | MRD REP-02

    Behaviour checked: a consumer that still assumes 32-bit words accepts bwm and refuses wm64e40 by name, with the work item that removes the limit
    """
    codec.require(isa.derive("bwm"), "a consumer", "WI-X")
    with pytest.raises(codec.UnsupportedEncoding, match="WI-X"):
        codec.require(isa.derive("wm64e40"), "a consumer", "WI-X")


C_DRIVER = r"""
#include <stdio.h>
#include <string.h>
#include "codec.h"
int main(void)
{
    long long a[8];
    unsigned char b[%(n)d];
    char fmt[8];
    int k, ok;
    while (scanf("%%7s", fmt) == 1) {
        for (k = 0; k < %(maxf)d; k++) { if (scanf("%%lld", &a[k]) != 1) { return 2; } }
        memset(b, 0x5a, sizeof b);
        ok = 0;
%(cases)s
        printf("%%d", ok);
        for (k = 0; k < %(n)d; k++) { printf(" %%02x", b[k]); }
        printf("\n");
    }
    return 0;
}
"""


def run_c(d: dict, rows: list, tmp_path: Path, general: bool) -> list:
    """Compile the generated codec with a driver and run the rows (format, values in field order) through it."""
    names = {f: [x for x in fields if x != "zero"] for f, fields in d["formats"].items()}
    maxf = max(len(v) for v in names.values())
    cases = ""
    for f, ns in names.items():
        # each field in its own C type (C-REV-01): int64_t when signed, uint64_t when not
        ty = ["int64_t" if d["formats"][f][x]["signed"] else "uint64_t" for x in ns]
        args = "".join(", (%s) a[%d]" % (t, i) for i, t in enumerate(ty))
        decl = "".join(" %s r%d = 0;" % (t, i) for i, t in enumerate(ty))
        outs = "".join(", &r%d" % i for i in range(len(ns)))
        same = "".join(" if (r%d != (%s) a[%d]) { ok = -1; }" % (i, t, i) for i, t in enumerate(ty))
        cases += ('        if (strcmp(fmt, "%s") == 0) {%s ok = t_enc_%s(b%s); if (ok) { t_dec_%s(b%s);%s } }\n'
                  % (f, decl, f, args, f, outs, same))
    (tmp_path / "codec.h").write_text(codec.emit_c(d, "t"))
    (tmp_path / "main.c").write_text(C_DRIVER % {"n": d["insn_bytes"], "maxf": maxf, "cases": cases})
    exe = tmp_path / ("codec_general" if general else "codec_word")
    cmd = ["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(tmp_path), "-o", str(exe), str(tmp_path / "main.c")]
    if general:
        cmd.insert(1, "-DT_CODEC_GENERAL")
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    text = "".join("%s %s\n" % (f, " ".join(str(v) for v in vals + [0] * (maxf - len(vals)))) for f, vals in rows)
    return subprocess.run([str(exe)], input=text, check=True, capture_output=True, text=True).stdout.splitlines()


def rows_for(d: dict) -> list:
    """Every field of every format at its five points, the other fields at accepted interior values."""
    rows = []
    for fmt, fields in d["formats"].items():
        names = [x for x in fields if x != "zero"]
        base = [(fields[x]["min"] + fields[x]["max"]) // 2 for x in names]
        for i, x in enumerate(names):
            for value, ok in five_points(fields[x]):
                vals = list(base)
                vals[i] = value
                rows.append((fmt, vals, ok, dict(zip(names, vals))))
    return rows


@pytest.mark.skipif(shutil.which("cc") is None, reason="no C compiler (cc) on this machine")
@pytest.mark.parametrize("bits,order", [(8, "little"), (16, "big"), (24, "little"), (32, "little"), (32, "big"),
                                        (40, "little"), (40, "big"), (64, "little"), (72, "little")])
def test_c_agrees_with_oracle(bits, order, tmp_path):
    """Verifies: emit_c | Design: DES-ENC-204 | MRD ENC-01, ENC-02, REP-02

    Behaviour checked: the generated C, compiled with every warning an error, writes the oracle's bytes for every accepted row, reads its own output back, and writes nothing for a refused row
    """
    d = codec.definition(table(bits, order))
    rows = rows_for(d)
    out = run_c(d, [(f, v) for f, v, _, _ in rows], tmp_path, general=False)
    assert len(out) == len(rows)
    for (fmt, _, ok, values), line in zip(rows, out):
        status, *hexes = line.split()
        if ok:
            assert status == "1" and bytes(int(h, 16) for h in hexes) == codec.encode(d, fmt, values), (fmt, values, line)
        else:
            assert status == "0" and set(hexes) == {"5a"}, (fmt, values, line)


@pytest.mark.skipif(shutil.which("cc") is None, reason="no C compiler (cc) on this machine")
@pytest.mark.parametrize("bits,order", [(8, "little"), (16, "big"), (32, "little"), (32, "big"), (64, "little"), (64, "big")])
def test_c_forms_agree(bits, order, tmp_path):
    """Verifies: emit_c | Design: DES-ENC-204 | MRD REP-02

    Behaviour checked: where the crystallised whole-word form exists, it and the general form give the same output for the same rows: the crystallised form loses nothing
    """
    d = codec.definition(table(bits, order))
    assert d["whole_word"]
    rows = [(f, v) for f, v, _, _ in rows_for(d)]
    assert run_c(d, rows, tmp_path, general=False) == run_c(d, rows, tmp_path, general=True)


FULL_WIDTH = {"class": "fixed", "word_bits": 72, "byte_order": "little", "id": "t72full",
              "formats": {"U": {"op": [71, 64], "u": [63, 0]}, "S": {"op": [71, 64], "s": [63, 0, "signed"]}}}

EXTREMA_C = r"""
#include <stdio.h>
#include "codec.h"
static void show(int ok, const unsigned char *b) { int k; printf("%d", ok); for (k = 0; k < 9; k++) { printf(" %02x", b[k]); } printf("\n"); }
int main(void)
{
    unsigned char b[9];
    uint64_t op, u;
    int64_t s;
    show(t_enc_U(b, 1u, UINT64_C(0)), b);
    show(t_enc_U(b, 2u, UINT64_C(9223372036854775808)), b);
    show(t_enc_U(b, 3u, UINT64_C(18446744073709551615)), b);
    t_dec_U(b, &op, &u);
    printf("%llu %llu\n", (unsigned long long) op, (unsigned long long) u);
    show(t_enc_S(b, 4u, (-INT64_C(9223372036854775807) - 1)), b);
    t_dec_S(b, &op, &s);
    printf("%llu %lld\n", (unsigned long long) op, (long long) s);
    show(t_enc_S(b, 5u, INT64_C(9223372036854775807)), b);
    show(t_enc_U(b, 256u, UINT64_C(7)), b);
    return 0;
}
"""


@pytest.mark.skipif(shutil.which("cc") is None, reason="no C compiler (cc) on this machine")
def test_c_carries_full_64_bit_fields(tmp_path):
    """Verifies: emit_c | Design: DES-ENC-204, DES-ENC-208 | MRD ENC-01

    Behaviour checked: C-REV-01. An unsigned 64-bit field takes 0, 2^63 and 2^64 - 1 and reads 2^64 - 1 back; a signed one takes -2^63 and 2^63 - 1 and reads -2^63 back; the bytes are the oracle's; a neighbouring 8-bit field still refuses 256. Compiled with every warning an error
    """
    d = codec.definition(FULL_WIDTH)
    assert (d["formats"]["U"]["u"]["max"], d["formats"]["S"]["s"]["min"]) == (2 ** 64 - 1, -2 ** 63)
    (tmp_path / "codec.h").write_text(codec.emit_c(d, "t"))
    (tmp_path / "main.c").write_text(EXTREMA_C)
    exe = tmp_path / "extrema"
    subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(tmp_path), "-o", str(exe),
                    str(tmp_path / "main.c")], check=True, capture_output=True, text=True)
    out = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.splitlines()

    def row(fmt, values):
        return "1 " + " ".join("%02x" % x for x in codec.encode(d, fmt, values))
    assert out[0] == row("U", {"op": 1, "u": 0})
    assert out[1] == row("U", {"op": 2, "u": 2 ** 63})
    assert out[2] == row("U", {"op": 3, "u": 2 ** 64 - 1})
    assert out[3] == "3 18446744073709551615"
    assert out[4] == row("S", {"op": 4, "s": -2 ** 63})
    assert out[5] == "4 -9223372036854775808"
    assert out[6] == row("S", {"op": 5, "s": 2 ** 63 - 1})
    assert out[7].startswith("0 ")                      # op = 256 is outside its 8-bit field: refused
    # the oracle's own bounds: one beyond each end is refused
    for fmt, values in (("U", {"u": 2 ** 64}), ("U", {"u": -1}), ("S", {"s": 2 ** 63}), ("S", {"s": -2 ** 63 - 1})):
        with pytest.raises(codec.EncodingError):
            codec.encode(d, fmt, values)


@pytest.mark.parametrize("value", [True, False, 3.0, "3", None, b"\x03", [3]])
def test_encode_refuses_values_that_are_not_integers(value):
    """Verifies: encode, decode | Design: DES-ENC-203, DES-ENC-209 | MRD ENC-01

    Behaviour checked: C-REV-02. A boolean, a float, a string, None, bytes and a list are each refused, never coerced; decode refuses anything but bytes
    """
    d = codec.definition(table(32))
    with pytest.raises(codec.EncodingError, match="not an integer"):
        codec.encode(d, "I", {"imm": value})
    assert codec.decode(d, "I", codec.encode(d, "I", {"imm": 3}))["imm"] == 3
    with pytest.raises(codec.EncodingError):
        codec.decode(d, "I", "abcd")

