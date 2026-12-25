# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The C helpers of the twm41 port (lib1funcs.c from gen/isb/gcc/gen_gcc_port.py: division and remainder, the shifts,
AND, OR and XOR, written only with addition, subtraction, multiplication and comparisons) compiled by the host's C
compiler and checked against Python's integers (DES-TWM41-125).

What this proves and what it does not: under R-CANON the twm41 compiler gives every C operation its ISO C meaning on
64-bit long (07_PILLAR1_BALANCED_TERNARY.md, theorem T5), so the helpers compute on twm41 what they compute on any
conforming LP64 host. This test proves the algorithms; the twm41 build of the same file is the laptop lane's
(L-P1-2), whose results must equal these.
Points: the axis of the 64-bit range for both operands, shift counts 0, 1, 31, 32, 62, 63, and 400 seeded random pairs.
"""
import ctypes
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gen" / "isb"), str(ROOT / "gen" / "isb" / "gcc")]
import gen_gcc_port  # noqa: E402
import priv  # noqa: E402

LO, HI = -(1 << 63), (1 << 63) - 1
AXIS = [LO, LO + 1, -(1 << 62), -3, -1, 0, 1, 2, 3, 1 << 62, HI - 1, HI]
U = (1 << 64) - 1


@pytest.fixture(scope="module")
def lib():
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no host C compiler")
    files = gen_gcc_port.small_files(priv.derive_priv("twm41"))
    src = next(v for k, v in files.items() if k.endswith("lib1funcs.c"))
    src = re.sub(r"__asm__ \(.*?\);\n", "", src, flags=re.S)          # the twm41 assembly (proved on the simulator)
    src = src.replace("udi __", "udi h__").replace("di __", "di h__").replace("(__udivmoddi4", "(h__udivmoddi4")
    src = re.sub(r"\b__(udivmoddi4|udivdi3|umoddi3)\b", r"h__\1", src)
    d = Path(tempfile.mkdtemp())
    (d / "lib.c").write_text(src)
    subprocess.run([cc, "-O1", "-fPIC", "-shared", "-fwrapv", "-o", str(d / "lib.so"), str(d / "lib.c")], check=True)
    so = ctypes.CDLL(str(d / "lib.so"))
    for name in ("h__anddi3", "h__iordi3", "h__xordi3", "h__udivdi3", "h__umoddi3"):
        getattr(so, name).restype, getattr(so, name).argtypes = ctypes.c_uint64, [ctypes.c_uint64, ctypes.c_uint64]
    for name in ("h__divdi3", "h__moddi3"):
        getattr(so, name).restype, getattr(so, name).argtypes = ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64]
    for name in ("h__ashldi3", "h__lshrdi3"):
        getattr(so, name).restype, getattr(so, name).argtypes = ctypes.c_uint64, [ctypes.c_uint64, ctypes.c_int]
    so.h__ashrdi3.restype, so.h__ashrdi3.argtypes = ctypes.c_int64, [ctypes.c_int64, ctypes.c_int]
    return so


def pairs():
    rnd = random.Random(20261117)
    return [(a, b) for a in AXIS for b in AXIS] + [(rnd.randint(LO, HI), rnd.randint(LO, HI)) for _ in range(400)]


def trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def test_bitwise_and_division(lib):
    """Verifies: lib1funcs | Design: DES-TWM41-125 | MRD D16, ISB-04

    Behaviour checked: and, or, xor of the 64-bit patterns; unsigned and signed (truncating) quotient and remainder,
    with INT64_MIN / -1 left out as C leaves it undefined; division by zero is not called.
    """
    for a, b in pairs():
        ua, ub = a & U, b & U
        assert lib.h__anddi3(ua, ub) == ua & ub and lib.h__iordi3(ua, ub) == ua | ub and lib.h__xordi3(ua, ub) == ua ^ ub
        if b:
            assert lib.h__udivdi3(ua, ub) == ua // ub and lib.h__umoddi3(ua, ub) == ua % ub, (a, b)
            if not (a == LO and b == -1):
                q = trunc_div(a, b)
                assert lib.h__divdi3(a, b) == q and lib.h__moddi3(a, b) == a - q * b, (a, b)


def test_shifts(lib):
    """Verifies: lib1funcs | Design: DES-TWM41-125 | MRD D16, ISB-04

    Behaviour checked: << modulo 2^64, logical >> of the pattern, arithmetic >> (floor division by 2^k) at every axis
    value and the counts 0, 1, 31, 32, 62, 63.
    """
    for a, _ in pairs()[:200]:
        for k in (0, 1, 31, 32, 62, 63):
            assert lib.h__ashldi3(a & U, k) == (a << k) & U, (a, k)
            assert lib.h__lshrdi3(a & U, k) == (a & U) >> k, (a, k)
            assert lib.h__ashrdi3(a, k) == a >> k, (a, k)
