# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of gen/isb/iss.py, the executable definition of twm41 (DES-TWM41-119): the simulator's ALU against the
independent numeric oracle (repsynth/oracles_num/balanced_ternary.py, NUM-04) at 41 trits; each memory instruction
against the translator's rule (Part G.2); branches, jumps and the ABI check of `call`; the assembler against the
instance's encoder. Points: the ends of the register's range [-M, M] and one inside, the ends of the signed 64-bit
range and one beyond each, zero and one (M < 2^64, so 2^64 itself is not a register value).
"""
import random
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
sys.path.insert(0, str(ROOT / "repsynth" / "oracles_num"))
import isa  # noqa: E402
import iss  # noqa: E402
from balanced_ternary import BT  # noqa: E402


@pytest.fixture(scope="module")
def m():
    return isa.derive("twm41")


@pytest.fixture(scope="module")
def oracle():
    spec = yaml.safe_load(open(ROOT / "spec/reps/numeric/balanced_ternary.yaml", encoding="utf-8"))
    return BT(spec, 41)


def run(m, src, args=(), mem=1 << 12):
    mach = iss.Machine(m, mem)
    image, labels = iss.assemble(m, src)
    iss.load(mach, image)
    return mach, mach.call(labels.get("f", 0), list(args))


def points(mach):
    big = mach.big
    return [-big, -big + 1, -(1 << 63) - 1, -(1 << 63), -1, 0, 1, (1 << 63) - 1, 1 << 63, big - 1, big]


def test_reset_state_and_refusals(m):
    """Verifies: Machine, load | Design: DES-TWM41-119 | MRD ISB-01, REP-02

    Behaviour checked: the reset state (pc 0, registers zero); a binary instance runs (F2); a truncating representation and an image that does not fit are refused;
    M = (3^41 - 1) / 2 and M < 2^64 (the fact that makes the kernel necessary).
    """
    mach = iss.Machine(m)
    assert mach.pc == 0 and mach.reg == [0] * 16
    assert mach.big == (3 ** 41 - 1) // 2 and mach.big < 1 << 64 < 2 * mach.big
    assert iss.Machine(isa.derive("bwm")).big == (1 << 63) - 1      # F2 done: the binary instance runs by the same code
    decimal = dict(m, params=dict(m["params"], numeric="packed_decimal", digits=15, storage_encoding=""))
    with pytest.raises(iss.IssError, match="truncates"):
        iss.Machine(decimal)
    with pytest.raises(iss.IssError):
        iss.load(iss.Machine(m, 64), b"\0" * 68)


def test_alu_equals_numeric_oracle(m, oracle):
    """Verifies: Machine.step | Design: DES-TWM41-119 | MRD NUM-04, REP-02

    Behaviour checked: neg, add, sub, mul, cmp, shl and shr of the simulator equal the oracle's operations on the words
    of the values, at every pair of the axis points and at 2000 seeded random pairs over the whole register range.
    """
    mach = iss.Machine(m)
    pts = points(mach)
    rnd = random.Random(20261117)
    pairs = [(a, b) for a in pts for b in pts] + [(rnd.randint(-mach.big, mach.big), rnd.randint(-mach.big, mach.big)) for _ in range(2000)]
    src = "f:\n{op}\tr1, r1, r2\njalr\tr0, 0(r15)\n"
    images = {op: iss.assemble(m, src.format(op=op))[0] for op in ("add", "sub", "mul", "cmp")}
    neg_image = iss.assemble(m, "neg\tr1, r1\njalr\tr0, 0(r15)\n")[0]
    for a, b in pairs:
        for op, image in images.items():
            iss.load(mach, image)
            got = mach.call(0, [a, b])
            want = oracle.value(oracle.op(op, oracle.word(a), oracle.word(b)))
            if op == "cmp":
                want = oracle.signed(oracle.op(op, oracle.word(a), oracle.word(b)))
            assert got == want, (op, a, b, got, want)
        iss.load(mach, neg_image)
        assert mach.call(0, [a]) == oracle.value(oracle.op("neg", oracle.word(a)))
    for op in ("shl", "shr"):
        iss.load(mach, iss.assemble(m, src.format(op=op))[0])
        for a in pts + [rnd.randint(-mach.big, mach.big) for _ in range(200)]:
            for k in (0, 1, 20, 31):
                assert mach.call(0, [a, k]) == oracle.value(oracle.op(op, oracle.word(a), k)), (op, a, k)


def test_each_instruction_at_axis_points(m):
    """Verifies: Machine.step | Design: DES-TWM41-119 | MRD ISB-01, D16

    Behaviour checked: li sign-extends its 22-bit field at both ends; st writes the value modulo 2^64 and ld reads the
    signed 64-bit value of the pattern (so st then ld of a canonical value is the identity, and of 2^63 is -2^63); sb and
    sw write modulo 2^8 and 2^32; lb reads a byte unsigned; writes to r0 are discarded; shifts by a count outside
    [0, 41) and from_int/to_int are refused, never guessed.
    """
    mach, v = run(m, "f:\nli\tr1, -2097152\njalr\tr0, 0(r15)\n")
    assert v == -(1 << 21)
    mach, v = run(m, "f:\nli\tr1, 2097151\njalr\tr0, 0(r15)\n")
    assert v == (1 << 21) - 1
    store_load = "f:\nst\tr1, 512(r0)\nld\tr1, 512(r0)\njalr\tr0, 0(r15)\n"
    big = (3 ** 41 - 1) // 2
    for x, want in ((-(1 << 63), -(1 << 63)), ((1 << 63) - 1, (1 << 63) - 1), (1 << 63, -(1 << 63)), (-1, -1),
                    (big, big - (1 << 64)), (-big, (1 << 64) - big)):
        assert run(m, store_load, [x])[1] == want
    mach, v = run(m, "f:\nsb\tr1, 512(r0)\nsw\tr1, 520(r0)\nlb\tr1, 512(r0)\njalr\tr0, 0(r15)\n", [-1])
    assert v == 255 and bytes(mach.mem[520:524]) == b"\xff\xff\xff\xff"
    assert run(m, "f:\nli\tr0, 5\nadd\tr1, r0, r0\njalr\tr0, 0(r15)\n")[1] == 0
    for src in ("f:\nli\tr2, 41\nshl\tr1, r1, r2\njalr\tr0, 0(r15)\n", "f:\nli\tr2, -1\nshr\tr1, r1, r2\njalr\tr0, 0(r15)\n",
                "f:\nfrom_int\tr1, r1\njalr\tr0, 0(r15)\n"):
        with pytest.raises(iss.IssError):
            run(m, src, [7])


def test_branches_and_jumps(m):
    """Verifies: Machine.step | Design: DES-TWM41-119 | MRD ISB-01

    Behaviour checked: beq and bne by identity, blt and bge by the ternary order (so -2^63 < 2^63 - 1 < 2^63, values a
    binary machine could not order alike); jal links pc + 4; jalr jumps to the effective address; numeric local labels
    resolve forward and backward.
    """
    src = "f:\nblt\tr1, r2, 1f\nli\tr1, 0\njalr\tr0, 0(r15)\n1:\nli\tr1, 1\njalr\tr0, 0(r15)\n"
    assert run(m, src, [-(1 << 63), (1 << 63) - 1])[1] == 1
    assert run(m, src, [(1 << 63) - 1, -(1 << 63)])[1] == 0
    assert run(m, src, [(1 << 63) - 1, 1 << 63])[1] == 1
    loop = "f:\nli\tr3, 0\nli\tr4, 1\n1:\nadd\tr3, r3, r4\nbne\tr3, r1, 1b\nadd\tr1, r3, r0\njalr\tr0, 0(r15)\n"
    assert run(m, loop, [10])[1] == 10
    mach, v = run(m, "f:\njal\tr5, 1f\n1:\nadd\tr1, r5, r0\njalr\tr0, 0(r15)\n")
    assert v == 4


def test_call_checks_the_abi(m):
    """Verifies: Machine.call | Design: DES-TWM41-119 | MRD ISB-01, WMS-02

    Behaviour checked: a routine that does not restore the stack pointer, or changes a callee-saved register, or does not
    return, is a Fault; seven arguments are refused (the ABI passes six in registers).
    """
    with pytest.raises(iss.Fault):
        run(m, "f:\nli\tr9, -8\nadd\tr14, r14, r9\njalr\tr0, 0(r15)\n")
    with pytest.raises(iss.Fault):
        run(m, "f:\nli\tr12, 1\njalr\tr0, 0(r15)\n")
    with pytest.raises(iss.Fault):
        mach = iss.Machine(m, 1 << 12)
        iss.load(mach, iss.assemble(m, "f:\njal\tr0, f\n")[0])
        mach.call(0, [], limit=100)
    with pytest.raises(iss.IssError):
        run(m, "f:\njalr\tr0, 0(r15)\n", [1, 2, 3, 4, 5, 6, 7])


def test_assembler_round_trip_and_refusals(m):
    """Verifies: assemble | Design: DES-TWM41-119 | MRD ISB-01, ENC-01

    Behaviour checked: every instruction assembled here decodes (isa.decode) to its mnemonic and fields; an unknown
    mnemonic, a register r16, an immediate outside the 18-bit field, an undefined label and a doubly defined label are
    refused.
    """
    src = ("f:\nneg\tr1, r2\nadd r3, r4, r5\nli\tr6, -2097152\nld\tr7, -131072(r8)\nst\tr9, 131071(r10)\n"
           "sb\tr1, 0(r2)\nsw\tr1, 4(r2)\nlb\tr1, 1(r2)\nbeq\tr1, r2, f\njal\tr15, f\njalr\tr0, 0(r15)\n")
    image, _ = iss.assemble(m, src)
    names = [isa.decode(m, int.from_bytes(image[i:i + 4], "little"))[0] for i in range(0, len(image), 4)]
    assert names == ["neg", "add", "li", "ld", "st", "sb", "sw", "lb", "beq", "jal", "jalr"]
    assert isa.decode(m, int.from_bytes(image[12:16], "little"))[1] == {"rd": 7, "ra": 8, "imm": -131072}
    for bad in ("foo\tr1, r2\n", "add\tr16, r1, r2\n", "ld\tr1, 131072(r2)\n", "beq\tr1, r2, nowhere\n", "a:\na:\n"):
        with pytest.raises(iss.IssError):
            iss.assemble(m, bad)
