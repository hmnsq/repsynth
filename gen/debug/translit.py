# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Name presentation through Romenagri (shared by the GDB and OpenOCD layers).

native(names) runs the author's own reverse chain once for a batch of names:
    rmn2acii | acii2uni | iconv -f UTF-16 -t UTF-8
with the Romenagri build named by $ROMENAGRI (a directory holding rmn2acii and acii2uni, as Hindawi's install builds it
under .build/chintamani/Romenagri). Hindawi's name ABI writes Romenagri's mid-word vowel mark ^ as _, and rmn2acii
reads _ the same way, so compile-level names go back unchanged. Results are cached per name. If the tools are absent,
the Latin form is returned unchanged and the reason is reported once: the debugger keeps working."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from functools import lru_cache

ASCII_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_warned = []


def _tools() -> str | None:
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-004
    Tested by: none yet (phase 5 names one)"""
    d = os.environ.get("ROMENAGRI")
    if d and all(os.access(os.path.join(d, t), os.X_OK) for t in ("rmn2acii", "acii2uni")):
        return d
    found = shutil.which("rmn2acii")
    return os.path.dirname(found) if found and shutil.which("acii2uni") else None


def native_batch(names: list[str]) -> dict[str, str]:
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-005
    Tested by: none yet (phase 5 names one)"""
    todo = [n for n in dict.fromkeys(names) if ASCII_NAME.match(n) and n not in _cache]
    d = _tools()
    if todo and d:
        env = dict(os.environ, PATH=d + os.pathsep + os.environ.get("PATH", ""), LC_ALL="C.UTF-8")
        r = subprocess.run("rmn2acii | acii2uni | iconv -f UTF-16 -t UTF-8", shell=True, input="\n".join(todo) + "\n",
                           capture_output=True, text=True, env=env)
        out = r.stdout.split("\n")
        if r.returncode == 0 and len(out) >= len(todo):
            for n, f in zip(todo, out):
                _cache[n] = f.strip().replace("﻿", "") or n
    elif todo and not _warned:
        _warned.append(1)
        print("[hindawi names] Romenagri tools not found: set ROMENAGRI to a Romenagri build; showing Latin forms only")
    return {n: _cache.get(n, n) for n in names}


_cache: dict[str, str] = {}


def both(name: str) -> str:
    """'gina_tee [गिनती]', or the name alone when it has no other form.

    Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-006
    Tested by: none yet (phase 5 names one)
    """
    n = native_batch([name])[name]
    return f"{name} [{n}]" if n and n != name else name
