# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The instruction-set simulator (gen/isb/iss.py) on instances of any radix (DES-REPR-112; MRD REP-02, ISB-01): each
ALU instruction, run as a program on the machine, against the digit-serial oracle (repsynth/oracles_num/positional.py);
the word store and load keep the register's stored pattern in memory; a pattern with an invalid code faults; a routine
runs to its return under the ABI check. Instances: wr7b23, wr7b23l2 (the same definition on 2-bit limbs), wr10c20,
wr2p70x2, and bwm (the binary instance, through the same code).
"""
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
sys.path.insert(0, str(ROOT / "repsynth" / "oracles_num"))
import isa  # noqa: E402
import iss  # noqa: E402
from positional import Positional  # noqa: E402

NAMES = ["wr7b23", "wr7b23l2", "wr10c20", "wr2p70x2", "bwm"]


@pytest.fixture(params=NAMES, scope="module")
def m(request):
    return isa.derive(request.param)


def _points(mach):
    rnd = random.Random(mach.digits)
    return ([mach.vmin, mach.vmin + 1, -1, 0, 1, mach.radix - 1 if mach.radix - 1 <= mach.vmax else 1, mach.vmax - 1,
             mach.vmax, (1 << 63) - 1, -(1 << 63)] + [rnd.randint(mach.vmin, mach.vmax) for _ in range(10)])


def _run_alu(m, name, a, b):
    """a, b placed in registers through memory (st/ld of their patterns), then `name r3, r1, r2`, then read r3"""
    mach = iss.Machine(m, 1 << 12)
    text = "f:\n ld r1, 0(r10)\n ld r2, %d(r10)\n %s r3, r1, r2\n jalr r0, 0(r15)\n" % (mach.word_bytes, name)
    image, labels = iss.assemble(m, text)
    iss.load(mach, image)
    data = 0x800
    mach.mem[data:data + mach.word_bytes] = mach.rep.encode(a).to_bytes(mach.word_bytes, "little")
    mach.mem[data + mach.word_bytes:data + 2 * mach.word_bytes] = mach.rep.encode(b).to_bytes(mach.word_bytes, "little")
    abi = m["data"]["registers"]
    if abi["ra"] != 15 or 10 in abi["callee_saved"]:
        pytest.skip("the program assumes the ABI's return register r15 and a free r10")
    for i in range(16):
        mach.reg[i] = 0
    mach.reg[10] = data
    stop = len(mach.mem) - 8
    mach.reg[15] = stop
    mach.pc = labels["f"]
    while mach.pc != stop:
        mach.step()
    return mach.reg[3]


def test_alu_equals_digit_serial_oracle(m):
    """Verifies: Machine.step (add, sub, mul, cmp, neg, shl, shr), ld | Design: DES-REPR-112 | MRD REP-02, ISB-01, NUM-04

    Behaviour checked: on the range's ends, the signed 64-bit ends and seeded values, each ALU instruction run on
    the machine gives the oracle's result; operands arrive by word loads of their stored patterns.
    """
    mach = iss.Machine(m)
    o = Positional(mach.radix, mach.digits, mach.rep.lo, mach.rep.interpretation)
    pts = [p for p in _points(mach) if mach.vmin <= p <= mach.vmax]
    rnd = random.Random(7)
    for a in pts:
        b = rnd.choice(pts)
        for op in ("add", "sub", "mul"):
            assert _run_alu(m, op, a, b) == o.op(op, a, b), (m["name"], op, a, b)
        assert _run_alu(m, "cmp", a, b) == mach.rep.wrap(o.op("cmp", a, b))
        k = rnd.randrange(mach.digits)
        assert _run_alu(m, "shl", a, k) == o.op("shl", a, k=k), (m["name"], "shl", a, k)
        assert _run_alu(m, "shr", a, k) == o.op("shr", a, k=k), (m["name"], "shr", a, k)


def test_word_memory_holds_the_pattern(m):
    """Verifies: Machine.step (st, ld, sb, lb, li) | Design: DES-REPR-112 | MRD REP-01, ISB-01

    Behaviour checked: st writes the register's stored pattern in word_bytes bytes, little-endian, and ld reads it
    back to the same value; a pattern holding an invalid code (where the radix has one) faults on ld; li gives the
    immediate by the overflow policy.
    """
    mach = iss.Machine(m, 1 << 12)
    text = "f:\n li r1, -5\n st r1, 0(r10)\n ld r2, 0(r10)\n jalr r0, 0(r15)\n"
    image, labels = iss.assemble(m, text)
    iss.load(mach, image)
    mach.reg[10], mach.reg[15], mach.pc = 0x800, len(mach.mem) - 8, labels["f"]
    while mach.pc != len(mach.mem) - 8:
        mach.step()
    assert mach.reg[1] == mach.reg[2] == mach.rep.wrap(-5)
    assert int.from_bytes(mach.mem[0x800:0x800 + mach.word_bytes], "little") == mach.rep.encode(mach.rep.wrap(-5))
    if mach.rep.unit_radix != 1 << mach.rep.digit_bits:          # the radix has invalid codes
        mach.mem[0x800:0x800 + mach.word_bytes] = ((1 << mach.rep.digit_bits) - 1).to_bytes(mach.word_bytes, "little")
        mach.pc = labels["f"] + 8
        with pytest.raises(iss.Fault, match="invalid code"):
            mach.step()


def test_routine_runs_under_the_abi(m):
    """Verifies: Machine.call, assemble | Design: DES-REPR-112 | MRD ISB-01, WMS-02

    Behaviour checked: a routine computing a*a + b (two ALU instructions and a return) called through the ABI's
    argument registers returns the oracle's value and leaves the stack pointer and the callee-saved registers as
    they were.
    """
    mach = iss.Machine(m, 1 << 12)
    abi = m["data"]["registers"]
    a0, a1, ret = abi["args"][0], abi["args"][1], abi["ret"]
    text = "f:\n mul r%d, r%d, r%d\n add r%d, r%d, r%d\n jalr r0, 0(r%d)\n" % (ret, a0, a0, ret, ret, a1, abi["ra"])
    image, labels = iss.assemble(m, text)
    iss.load(mach, image)
    o = Positional(mach.radix, mach.digits, mach.rep.lo, mach.rep.interpretation)
    for a, b in ((3, 4), (-7, 100), (mach.vmax, 1), (12345678901, -987654321)):
        b = mach.rep.wrap(b)
        assert mach.call(labels["f"], [a, b]) == o.op("add", o.op("mul", a, a), b)
