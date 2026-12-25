# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the reference functions of exact arithmetic on a balanced-ternary machine whose memory word is
binary (design Part G.3a; the author's answer to from_ac/Q-016): the pattern encoding, addition, subtraction and
multiplication of memory-word values, and WRAP as a typed conversion. For twm41 the register has 41 trits and the
memory word 64 bits; both numbers come from the instance's model (C-DATA), none is written here.

The functions compute only with operations a register can do: every intermediate value is checked to lie in the
register's range [-M, M], M = (3^T - 1) / 2, and an operation that would leave it raises NativeOverflow. So a result
that agrees with unbounded integers has been reached without ever needing more than T trits, except where a function
says it reads the native addition's wrapped result together with its carry.

What goes in it: the model (its constants and preconditions) and the reference functions. What must not: any
generator of C, RTL or emulator code; those consumers are derived from these functions and checked against them.

Why this resolution: the semantics are stated once, executably, below every implementation (compiler helpers,
emulator, RTL), which may choose a wider temporary, a carry or helper calls so long as they give these results.
Architecture and design: Part G.3a; DES-TWM41-106 to DES-TWM41-110.
"""
from __future__ import annotations


class ExactError(ValueError):
    """A model whose preconditions do not hold, or a conversion that is not defined."""


class NativeOverflow(ArithmeticError):
    """An intermediate value left the register's range: the reference function would not be exact on the machine."""


class Model:
    """the instance's representation and memory width → the constants and the checked native operations

    Generic in the radix (DES-REPR-111; the author's direction of 17 November 2026): the register holds a word of any
    representation (gen/isb/representation.py) whose range [vmin, vmax] has r^T values; the memory word has k bits.
    For twm41, r = 3, T = 41, balanced: [vmin, vmax] = [-M, M], M = (3^41 - 1) / 2, as before.
    Errors and invariants: needs r^T > 2^k (every k-bit pattern has a codeword), arithmetic modulo r^T (not a
    truncating representation), and [-2^(k-1), 2^(k-1)] inside the range (every signed k-bit value, and the constant
    2^(k-1), is a register value); refuses a model without them
    Why a function of its own: the preconditions are checked once, where the constants are made
    Traces: MRD REP-01, REP-02, D16 | Design: DES-TWM41-106, DES-REPR-111
    Tested by: tests/isb/test_exact.py::test_model_of_twm41, tests/isb/test_exact.py::test_model_preconditions, tests/isb/test_exact_radix.py::test_model_of_any_radix
    """

    def __init__(self, trits: int, bits: int, rep=None):
        if trits < 1 or bits < 2:
            raise ExactError("a model needs at least 1 digit and 2 bits, not %d and %d" % (trits, bits))
        if rep is None:
            rep = _rep_module().Representation(3, trits, -1, "positional")
        if rep.digits != trits:
            raise ExactError("the representation has %d digits, not %d" % (rep.digits, trits))
        if rep.overflow != "modular":
            raise ExactError("%s truncates; exact arithmetic needs a modular register" % rep.describe())
        self.rep = rep
        self.radix = rep.radix
        self.trits, self.bits = trits, bits
        self.modulus = self.modulus3 = rep.modulus       # r^T (named modulus3 where r = 3 was assumed)
        self.vmin, self.vmax = rep.vmin, rep.vmax
        self.m = rep.vmax                                 # the largest register value (M for a balanced radix)
        self.half = 1 << (bits - 1)                        # 2^(k-1)
        self.smin, self.smax = -self.half, self.half - 1   # the signed k-bit range: the canonical register values
        if self.modulus <= 1 << bits:
            raise ExactError("%d digits of radix %d have fewer codewords than %d bits have patterns" % (trits, rep.radix, bits))
        if self.vmax < self.half or self.vmin > -self.half:
            raise ExactError("%d digits of radix %d cannot hold every signed %d-bit value and 2^%d"
                             % (trits, rep.radix, bits, bits - 1))
        self.d = self.modulus - (1 << bits)                # r^T - 2^k: what one wrap of the register differs from one binary wrap
        # D modulo 2^k as a signed k-bit value: always a register value, whatever r^T is
        self.d_signed = (self.d + self.half) % (1 << bits) - self.half
        self.native_ops = 0

    @classmethod
    def of(cls, m: dict) -> "Model":
        """an instance model (isa.derive) → its exact-arithmetic model: the representation from the instance (any
        radix), bits from C-DATA

        Errors and invariants: refuses an instance whose register cannot carry its memory word (bwm: 2^64 codewords
        are not more than 2^64 patterns; a truncating representation)
        Why a function of its own: the widths are the instance's, never written in this file
        Traces: MRD REP-02, D16 | Design: DES-TWM41-106, DES-REPR-111
        Tested by: tests/isb/test_exact.py::test_model_of_twm41, tests/isb/test_exact_radix.py::test_model_of_any_radix
        """
        import isa
        rep = isa.representation_of(m)
        return cls(int(m["digits"]), int(m["data"]["memory_word_bits"]), rep)

    def reg(self, v: int) -> int:
        """v as a register value: itself when it lies in [vmin, vmax], NativeOverflow otherwise."""
        if isinstance(v, bool) or not isinstance(v, int):
            raise ExactError("%r is not an integer" % (v,))
        if not self.vmin <= v <= self.vmax:
            raise NativeOverflow("%d is outside the range of %d digits of radix %d" % (v, self.trits, self.radix))
        self.native_ops += 1
        return v

    def add_wrapped(self, a: int, b: int) -> tuple:
        """the machine's own addition of two register values: (r, c) with a + b = r + c * r^T, r a register value,
        c in {-1, 0, 1}. This is the one operation whose exact result may not fit; the carry keeps what is lost."""
        s = self.reg(a) + self.reg(b)
        c = 1 if s > self.vmax else -1 if s < self.vmin else 0
        return self.reg(s - c * self.modulus), c

    def add_mod(self, v: int, x: int) -> int:
        """a register value congruent to v + x modulo 2^k, for register values v and x whose magnitudes are at most
        2^(k-1) or of opposite signs: no intermediate leaves [-2^(k-1) .. 2^(k-1)] + [vmin, vmax] (the sum is formed
        with one 2^k taken off in two halves, since 2^(k-1) and -2^(k-1) are congruent modulo 2^k)."""
        v, x = self.reg(v), self.reg(x)
        if (v >= 0) != (x >= 0) or v == 0 or x == 0:
            return self.reg(v + x)
        h = self.half if v > 0 else -self.half
        w = self.reg(self.reg(v - h) + x)                  # v - h and x have opposite signs (or v - h is 0)
        return self.reg(w - self.half) if w >= 0 else self.reg(w + self.half)

    def fold(self, v: int) -> int:
        """a register value → the signed k-bit value congruent to it modulo 2^k, by steps of 2^(k-1) taken in pairs
        (2^k itself need not be a register value)"""
        v = self.reg(v)
        if self.vmax >= 1 << self.bits:
            # 2^k is a register value (a register much wider than the memory word: radix 2^70 of 2 digits): the
            # floor remainder by it is one register operation
            r = self.reg(v % self.reg(1 << self.bits))
            return self.reg(r - (1 << self.bits)) if r > self.smax else r
        while v > self.smax:            # here |v| < 2^k, so one pass of two half-steps suffices
            v = self.reg(self.reg(v - self.half) - self.half)
        while v < self.smin:
            v = self.reg(self.reg(v + self.half) + self.half)
        return v


def _rep_module():
    try:
        from . import representation
    except ImportError:
        import representation
    return representation


def to_pattern(md: Model, s: int) -> int:
    """a canonical register value (signed k-bit) → its k-bit pattern, s modulo 2^k

    Errors and invariants: refuses a value outside the signed k-bit range; with from_pattern a bijection between the
    2^k patterns and the canonical values, so every pattern is preserved and signedness stays a property of the
    operation, not of the register
    Why a function of its own: capacity (3^T > 2^k) and numerical range are different facts; this is the encoding
    Traces: MRD REP-01, D16 | Design: DES-TWM41-107
    Tested by: tests/isb/test_exact.py::test_pattern_encoding_is_a_bijection
    """
    if isinstance(s, bool) or not isinstance(s, int) or not md.smin <= s <= md.smax:
        raise ExactError("%r is not a signed %d-bit value" % (s, md.bits))
    return s % (1 << md.bits)


def from_pattern(md: Model, p: int) -> int:
    """a k-bit pattern → the canonical register value: p when below 2^(k-1), p - 2^k otherwise

    Errors and invariants: refuses a value that is not a k-bit pattern. An unsigned k-bit number at or above
    2^(k-1) is not a register value by magnitude when it exceeds M (for twm41, 2^64 - 1 > M): it lives in the
    register as its pattern's canonical value
    Why a function of its own: the other direction of DES-TWM41-107
    Traces: MRD REP-01, D16 | Design: DES-TWM41-107
    Tested by: tests/isb/test_exact.py::test_pattern_encoding_is_a_bijection
    """
    if isinstance(p, bool) or not isinstance(p, int) or not 0 <= p < 1 << md.bits:
        raise ExactError("%r is not a %d-bit pattern" % (p, md.bits))
    return md.reg(p if p < md.half else p - (1 << md.bits))


def wrap(md: Model, v: int, bits: int, signed: bool, carry: int = 0) -> int:
    """WRAP: the typed conversion of an exact value to a b-bit type → the register value of the result

    Source: the exact value v + carry * 3^T, where v is a register value and carry in {-1, 0, 1} is the carry of the
    native addition that produced v (0 for a value that was never wrapped). Destination: signed b bits,
    [-2^(b-1), 2^(b-1) - 1], for b from 1 to k; or unsigned b bits, [0, 2^b - 1], for b from 1 to k - 1. Unsigned k
    bits is not a range of register values (2^k - 1 > M): the k-bit pattern type is the signed destination, read
    through to_pattern. Rule: the result is congruent to the exact value modulo 2^b.
    Errors and invariants: refuses b outside those bounds and a carry outside {-1, 0, 1}. WRAP cannot recover a
    carry that was discarded: called with carry 0 on a value that did wrap, it converts the wrong number, which is
    why the carry is part of its source
    Why a function of its own: one definition of the reduction for the compiler, the emulator and the core
    Traces: MRD D16, REP-05 | Design: DES-TWM41-108
    Tested by: tests/isb/test_exact.py::test_wrap_width_axis, tests/isb/test_exact.py::test_wrap_value_points, tests/isb/test_exact.py::test_wrap_needs_the_carry
    """
    if isinstance(bits, bool) or not isinstance(bits, int) or not 1 <= bits <= (md.bits if signed else md.bits - 1):
        raise ExactError("WRAP to %s %r bits is not defined on a %d-bit memory word"
                         % ("signed" if signed else "unsigned", bits, md.bits))
    if carry not in (-1, 0, 1):
        raise ExactError("carry %r is not -1, 0 or 1" % (carry,))
    v = md.reg(v)
    if carry:
        # one wrap of the register happened: the exact value is v + carry * r^T, and r^T = 2^k + D, so modulo 2^k
        # (and so modulo 2^b) it is v + carry * D; D is taken as its signed k-bit residue, a register value
        v = md.add_mod(v, md.reg(carry * md.d_signed))
    if signed and bits == md.bits:
        # 2^k need not be a register value, so a binary wrap is taken as two steps of 2^(k-1), each of which is
        return md.fold(v)
    v = md.fold(v)
    span = 1 << bits                   # here 2^b <= 2^(k-1) <= M, so the floor modulus is a register value
    r = md.reg(v % span)
    if signed and r >= span >> 1:
        r = md.reg(r - span)
    return r


def add(md: Model, a: int, b: int) -> int:
    """the sum of two canonical values as a k-bit result: wrap of the exact a + b

    Errors and invariants: operands must be canonical (signed k-bit). The exact sum lies in [-2^k, 2^k - 2], which
    can exceed M, so it is never formed in a register: the native addition gives (r, c) and WRAP consumes both
    Why a function of its own: the case from_ac/Q-016 asked about
    Traces: MRD D16 | Design: DES-TWM41-109
    Tested by: tests/isb/test_exact.py::test_add_sub_extrema, tests/isb/test_exact.py::test_premature_reduction_is_wrong
    """
    for x in (a, b):
        to_pattern(md, x)
    r, c = md.add_wrapped(a, b)
    return wrap(md, r, md.bits, True, c)


def sub(md: Model, a: int, b: int) -> int:
    """the difference of two canonical values as a k-bit result

    Errors and invariants: as add; -b is a register value even for b = -2^(k-1), since M >= 2^(k-1), though it is not
    canonical, so the native addition is used directly
    Why a function of its own: negation of the least value is the extremum that separates it from add
    Traces: MRD D16 | Design: DES-TWM41-109
    Tested by: tests/isb/test_exact.py::test_add_sub_extrema
    """
    for x in (a, b):
        to_pattern(md, x)
    r, c = md.add_wrapped(a, md.reg(-b))
    return wrap(md, r, md.bits, True, c)


def _limbs(md: Model, s: int, limb_bits: int) -> list:
    """the k-bit pattern of canonical s as limbs of limb_bits, least significant first, by floor division of register
    values (the quotient of a negative value stays negative until the last limb, which takes the pattern's top)."""
    n = -(-md.bits // limb_bits)
    out, q = [], md.reg(s)
    for i in range(n):
        width = limb_bits if i < n - 1 else md.bits - limb_bits * (n - 1)
        out.append(md.reg(q % (1 << width)))
        q = md.reg(q >> width)        # floor division by 2^width
    return out


def _compose(md: Model, limbs: list, limb_bits: int) -> int:
    """limbs of one k-bit pattern → its canonical value, the top limb read as signed so that no partial value
    leaves the register's range."""
    n = len(limbs)
    top_width = md.bits - limb_bits * (n - 1)
    top = limbs[-1]
    v = md.reg(top - (1 << top_width) if top >= 1 << (top_width - 1) else top)
    for limb in reversed(limbs[:-1]):
        v = md.reg(md.reg(v * (1 << limb_bits)) + limb)
    return v


def default_limb_bits(md: Model) -> int:
    """the model → the limb width mul_full uses unless told otherwise: the widest L of at most 16 bits that divides k,
    leaves at least two limbs, and keeps every column sum a register value

    With n = k / L limbs, a column holds at most n limb products of (2^L - 1)^2 each plus the carry from the column
    below, so it stays below n * 2^(2L) (the carry never exceeds a column's total over 2^L). L at most k - 1 keeps
    the signed correction's borrow step (down to -2^L) inside the range, which reaches -2^(k-1). For twm41 (k = 64,
    M near 2^64) this is 16, the width the design names; a narrow register gets narrower limbs.
    Errors and invariants: refuses a model for which no width works (none is accepted by Model: L = 1 needs only
    n * 4 <= vmax + 1, and vmax >= 2^(k-1))
    Why a function of its own: the limb width is a property of the register, not a constant of the function
    (Mitra's finding R-07: the hard-coded 16 refused every word whose width 16 does not divide, and overflowed
    narrow registers)
    Traces: MRD D16 | Design: DES-TWM41-110, DES-REPR-111
    Tested by: tests/isb/test_exact_differential.py::test_every_operation_on_every_accepted_model
    """
    for L in range(min(16, md.bits - 1), 0, -1):
        if md.bits % L == 0 and (md.bits // L) << (2 * L) <= md.vmax + 1:
            return L
    raise ExactError("no limb width keeps the column sums of a %d-bit product inside the register" % md.bits)


def mul_full(md: Model, a: int, b: int, signed: bool = True, limb_bits: int = None) -> tuple:
    """the full product of two k-bit values → (high, low), two canonical values holding the 2k-bit result's patterns

    The exact product needs up to 2k bits (126 or more for k = 64), far beyond T trits, so it is a multiword result:
    the operands' patterns are split into limbs, the limb products are summed by columns with carries (each column
    stays below 2^(2L) * columns, a register value for the width default_limb_bits chooses), and the 2k-bit pattern
    is returned in two registers. `signed` says how the operands' patterns are read (two's complement or unsigned);
    the low word is the same for both.
    Errors and invariants: operands canonical; 2 * limb_bits plus the bits of the column count must fit the register,
    which NativeOverflow enforces for a width given explicitly
    Why a function of its own: the addition's answer does not cover multiplication (the author's answer, point 6)
    Traces: MRD D16 | Design: DES-TWM41-110
    Tested by: tests/isb/test_exact.py::test_mul_extrema, tests/isb/test_exact_differential.py::test_every_operation_on_every_accepted_model
    """
    if limb_bits is None:
        limb_bits = default_limb_bits(md)
    if md.bits % limb_bits:
        raise ExactError("limb_bits %d must divide the %d-bit memory word" % (limb_bits, md.bits))
    x, y = _limbs(md, a, limb_bits), _limbs(md, b, limb_bits)
    n = len(x)
    # schoolbook product of the two patterns: column c collects x[i] * y[c - i]; each column and its carry is a
    # register value; out[] holds the 2k-bit unsigned product, limb by limb
    out, carry = [], 0
    for c in range(2 * n):
        total = md.reg(carry)
        for i in range(max(0, c - n + 1), min(n, c + 1)):
            total = md.reg(total + md.reg(x[i] * y[c - i]))
        out.append(md.reg(total % (1 << limb_bits)))
        carry = md.reg(total >> limb_bits)
    # the 2k-bit unsigned pattern product is out[]; for signed operands subtract b * 2^k when a < 0 and a * 2^k when b < 0
    per = n
    low = _compose(md, out[:per], limb_bits)
    high_limbs = out[per:2 * per]
    if signed:
        for neg, other in ((a < 0, y), (b < 0, x)):
            if neg:
                borrow = 0
                for i in range(per):
                    t = md.reg(md.reg(high_limbs[i] - other[i]) - borrow)
                    borrow = 1 if t < 0 else 0
                    high_limbs[i] = md.reg(t % (1 << limb_bits))
    return _compose(md, high_limbs, limb_bits), low


def mul(md: Model, a: int, b: int) -> int:
    """the product of two canonical values as a k-bit result: the low word of the full product

    Errors and invariants: congruent to a * b modulo 2^k for signed and unsigned readings alike
    Why a function of its own: the modular product and the full product are specified separately
    Traces: MRD D16 | Design: DES-TWM41-110
    Tested by: tests/isb/test_exact.py::test_mul_extrema
    """
    return mul_full(md, a, b)[1]

import sys as _sys; _sys.modules.setdefault('exact', _sys.modules[__name__]); _sys.modules.setdefault('gen.isb.exact', _sys.modules[__name__])


# ---------------------------------------------------------------- Part G.3b: the operations the compiler needs (DES-TWM41-111 to 118)
# The register invariant (R-CANON, docs/build/05_DESIGN_TWM41_COMPILER.md): every value a compiled program holds in a
# register is canonical. Every function below takes canonical operands and returns canonical results, so that the
# invariant is kept by construction. Nothing below forms a value outside [-M, M]: the pattern of a canonical value is
# read through the memory translator (store, then sized loads), modelled by store_load_limbs, never as a number.


def carry_from_signs(md: Model, a: int, b: int, r: int) -> int:
    """the operands and the native sum's result → the carry of the native addition, by comparing r with a

    Errors and invariants: for a, b in [vmin, vmax] the exact sum s = a + b wraps at most once, since
    vmax - vmin = r^T - 1. If b > 0 then s > a, no downward wrap is possible, an upward wrap is exactly s > vmax and
    leaves r = s - r^T < a (b < r^T), while without one r = s > a: so c = +1 exactly when b > 0 and r < a.
    Symmetrically c = -1 exactly when b < 0 and r > a; with b = 0 nothing wraps. This holds for every range that
    contains 0. The earlier rule from the signs alone (c = +1 when a, b > 0 and r < 0) holds only for a range
    symmetric about 0 with an odd modulus, such as twm41's [-M, M]: an offset alphabet skewed upward can leave a
    positive r after an upward wrap (wr6o11, [-2, 3]), and an even modulus can leave r = 0 (radix 2, and radix 4
    with [-2, 1]). The compiler's helper still needs no wider temporary: one comparison of register values.
    Why a function of its own: G.3a point 3 named the rule; this is its one statement, tested against add_wrapped
    Traces: MRD D16 | Design: DES-TWM41-111
    Tested by: tests/isb/test_exact.py::test_carry_from_signs_equals_native_carry, tests/isb/test_exact_differential.py::test_every_operation_on_every_accepted_model
    """
    for x in (a, b, r):
        md.reg(x)
    if b > 0 and r < a:
        return 1
    if b < 0 and r > a:
        return -1
    return 0


def add_by_signs(md: Model, a: int, b: int) -> int:
    """the sum of two canonical values as the compiler computes it: the native addition, the carry from the signs,
    WRAP. Equal to add() for every pair of canonical values.

    Errors and invariants: operands canonical
    Why a function of its own: the shape of __twm_add_s64 (the helper that replaces __twm_wrap_s64, which took no
    carry: finding F-28, defect D-029)
    Traces: MRD D16 | Design: DES-TWM41-111
    Tested by: tests/isb/test_exact.py::test_add_by_signs_equals_add
    """
    for x in (a, b):
        to_pattern(md, x)
    r, _ = md.add_wrapped(a, b)
    return wrap(md, r, md.bits, True, carry_from_signs(md, a, b, r))


def neg(md: Model, a: int) -> int:
    """the negation of a canonical value as a k-bit result: -2^(k-1) stays itself (mod 2^k)

    Errors and invariants: operand canonical; -a is a register value (M >= 2^(k-1)), then WRAP
    Traces: MRD D16 | Design: DES-TWM41-111
    Tested by: tests/isb/test_exact.py::test_neg_extrema
    """
    to_pattern(md, a)
    return wrap(md, md.reg(-a), md.bits, True)


def store_load_limbs(md: Model, s: int, limb_bits: int) -> list:
    """a canonical value → the limbs of its k-bit pattern, least significant first, as the memory translator gives
    them: a store writes the pattern (DES-TWM41-102), and sized zero-extending loads read limb_bits at a time

    Errors and invariants: limb_bits must divide k and be a sized access the instance has (8, 16, 32 for twm41's
    accesses; checked by the consumer against C-DATA, not here); every limb is a small canonical value. This models
    hardware, not register arithmetic: no register operation of the machine is used, which is the point
    Why a function of its own: the one pattern reader of the compiler; without sized loads the fallback is the
    compare-and-subtract long division (DES-TWM41-112, the slow path), which _limbs models
    Traces: MRD REP-05, D16 | Design: DES-TWM41-112
    Tested by: tests/isb/test_exact.py::test_store_load_limbs_equals_pattern
    """
    if md.bits % limb_bits:
        raise ExactError("limb_bits %d must divide the %d-bit memory word" % (limb_bits, md.bits))
    p = to_pattern(md, s)
    mask = (1 << limb_bits) - 1
    return [md.reg((p >> (i * limb_bits)) & mask) for i in range(md.bits // limb_bits)]


def compose(md: Model, limbs: list, limb_bits: int) -> int:
    """limbs of one k-bit pattern → its canonical value, by multiplications and additions of register values only
    (the top limb read as signed first, so no partial value leaves the range)

    Traces: MRD D16 | Design: DES-TWM41-112
    Tested by: tests/isb/test_exact.py::test_store_load_limbs_equals_pattern
    """
    return _compose(md, [md.reg(x) for x in limbs], limb_bits)


_NIBBLE_AND = [[i & j for j in range(16)] for i in range(16)]
_NIBBLE_OR = [[i | j for j in range(16)] for i in range(16)]
_NIBBLE_XOR = [[i ^ j for j in range(16)] for i in range(16)]
_BYTE_SPLIT = [(x >> 4, x & 15) for x in range(256)]   # a byte → (high nibble, low nibble), one table of 256 pairs


def _bytes_fit(md: Model) -> bool:
    """whether a zero-extending byte load's result (0 .. 255) is a register value: true for every carried instance;
    false only for a register narrower than that (k = 8 with a range such as [-468, 156]), where the byte path
    cannot be taken and the nibble limbs of the slow path (_limbs, floor division of register values) are used"""
    return md.vmax >= 255


def _bitwise(md: Model, a: int, b: int, table: list) -> int:
    """a bitwise operation on two canonical values through byte limbs and the nibble tables: no bit operation of
    the machine is used, only loads, table reads, multiplications by 16 and additions. On a register that cannot
    hold a byte (see _bytes_fit) the operands are split into nibbles by floor division instead."""
    if not _bytes_fit(md):
        out = [md.reg(table[x][y]) for x, y in zip(_limbs(md, a, 4), _limbs(md, b, 4))]
        return compose(md, out, 4)
    out = []
    for x, y in zip(store_load_limbs(md, a, 8), store_load_limbs(md, b, 8)):
        xh, xl = _BYTE_SPLIT[x]
        yh, yl = _BYTE_SPLIT[y]
        out.append(md.reg(md.reg(table[xh][yh] * 16) + table[xl][yl]))
    return compose(md, out, 8)


def bit_and(md: Model, a: int, b: int) -> int:
    """a & b of the k-bit patterns, as a canonical value (DES-TWM41-113). Tested by: tests/isb/test_exact.py::test_bitwise_extrema"""
    return _bitwise(md, a, b, _NIBBLE_AND)


def bit_or(md: Model, a: int, b: int) -> int:
    """a | b of the k-bit patterns, as a canonical value (DES-TWM41-113). Tested by: tests/isb/test_exact.py::test_bitwise_extrema"""
    return _bitwise(md, a, b, _NIBBLE_OR)


def bit_xor(md: Model, a: int, b: int) -> int:
    """a ^ b of the k-bit patterns, as a canonical value (DES-TWM41-113). Tested by: tests/isb/test_exact.py::test_bitwise_extrema"""
    return _bitwise(md, a, b, _NIBBLE_XOR)


def bit_not(md: Model, a: int) -> int:
    """~a: -a - 1, a register value, then WRAP (no table needed) (DES-TWM41-113). Tested by: tests/isb/test_exact.py::test_bitwise_extrema"""
    to_pattern(md, a)
    return wrap(md, md.reg(md.reg(-a) - 1), md.bits, True)


def _bits(md: Model, a: int) -> list:
    """the k bits of a canonical value's pattern, least significant first, through byte limbs and a 256-entry table
    of bit lists (the compiler's slow path for shifts and division)."""
    w = 8 if _bytes_fit(md) else 4
    out = []
    for limb in (store_load_limbs(md, a, 8) if w == 8 else _limbs(md, a, 4)):
        out += [(limb >> i) & 1 for i in range(w)]
    return out


def _from_bits(md: Model, bits: list) -> int:
    w = 8 if _bytes_fit(md) else 4
    limbs = [md.reg(sum(bits[w * i + j] << j for j in range(w))) for i in range(md.bits // w)]
    return compose(md, limbs, w)


def _shift_count(md: Model, n: int) -> int:
    if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < md.bits:
        raise ExactError("a shift by %r is not defined on a %d-bit word (C leaves it undefined; the compiler refuses it)" % (n, md.bits))
    return n


def shl(md: Model, a: int, n: int) -> int:
    """a << n as a k-bit result: the product of a by the canonical value of the pattern 2^n (the low word of mul_full)

    Errors and invariants: n in [0, k); 2^(k-1) is the pattern of -2^(k-1), so the multiplier is always canonical
    Traces: MRD D16 | Design: DES-TWM41-114
    Tested by: tests/isb/test_exact.py::test_shift_extrema
    """
    to_pattern(md, a)
    return mul(md, a, from_pattern(md, 1 << _shift_count(md, n)))


def lshr(md: Model, a: int, n: int) -> int:
    """a >> n of the pattern, zero-filled (C's unsigned right shift), through the bits (DES-TWM41-114).
    Tested by: tests/isb/test_exact.py::test_shift_extrema"""
    n = _shift_count(md, n)
    bits = _bits(md, a)
    return _from_bits(md, bits[n:] + [0] * n)


def ashr(md: Model, a: int, n: int) -> int:
    """a >> n of the signed value, sign-filled (floor division by 2^n), through the bits (DES-TWM41-114).
    Tested by: tests/isb/test_exact.py::test_shift_extrema"""
    n = _shift_count(md, n)
    bits = _bits(md, a)
    return _from_bits(md, bits[n:] + [bits[-1]] * n)


def ucmp(md: Model, a: int, b: int) -> int:
    """the unsigned comparison of two patterns, on canonical values: -1, 0 or 1 (a <u b, equal, a >u b)

    Errors and invariants: a pattern at or above 2^(k-1) is a negative canonical value, so when the signs differ the
    negative operand is the larger pattern; when they agree the signed order is the unsigned order. No pattern is formed
    Traces: MRD D16 | Design: DES-TWM41-115
    Tested by: tests/isb/test_exact.py::test_ucmp_points
    """
    for x in (a, b):
        to_pattern(md, x)
    if (a < 0) != (b < 0):
        return 1 if a < 0 else -1
    return (a > b) - (a < b)


def udivmod(md: Model, a: int, b: int) -> tuple:
    """the unsigned quotient and remainder of two patterns → (q, r), canonical values, by restoring division over the
    dividend's bits with the primitives above (shl by one, ucmp, sub); the partial remainder never leaves the range
    because a remainder whose pattern is at or above 2^(k-1) is reduced before it is doubled

    Errors and invariants: refuses b = 0 (C leaves it undefined; the helper traps)
    Why a function of its own: the magnitudes 2^(k-1) and above are not register values, so the division is done
    on canonical values with the carry case handled by the sign test
    Traces: MRD D16 | Design: DES-TWM41-116
    Tested by: tests/isb/test_exact.py::test_udiv_points
    """
    for x in (a, b):
        to_pattern(md, x)
    if b == 0:
        raise ExactError("division by zero")
    q_bits, rem = [], 0
    for bit in reversed(_bits(md, a)):
        if rem < 0:                                   # the pattern of rem is at or above 2^(k-1): 2 rem + bit >= 2^k > b
            rem = sub(md, add_by_signs(md, shl(md, rem, 1), bit), b)
            q_bits.append(1)
            continue
        rem = add_by_signs(md, shl(md, rem, 1), bit)
        if ucmp(md, rem, b) >= 0:
            rem = sub(md, rem, b)
            q_bits.append(1)
        else:
            q_bits.append(0)
    return _from_bits(md, q_bits[::-1]), rem


def sdivmod(md: Model, a: int, b: int) -> tuple:
    """the signed quotient and remainder, truncated toward zero (C) → (q, r); -2^(k-1) / -1 gives -2^(k-1) and 0
    (the result modulo 2^k; C leaves it undefined)

    Errors and invariants: refuses b = 0; the magnitude of -2^(k-1) is its own pattern, so neg() serves
    Traces: MRD D16 | Design: DES-TWM41-116
    Tested by: tests/isb/test_exact.py::test_sdiv_points
    """
    for x in (a, b):
        to_pattern(md, x)
    if b == 0:
        raise ExactError("division by zero")
    ua = neg(md, a) if a < 0 else a
    ub = neg(md, b) if b < 0 else b
    q, _ = udivmod(md, ua, ub)
    if (a < 0) != (b < 0):
        q = neg(md, q)
    return q, sub(md, a, mul(md, q, b))


def extend(md: Model, v: int, bits: int, signed: bool) -> int:
    """a canonical value whose low `bits` are a b-bit field → the field as a canonical value, sign- or zero-extended:
    this is WRAP to b bits, which the memory translator gives for free as a sized load (lb, lbu, lh, lhu, lw, lwu)

    Traces: MRD D16 | Design: DES-TWM41-117
    Tested by: tests/isb/test_exact.py::test_extend_points
    """
    to_pattern(md, v)
    if not signed and bits == md.bits:
        return v
    return wrap(md, v, bits, signed)
