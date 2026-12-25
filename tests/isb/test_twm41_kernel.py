# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of gen/isb/twm41_kernel.py (DES-TWM41-120 to DES-TWM41-123): every kernel text is assembled and run on
the instruction-set simulator of twm41 (gen/isb/iss.py), and its result is compared with Python's integers modulo
2^64 and with the reference functions of gen/isb/exact.py. The texts run here are the texts the compiler's patterns
carry (test_gcc_template_is_the_proved_text).

Points: the axis of the signed 64-bit range (-2^63, -2^63 + 1, -2^62, -1, 0, 1, 2^62, 2^63 - 2, 2^63 - 1), every pair of
them, and 3000 seeded random pairs drawn so that a third are near each end of the range. For each kernel the result
is also checked canonical (R-CANON closure) and the register allocations the compiler may choose are run: the result
register equal to an operand, and distinct.
"""
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
import exact  # noqa: E402
import isa  # noqa: E402
import iss  # noqa: E402
import twm41_kernel as kern  # noqa: E402

LO, HI = -(1 << 63), (1 << 63) - 1
AXIS = [LO, LO + 1, -(1 << 62), -1, 0, 1, 1 << 62, HI - 1, HI]


def wrap(v):
    return (v + (1 << 63)) % (1 << 64) - (1 << 63)


@pytest.fixture(scope="module")
def m():
    return isa.derive("twm41")


@pytest.fixture(scope="module")
def md(m):
    return exact.Model.of(m)


def pairs():
    rnd = random.Random(20261117)
    out = [(a, b) for a in AXIS for b in AXIS]
    for _ in range(3000):
        pick = []
        for _ in range(2):
            r = rnd.random()
            pick.append(rnd.randint(LO, LO + (1 << 40)) if r < 1 / 3 else rnd.randint(HI - (1 << 40), HI) if r < 2 / 3 else rnd.randint(LO, HI))
        out.append(tuple(pick))
    return out


ALLOCATIONS = [  # (d, a, b, k, t): d distinct; d = a; d = b; operands in other registers
    dict(d="r1", a="r1", b="r2", k="r3", t="r4"),
    dict(d="r2", a="r1", b="r2", k="r3", t="r4"),
    dict(d="r5", a="r1", b="r2", k="r3", t="r4"),
    dict(d="r4", a="r1", b="r2", k="r3", t="r4"),     # d = t is allowed: d is written last from t
    dict(d="r3", a="r1", b="r2", k="r3", t="r4"),     # d = k is allowed: k is read last by the insn that writes d
]


def routine(body_lines, alloc, ret):
    """the kernel as a callable routine: K into alloc's k, the kernel, the result moved to r1, return"""
    head = ["f:"] + kern.materialise_k(alloc["k"], "r9")
    return "\n".join(head + body_lines + ["add\tr1, %s, r0" % ret, "jalr\tr0, 0(r15)"]) + "\n"


def runner(m, src):
    mach = iss.Machine(m, 1 << 12)
    image, labels = iss.assemble(m, src)
    iss.load(mach, image)
    return lambda *args: mach.call(labels["f"], list(args))


def test_materialise_k(m):
    """Verifies: materialise_k | Design: DES-TWM41-120 | MRD D16

    Behaviour checked: the three instructions give K = -2^63 exactly, and refuse the same register twice.
    """
    call = runner(m, "\n".join(["f:"] + kern.materialise_k("r1", "r2") + ["jalr\tr0, 0(r15)"]) + "\n")
    assert call() == kern.K_VALUE == LO
    with pytest.raises(ValueError):
        kern.materialise_k("r1", "r1")


@pytest.mark.parametrize("name,template,ref", [("add", kern.ADD, lambda md, a, b: exact.add(md, a, b)),
                                               ("sub", kern.SUB, lambda md, a, b: exact.sub(md, a, b))])
def test_add_sub_all_points(m, md, name, template, ref):
    """Verifies: ADD, SUB | Design: DES-TWM41-121 | MRD D16, REP-02

    Behaviour checked: for every allocation and every pair (axis and random), the kernel's result equals (a op b) modulo
    2^64 as a canonical value and equals exact.add / exact.sub; in particular 2^63 - 1 + 2^63 - 1 gives -2 (the case
    D-029's helper gets wrong) and -2^63 + -2^63 gives 0.
    """
    ps = pairs()
    for alloc in ALLOCATIONS:
        call = runner(m, routine(kern.text(template, **alloc), alloc, alloc["d"]))
        for a, b in ps:
            got = call(a, b) if alloc["a"] == "r1" else None
            want = wrap(a + b) if name == "add" else wrap(a - b)
            assert got == want == ref(md, a, b), (name, alloc, a, b, got, want)
            assert LO <= got <= HI
    call = runner(m, routine(kern.text(kern.ADD, **ALLOCATIONS[0]), ALLOCATIONS[0], "r1"))
    assert call(HI, HI) == -2 and call(LO, LO) == 0 and call(HI, 1) == LO


def test_neg_all_points(m, md):
    """Verifies: NEG | Design: DES-TWM41-121 | MRD D16

    Behaviour checked: -a modulo 2^64 for every axis and random value, -(-2^63) = -2^63, and equal to exact.neg.
    """
    for alloc in (dict(d="r1", a="r1", k="r3"), dict(d="r5", a="r1", k="r3")):
        call = runner(m, routine(kern.text(kern.NEG, **alloc), alloc, alloc["d"]))
        for a, _ in pairs():
            assert call(a) == wrap(-a) == exact.neg(md, a)
    assert call(LO) == LO


@pytest.mark.parametrize("name,template", [("ltu", kern.LTU), ("geu", kern.GEU)])
def test_unsigned_branches(m, md, name, template):
    """Verifies: LTU, GEU | Design: DES-TWM41-123 | MRD D16

    Behaviour checked: the branch is taken exactly when the 64-bit patterns compare as the code says (a <u b for ltu,
    a >=u b for geu), for every pair, and agrees with exact.ucmp.
    """
    body = kern.text(template, a="r1", b="r2", L="taken")
    src = "\n".join(["f:"] + body + ["li\tr1, 0", "jalr\tr0, 0(r15)", "taken:", "li\tr1, 1", "jalr\tr0, 0(r15)"]) + "\n"
    call = runner(m, src)
    for a, b in pairs():
        ua, ub = a % (1 << 64), b % (1 << 64)
        want = int(ua < ub) if name == "ltu" else int(ua >= ub)
        assert call(a, b) == want, (name, a, b)
        assert want == (int(exact.ucmp(md, a, b) < 0) if name == "ltu" else int(exact.ucmp(md, a, b) >= 0))


def test_mul_axis_points(m, md):
    """Verifies: mul_text | Design: DES-TWM41-122 | MRD D16

    Behaviour checked: __muldi3 gives a * b modulo 2^64 (canonical) for every pair of axis points, equal to exact.mul;
    the frame is restored and r12, r13 are untouched (Machine.call checks both); the routine has no branch.
    """
    lines = kern.mul_text("f")
    call = runner(m, "\n".join(lines) + "\n")
    for a in AXIS:
        for b in AXIS:
            assert call(a, b) == wrap(a * b) == exact.mul(md, a, b), (a, b)
    assert not any(ln.split("\t")[0] in ("beq", "bne", "blt", "bge", "jal") for ln in lines)


def test_mul_random(m):
    """Verifies: mul_text | Design: DES-TWM41-122 | MRD D16

    Behaviour checked: __muldi3 at 3000 seeded random pairs (a third near each end of the range) and at the products whose
    columns carry the most (all bytes 0xff: -1 * -1, and (2^63 - 1) squared).
    """
    call = runner(m, "\n".join(kern.mul_text("f")) + "\n")
    for a, b in pairs()[81:]:
        assert call(a, b) == wrap(a * b), (a, b)
    assert call(-1, -1) == 1 and call(HI, HI) == wrap(HI * HI) == 1


def test_text_refuses_bad_aliasing():
    """Verifies: text | Design: DES-TWM41-121 | MRD D16

    Behaviour checked: a scratch register equal to an operand or to k is refused; a missing register is refused.
    """
    for bad in (dict(d="r1", a="r1", b="r2", k="r3", t="r2"), dict(d="r1", a="r1", b="r2", k="r3", t="r3"),
                dict(d="r1", a="r1", b="r2", k="r3", t="r1")):
        with pytest.raises(ValueError):
            kern.text(kern.ADD, **bad)
    with pytest.raises(ValueError):
        kern.text(kern.ADD, d="r1", a="r1", b="r2", t="r4")


def test_gcc_template_is_the_proved_text():
    """Verifies: gcc_template | Design: DES-TWM41-121 | MRD D16, ISB-04

    Behaviour checked: the template the generator writes into the md file is the proved text with %0 ... in place of the
    registers, line for line (labels at the start of a line, instructions after a tab).
    """
    tpl = kern.gcc_template(kern.ADD, dict(d="%0", a="%1", b="%2", k="%3", t="%4"))
    lines = tpl.split("\\n")
    proved = kern.text(kern.ADD, d="%0", a="%1", b="%2", k="%3", t="%4")
    assert [ln.replace("\\t", "\t").lstrip("\t") for ln in lines] == proved
    assert lines[0] == "bge\\t%1, r0, 1f" and lines[4] == "1:"


def test_materialise_any_value(m):
    """Verifies: materialise | Design: DES-TWM41-124 | MRD D16

    Behaviour checked: any register value, including M, -M, INV256 and values beyond the 64-bit range, is built exactly;
    256 * INV256 is 1 modulo 3^41.
    """
    big = (3 ** 41 - 1) // 2
    assert (256 * kern.INV256 - 1) % 3 ** 41 == 0 and abs(kern.INV256) <= big
    for v in (big, -big, kern.INV256, 0, -1, 1 << 63, -(1 << 63), 12345678901234567890, (1 << 19), -(1 << 19) - 1):
        src = "\n".join(["f:"] + kern.materialise(v, "r1", "r2") + ["jalr\tr0, 0(r15)"]) + "\n"
        assert runner(m, src)() == v, v
    with pytest.raises(ValueError):
        kern.materialise(big + 1, "r1", "r2")


def test_subword_moves(m):
    """Verifies: si_load, hi_load, hi_store, si_const | Design: DES-TWM41-124 | MRD D16

    Behaviour checked: at every axis value and 300 seeded random values, the half store writes exactly the value's two
    low bytes and leaves both neighbouring bytes as they were; the half and word loads give the zero-extended field at
    an odd and at an aligned offset; a 32-bit constant at the ends of the int range is built exactly; the forbidden
    register choices are refused.
    """
    rnd = random.Random(20261117)
    values = AXIS + [rnd.randint(LO, HI) for _ in range(300)]
    store = "\n".join(["f:"] + kern.hi_store("r1", 513, "r2") + ["jalr\tr0, 0(r15)"]) + "\n"
    mach = iss.Machine(m, 1 << 12)
    image, labels = iss.assemble(m, store)
    iss.load(mach, image)
    for x in values:
        mach.mem[512:516] = b"\xa5\x00\x00\x5a"
        mach.call(labels["f"], [x, 0])
        assert bytes(mach.mem[512:516]) == b"\xa5" + (x % 65536).to_bytes(2, "little") + b"\x5a", x
    for off in (513, 520):
        for fn, size in ((kern.hi_load, 2), (kern.si_load, 4)):
            src = "\n".join(["f:"] + fn("r1", off, "r2") + ["jalr\tr0, 0(r15)"]) + "\n"
            mach = iss.Machine(m, 1 << 12)
            iss.load(mach, iss.assemble(m, src)[0])
            for x in values[:40]:
                mach.mem[off:off + size] = (x % (1 << (8 * size))).to_bytes(size, "little")
                assert mach.call(0, [0, 0]) == x % (1 << (8 * size)), (fn.__name__, off, x)
    for v in (-(1 << 31), (1 << 31) - 1, (1 << 32) - 1, 1 << 21, -(1 << 21) - 1):
        src = "\n".join(["f:"] + kern.si_const("r1", v) + ["jalr\tr0, 0(r15)"]) + "\n"
        assert runner(m, src)() == v
    for bad in (lambda: kern.si_load("r2", 0, "r2"), lambda: kern.hi_load("r2", 0, "r2"), lambda: kern.hi_store("r9", 0, "r2"),
                lambda: kern.hi_store("r1", 0, "r11")):
        with pytest.raises(ValueError):
            bad()
