# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC6: finding names inside any debugger text and presenting them in both forms (extends WP-B1 without changing it).

split_identifiers(text)   [(start, end, name)] for every C/C++ identifier, skipping keywords, numbers, string
                          literals and register names (r0..r15, x0..x31, ra, sp, pc)
annotate(text)            the same text with each identifier followed by [native] when its Romenagri reading differs
demangle_both(sym)        a C++ symbol (mangled or demangled) with each component annotated, keeping ::, <>, ()"""
from __future__ import annotations

import re
import subprocess

import translit

KEYWORDS = set("""auto break case char const continue default do double else enum extern float for goto if inline int long register
restrict return short signed sizeof static struct switch typedef union unsigned void volatile while bool class namespace template
typename this new delete operator public private protected virtual true false nullptr std""".split())
REG = re.compile(r"^(r\d{1,2}|x\d{1,2}|ra|sp|pc|fp|gp|tp)$")
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[A-Za-z_][A-Za-z0-9_]*|0x[0-9a-fA-F]+|\d+')


def split_identifiers(text: str) -> list[tuple[int, int, str]]:
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-001
    Tested by: tests/debug/test_gdb_cpp.py::test_split"""
    out = []
    for m in TOKEN.finditer(text):
        t = m.group(0)
        if t[0] in "\"'" or t[0].isdigit() or t in KEYWORDS or REG.match(t):
            continue
        out.append((m.start(), m.end(), t))
    return out


def annotate(text: str) -> str:
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-002
    Tested by: none yet (phase 5 names one)"""
    ids = split_identifiers(text)
    forms = translit.native_batch([n for _, _, n in ids])
    res, last = [], 0
    for s, e, n in ids:
        res.append(text[last:e])
        if forms.get(n) and forms[n] != n:
            res.append(f" [{forms[n]}]")
        last = e
    res.append(text[last:])
    return "".join(res)


def demangle_both(sym: str) -> str:
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-003
    Tested by: none yet (phase 5 names one)"""
    if sym.startswith("_Z"):
        r = subprocess.run(["c++filt", sym], capture_output=True, text=True)
        sym = r.stdout.strip() or sym
    return annotate(sym)
