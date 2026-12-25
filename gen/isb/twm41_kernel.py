# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the arithmetic kernel of the twm41 compiler (design G.3b; docs/build/07_PILLAR1_BALANCED_TERNARY.md
section 4): the instruction sequences that give 64-bit two's complement addition, subtraction, negation, unsigned
branches and multiplication on a machine whose registers hold 41 balanced trits. One text per operation, written once
here, is both (a) the output template of the GCC pattern (gen/isb/gcc/gen_gcc_port.py reads it from this file) and
(b) the routine run by the instruction-set simulator (gen/isb/iss.py) in tests/isb/test_twm41_kernel.py, which compares
every result with Python's integers modulo 2^64 and with the reference functions of gen/isb/exact.py. What is proved is
therefore the text the assembler will read.

The invariant that makes this enough (R-CANON, 05_DESIGN_TWM41_COMPILER.md): every value a compiled program holds in
a register is canonical, an integer in [-2^63, 2^63). Then a C operation's result is canonical again (each sequence
below returns a canonical value; proved), equality is identity of host bits (the pair encoding is a bijection), signed
order is the ternary machine's own order, and memory holds the 64-bit pattern of the value (the translator).

Why the native add is not enough: M = (3^41 - 1) / 2 = 18236498188585393201 is LESS than 2^64 = 18446744073709551616,
so a + b of two canonical values (up to 2^64 - 2) can leave the register's range and wrap modulo 3^41, which loses
what the wrap modulo 2^64 needs (finding F-28, defect D-029). The kernel never forms a value outside [-2^63, 2^63):
operands of different signs are added natively (the sum is canonical); operands of the same sign are first moved
by K = -2^63, which puts the partial sum in range, and moved back by the sign of the partial sum. K is a canonical
value (INT64_MIN), so the compiler may hold it in a register, share it and hoist it like any other constant.

Operand names in the texts: {d} result, {a} {b} operands, {k} a register holding K, {t} a scratch register distinct
from {a}, {b} and {k}; {L} a branch target. Labels are numeric local labels (GNU as: "1:" defined, "1f" the next one).

What must not go in it: anything that depends on GCC's internals (the patterns live in gen_gcc_port.py) and any
operation not proved by the paired test.

FILL-IN (a small model can do these, one at a time):
  F1  a cheaper multiplication when one operand is a small constant (|c| < 2^21, the li range): a * c is exact
      natively when |a| * |c| <= M fails only for large a; split a by the translator into a high and a low half
      (store, then lb of the bytes) and multiply each. Read mul_text below and exact.mul. Done when a test
      test_twm41_kernel.py::test_mul_small_constant passes at the axis points.
  F2  the bitwise kernel (and, or, xor) in assembly by the nibble tables of exact.bit_and (DES-TWM41-113), to
      replace the C loops of lib1funcs for speed. Done when its paired test passes on the simulator.
Architecture and design: DES-TWM41-120 to DES-TWM41-124.
"""
from __future__ import annotations

K_VALUE = -(1 << 63)          # the bias: INT64_MIN, a canonical value
LI_MIN = -(1 << 21)           # the most negative li immediate of the family's J format (22-bit signed)


def materialise_k(k: str, t: str) -> list:
    """→ the instructions that put K = -2^63 into register k, using t: (-2^21)^3 = -2^63, every step exact

    Errors and invariants: the intermediate 2^42 and the result are canonical; k and t must differ
    Why a function of its own: the simulator's routines need K; the compiler builds it by its own large-constant path
    Traces: MRD D16 | Design: DES-TWM41-120
    Tested by: tests/isb/test_twm41_kernel.py::test_materialise_k
    """
    if k == t:
        raise ValueError("materialise_k needs two different registers")
    return ["li\t%s, %d" % (t, LI_MIN), "mul\t%s, %s, %s" % (k, t, t), "mul\t%s, %s, %s" % (k, k, t)]


# the canonical addition: d = a + b modulo 2^64, as a canonical value
ADD = """\
bge	{a}, r0, 1f
blt	{b}, r0, 2f
add	{d}, {a}, {b}
jal	r0, 4f
1:
bge	{b}, r0, 3f
add	{d}, {a}, {b}
jal	r0, 4f
2:
sub	{t}, {a}, {k}
jal	r0, 5f
3:
add	{t}, {a}, {k}
5:
add	{t}, {t}, {b}
bge	{t}, r0, 6f
sub	{d}, {t}, {k}
jal	r0, 4f
6:
add	{d}, {t}, {k}
4:"""
# Why it is right (proved by test_twm41_kernel.py over the axis points and seeded random pairs):
#  signs differ: |a + b| < 2^63, the native sum is exact and canonical.
#  a, b < 0: t = (a + 2^63) + b lies in [-2^63, 2^63 - 2]; the true sum is t - 2^63; if t >= 0 it is canonical
#            (d = t + K), else it is below -2^63 and wraps to t - 2^63 + 2^64 = t + 2^63 (d = t - K).
#  a, b >= 0: t = (a - 2^63) + b lies in [-2^63, 2^63 - 2]; the true sum is t + 2^63; if t < 0 it is canonical
#            (d = t - K), else it is at least 2^63 and wraps to t + 2^63 - 2^64 = t - 2^63 (d = t + K).
# Registers: t is written before b is read, so t is an early-clobbered scratch; d is written only by the last
# instruction of each path, after a and b are read, so d may be the same register as a, b or t.

# the canonical subtraction: d = a - b modulo 2^64
SUB = """\
bge	{a}, r0, 1f
bge	{b}, r0, 2f
sub	{d}, {a}, {b}
jal	r0, 4f
1:
blt	{b}, r0, 3f
sub	{d}, {a}, {b}
jal	r0, 4f
2:
sub	{t}, {a}, {k}
jal	r0, 5f
3:
add	{t}, {a}, {k}
5:
sub	{t}, {t}, {b}
bge	{t}, r0, 6f
sub	{d}, {t}, {k}
jal	r0, 4f
6:
add	{d}, {t}, {k}
4:"""
# signs equal: |a - b| < 2^63, exact. a < 0 <= b: t = (a + 2^63) - b in [-2^63 + 1, 2^63 - 1], true difference
# t - 2^63, fixed as for ADD. b < 0 <= a: t = (a - 2^63) - b in the same range, true difference t + 2^63.

# the canonical negation: d = -a modulo 2^64 (only -2^63 has no canonical opposite: it is its own)
NEG = """\
beq	{a}, {k}, 1f
neg	{d}, {a}
jal	r0, 2f
1:
add	{d}, {a}, r0
2:"""

# unsigned branches on canonical values: a pattern at or above 2^63 is a negative value, so when the signs differ
# the negative operand is the larger pattern; when they agree the signed order is the unsigned order
LTU = """\
bge	{a}, r0, 1f
blt	{b}, r0, 2f
jal	r0, 3f
1:
blt	{b}, r0, {L}
2:
blt	{a}, {b}, {L}
3:"""

GEU = """\
bge	{a}, r0, 1f
blt	{b}, r0, 2f
jal	r0, {L}
1:
blt	{b}, r0, 3f
2:
bge	{a}, {b}, {L}
3:"""


def text(template: str, **regs) -> list:
    """a kernel template and its registers → its instruction lines (the GCC template uses %0 ... as the registers)

    Errors and invariants: refuses a template whose placeholders are not all given, and the aliasing the template
    forbids: t equal to a, b or k
    Why a function of its own: one substitution, used by the simulator's tests and by the GCC generator alike
    Traces: MRD D16 | Design: DES-TWM41-121
    Tested by: tests/isb/test_twm41_kernel.py::test_text_refuses_bad_aliasing
    """
    t = regs.get("t")
    if t is not None and t in (regs.get("a"), regs.get("b"), regs.get("k")):
        raise ValueError("the scratch register %s must differ from a, b and k" % t)
    try:
        body = template.format(**regs)
    except KeyError as e:
        raise ValueError("register %s not given" % e) from None
    return body.splitlines()


def gcc_template(template: str, operands: dict) -> str:
    """a kernel template → a GCC output template: one string, instructions separated by a newline and a tab

    Errors and invariants: labels keep their numeric local form (GNU as resolves 1f to the next 1:, so several
    copies of a template in one function do not clash)
    Why a function of its own: the md file must carry exactly the proved text
    Traces: MRD D16, ISB-04 | Design: DES-TWM41-121
    Tested by: tests/isb/test_twm41_kernel.py::test_gcc_template_is_the_proved_text
    """
    lines = text(template, **operands)
    out = []
    for i, ln in enumerate(lines):
        # final.cc writes a tab before an insn's template, so the first instruction carries none
        out.append(ln if ln.endswith(":") or i == 0 else "\t" + ln)
    # GCC's output templates escape a literal tab as \t and a newline as \n inside the md string
    return "\\n".join(x.replace("\t", "\\t") for x in out)


def mul_text(entry: str = "__muldi3") -> list:
    """→ the leaf routine `entry` (r1 = a, r2 = b → r1 = a * b modulo 2^64, canonical), as instruction lines

    The method: the translator gives the 64-bit pattern of each operand (st) and its bytes (lb, unsigned). Column k
    of the product (k = 0 to 7, the columns that reach the low 64 bits) is carry + the sum of a_i * b_(k-i); each
    term is below 2^16, a column below 2^20, so every native operation is exact. The low byte of the column is
    written by sb (the value modulo 2^8); the carry, the column divided by 2^8, is read back through the translator
    (sw writes the column's four bytes; lb of bytes 1 and 2 gives it, since a column is below 2^24). The eight result
    bytes are loaded by ld, which gives the canonical value of the pattern. No value ever leaves [-2^63, 2^63).

    Errors and invariants: uses r1 to r9 and a 32-byte frame below r14, restored; r10 to r13 untouched (r10 is the
    thread pointer, r11 the assembler's temporary, r12 and r13 callee-saved); no branch, 205 instructions
    Why a function of its own: GCC calls it as the libcall of mult:DI (smul_optab), so lib1funcs carries this text
    Traces: MRD D16 | Design: DES-TWM41-122
    Tested by: tests/isb/test_twm41_kernel.py::test_mul_axis_points, tests/isb/test_twm41_kernel.py::test_mul_random
    """
    sp = "r14"
    L = ["%s:" % entry, "li\tr9, -32", "add\t%s, %s, r9" % (sp, sp),     # the frame: native add, exact on a stack address
         "st\tr1, 0(%s)" % sp, "st\tr2, 8(%s)" % sp,                     # the operands' patterns
         "li\tr6, 256", "li\tr8, 0"]                                      # 2^8; the carry
    for k in range(8):
        L.append("add\tr7, r8, r0")                                       # x = carry
        for i in range(k + 1):
            L += ["lb\tr3, %d(%s)" % (i, sp), "lb\tr4, %d(%s)" % (8 + k - i, sp),
                  "mul\tr5, r3, r4", "add\tr7, r7, r5"]                    # x += a_i * b_(k-i), each below 2^16
        L.append("sb\tr7, %d(%s)" % (16 + k, sp))                         # result byte k = x modulo 2^8
        if k < 7:
            L += ["sw\tr7, 24(%s)" % sp, "lb\tr3, 25(%s)" % sp, "lb\tr4, 26(%s)" % sp,
                  "mul\tr4, r4, r6", "add\tr8, r3, r4"]                    # carry = x div 2^8, read by the translator
    L += ["ld\tr1, 16(%s)" % sp, "li\tr9, 32", "add\t%s, %s, r9" % (sp, sp), "jalr\tr0, 0(r15)"]
    return L


# ---------------------------------------------------------------- sub-word moves (DES-TWM41-124; finding F-29, question Q-034)
# The family has ld, st (8 bytes), sw (4-byte store), sb (byte store) and lb (byte load, unsigned) and no 16- or 32-bit
# load and no 16-bit store. A C compiler moves int and short; these sequences give them with the existing instructions.
# r11 (the assembler's temporary, fixed) and, for the half store only, r9 (fixed on twm41 by the port for this) are the
# scratch registers; neither is ever allocated by GCC. Q-034 asks the author to append sized accesses to the family,
# which would replace every sequence below by one instruction.

TRITS = 41


def balanced(v: int, trits: int = TRITS) -> int:
    """v modulo 3^trits as the register value in the balanced range"""
    mod = 3 ** trits
    return (v + (mod - 1) // 2) % mod - (mod - 1) // 2


INV256 = balanced(pow(256, -1, 3 ** TRITS))   # 256 * INV256 = 1 modulo 3^41: exact division by 256 by one multiplication


def materialise(value: int, dst: str, tmp: str, trits: int = TRITS) -> list:
    """→ instructions putting any register value into dst (tmp a scratch): Horner in base 2^20 with balanced digits,
    so every intermediate is at most |value| in magnitude and every native operation is exact

    Errors and invariants: refuses a value outside the register's range and dst equal to tmp
    Why a function of its own: constants that are not 64-bit values (INV256) cannot come from ld, which yields
    only canonical values; they are built by arithmetic
    Traces: MRD D16 | Design: DES-TWM41-124
    Tested by: tests/isb/test_twm41_kernel.py::test_materialise_any_value
    """
    big = (3 ** trits - 1) // 2
    if not -big <= value <= big or dst == tmp:
        raise ValueError("cannot materialise %d into %s with %s" % (value, dst, tmp))
    base, digits, v = 1 << 20, [], value
    while True:
        d = (v + base // 2) % base - base // 2      # balanced digit in [-2^19, 2^19)
        digits.append(d)
        v = (v - d) // base
        if v == 0:
            break
    out = ["li\t%s, %d" % (dst, digits[-1])]
    for d in reversed(digits[:-1]):
        out += ["li\t%s, %d" % (tmp, base), "mul\t%s, %s, %s" % (dst, dst, tmp), "li\t%s, %d" % (tmp, d), "add\t%s, %s, %s" % (dst, dst, tmp)]
    return out


def mem(off: int, base: str) -> str:
    return "%d(%s)" % (off, base)


def si_load(d: str, off: int, base: str) -> list:
    """→ d = the 32-bit word at off(base), zero-extended (four lb, assembled with exact small arithmetic)

    Errors and invariants: d must differ from base (the first lb writes d before the others read base): the md
    alternative is early-clobbered; r11 is the scratch
    Traces: MRD D16 | Design: DES-TWM41-124
    Tested by: tests/isb/test_twm41_kernel.py::test_subword_moves
    """
    if d == base:
        raise ValueError("si_load: the result register must differ from the base register")
    out = ["lb\t%s, %s" % (d, mem(off + 3, base))]
    for k in (2, 1, 0):
        out += ["li\tr11, 256", "mul\t%s, %s, r11" % (d, d), "lb\tr11, %s" % mem(off + k, base), "add\t%s, %s, r11" % (d, d)]
    return out


def hi_load(d: str, off: int, base: str) -> list:
    """→ d = the 16-bit halfword at off(base), zero-extended (two lb)

    Traces: MRD D16 | Design: DES-TWM41-124
    Tested by: tests/isb/test_twm41_kernel.py::test_subword_moves
    """
    if d == base:
        raise ValueError("hi_load: the result register must differ from the base register")
    return ["lb\t%s, %s" % (d, mem(off + 1, base)), "li\tr11, 256", "mul\t%s, %s, r11" % (d, d),
            "lb\tr11, %s" % mem(off, base), "add\t%s, %s, r11" % (d, d)]


def hi_store(s: str, off: int, base: str) -> list:
    """→ the two bytes of s (modulo 2^16) written at off(base), and no other byte touched

    The low byte by sb (the value modulo 2^8). The high byte is floor(s / 2^8) modulo 2^8: s - lo (lo read back from
    the byte just written) is a multiple of 256 and exact in the register, and multiplying it by INV256 = 256^-1
    modulo 3^41 gives, after the machine's wrap modulo 3^41, the quotient itself, because the quotient is far inside
    the balanced range. sb then writes it modulo 2^8. No read-modify-write of neighbouring bytes (C11 requires that
    adjacent objects can be written by different threads).

    Errors and invariants: s and base must not be r9 or r11; s is not changed
    Traces: MRD D16 | Design: DES-TWM41-124
    Tested by: tests/isb/test_twm41_kernel.py::test_subword_moves
    """
    if {s, base} & {"r9", "r11"}:
        raise ValueError("hi_store: r9 and r11 are the sequence's own scratch registers")
    return (materialise(INV256, "r9", "r11") +
            ["sb\t%s, %s" % (s, mem(off, base)), "lb\tr11, %s" % mem(off, base), "sub\tr11, %s, r11" % s,
             "mul\tr11, r11, r9", "sb\tr11, %s" % mem(off + 1, base)])


def si_const(d: str, v: int) -> list:
    """→ d = v for a 32-bit constant outside li's range: v = hi * 2^11 + lo, lo in [0, 2^11), hi in li's range

    Traces: MRD D16 | Design: DES-TWM41-124
    Tested by: tests/isb/test_twm41_kernel.py::test_subword_moves
    """
    if not -(1 << 31) <= v < 1 << 32:
        raise ValueError("si_const: %d is not a 32-bit constant" % v)
    return si_const_template(d, str(v >> 11), str(v & 2047))


def si_const_template(d: str, hi: str, lo: str) -> list:
    """→ the lines of si_const with the two pieces as given tokens (numbers here, %2 and %3 in the md template), so
    the port carries the very text the test runs

    Traces: MRD D16 | Design: DES-TWM41-124
    Tested by: tests/isb/test_twm41_kernel.py::test_subword_moves
    """
    return ["li\t%s, %s" % (d, hi), "li\tr11, 2048", "mul\t%s, %s, r11" % (d, d), "li\tr11, %s" % lo, "add\t%s, %s, r11" % (d, d)]
