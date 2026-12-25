# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Load and validate a text_encoding specification (WP-A1).

The result is a Table: char -> code and code -> char, both total over the listed characters and one-to-one. A mapping
that gives one character two codes, or one code two characters, or a code outside the declared width, is refused with
the offending rows named. Nothing is guessed: a character not in the table is unmapped (rejected or substituted, as
the specification says)."""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml


class EncodingError(ValueError):
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-001
    Tested by: none yet (phase 5 names one)"""
    pass


@dataclass
class Table:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-002
    Tested by: none yet (phase 5 names one)"""
    id: str
    version: str
    charset_name: str
    width: int
    to_code: dict = field(default_factory=dict)     # str (one character) -> int
    to_char: dict = field(default_factory=dict)     # int -> str
    sha256: str = ""
    unmapped: str = "reject"
    substitute: int | None = None

    def encode(self, text: str) -> bytes:
        """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-003
        Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/isb/test_dynlink.py::test_backend_hooks_in_elf64_only, tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
        if self.width > 8:
            raise EncodingError("encode() covers 7- and 8-bit encodings; 16-bit tables are generated, not byte-encoded here")
        out = bytearray()
        for i, ch in enumerate(text):
            c = self.to_code.get(ch)
            if c is None:
                if self.unmapped == "substitute" and self.substitute is not None:
                    c = self.substitute
                else:
                    raise EncodingError(f"character U+{ord(ch):04X} at offset {i} is not in {self.id}")
            out.append(c)
        return bytes(out)

    def decode(self, data: bytes) -> str:
        """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-004
        Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/isb/test_wmcore.py::test_decode_table_equals_reference, tests/test_site.py::test_site_works_from_disk"""
        try:
            return "".join(self.to_char[b] for b in data)
        except KeyError as e:
            raise EncodingError(f"code 0x{e.args[0]:02X} is not in {self.id}")


def _num(text: str) -> int:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-005
    Tested by: none yet (phase 5 names one)"""
    t = text.strip()
    if t.upper().startswith("U+"):
        return int(t[2:], 16)
    return int(t, 16) if t.lower().startswith("0x") else int(t, 10)


BASES = {"identity_ascii": range(0x00, 0x80), "identity_latin1": range(0x00, 0x100), "none": range(0)}


def load(spec_path: str | Path) -> Table:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-006
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_openocd_names.py::test_tcl_text, tests/isb/test_priv.py::test_base_family_unchanged"""
    spec_path = Path(spec_path)
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    ident, enc = spec["identity"], spec["encoding"]
    if ident.get("family") != "text_encoding":
        raise EncodingError(f"{spec_path}: family is {ident.get('family')!r}, not text_encoding")
    width = int(enc["code_width_bits"])
    limit = 1 << width
    base = BASES.get(enc.get("base", "none"))
    if base is None:
        raise EncodingError(f"unknown base {enc.get('base')!r}; use one of {sorted(BASES)}")
    to_code = {chr(c): c for c in base}
    mpath = spec_path.parent / enc["mapping"]
    rows = []
    with open(mpath, encoding="utf-8") as f:
        for n, row in enumerate(csv.reader(l for l in f if not l.startswith("#")), 1):
            if not row or row[0] == "code_point":
                continue
            if len(row) != 2:
                raise EncodingError(f"{mpath} row {n}: expected code_point,code")
            cp, code = _num(row[0]), _num(row[1])
            if not 0 <= code < limit:
                raise EncodingError(f"{mpath} row {n}: code 0x{code:X} outside {width} bits")
            rows.append((n, chr(cp), code))
    seen_char = {}
    for n, ch, code in rows:
        if ch in seen_char:
            raise EncodingError(f"{mpath}: U+{ord(ch):04X} is mapped twice (rows {seen_char[ch]} and {n})")
        seen_char[ch] = n
        to_code[ch] = code
    by_code: dict[int, list[str]] = {}
    for ch, code in to_code.items():
        by_code.setdefault(code, []).append(ch)
    clashes = {c: chs for c, chs in by_code.items() if len(chs) > 1}
    if clashes:
        c, chs = sorted(clashes.items())[0]
        raise EncodingError(f"{mpath}: code 0x{c:02X} is given to {len(chs)} characters ({', '.join(f'U+{ord(x):04X}' for x in chs)}); "
                            f"{len(clashes)} code(s) clash in all. A mapping must be one-to-one: move the base character too.")
    sub = enc.get("substitute_code")
    h = hashlib.sha256(json.dumps({"spec": spec, "table": sorted((ord(k), v) for k, v in to_code.items())}, sort_keys=True).encode()).hexdigest()
    return Table(ident["id"], ident["version"], ident.get("charset_name", ident["id"].upper()), width, to_code,
                 {v: k for k, v in to_code.items()}, h, enc.get("unmapped", "reject"), _num(sub) if sub else None)
