# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the representation of a machine's word, for ANY radix (contract C-REPR; MRD REP-01, REP-02, D18;
the author's answer to Q-016, point 9; design DES-REPR-101 to 108). A word is n digits of radix r; its meaning and its
storage are four independent parameters, never inferred from one another (Q-016 companion, section 8.2):

  radix            r >= 2                                   any integer: 2, 3, 7, 10, 2^70
  digits           n >= 1
  alphabet         the r consecutive integers [lo, lo + r - 1] each digit may hold, containing 0 (the family's
                   zero_word constraint: the all-zero word is zero); lo = 0 standard, lo = -(r-1)//2 balanced, any
                   other lo in [-(r-1), 0] allowed; or Class N6 (redundant balanced even radix): r >= 2 even,
                   alphabet_size = r + 1, digits in [-r//2, +r//2]
  interpretation   how digits make a signed value:
                     positional       V = sum d_i r^i over the alphabet (balanced ternary; balanced base 7; Class N6)
                     complement       digits 0..r-1, V in the range of radix complement (two's complement at r = 2;
                                      ten's complement at r = 10; at odd r the same symmetric range as balanced)
                     unsigned         digits 0..r-1, V = sum d_i r^i >= 0
                     sign_magnitude   digits 0..r-1 for |V|, a separate sign (packed decimal, NUM-01)
  storage          how a digit sits in host bits (REP-01: a storage choice, not part of the definition):
                     residue          each digit as its residue modulo alphabet_size, in b = ceil(log2 alphabet_size)
                                      bits, digit i at bits [b*i, b*i + b): codes alphabet_size .. 2^b - 1 are invalid.
                                      This one rule IS both carried encodings: at r = 2 two's complement ("twos"), at
                                      r = 3 the pair encoding ("pair": -1 -> 10, +1 -> 01, 0 -> 00, 11 invalid), and
                                      Class N6 (r + 1 codes)
                     packed:k         k digits per group, the group's residues as one base-alphabet_size integer in
                                      ceil(log2 alphabet_size^k) bits (five trits in a byte: AD-07)
                     sign_trailing    sign_magnitude only: a sign field of b bits below the digits (packed
                                      decimal's trailing sign; codes declared)

Arithmetic is integer arithmetic on the values with the overflow policy the interpretation implies: modular (the unique
value of the range congruent to the true result modulo r^n; for Class N6 redundant balanced even radix, the unique
canonical representative modulo r^n in [-r^n // 2, r^n // 2 - 1]) for positional, complement and unsigned; truncation of
the magnitude, sign kept, for sign_magnitude (NUM-01's decimal truncation). These are the reference semantics every
realisation (the C word library, QEMU, RTL, the compiler's kernel) must equal; repsynth/oracles_num/positional.py checks
them digit by digit, independently.

What goes in it: the definition, its validation, value <-> digits <-> pattern, the operations. What must not: any host
fact (limb width, placement on limbs: gen/isb/hostlayout.py), any generator.

FILL-IN (a small model can do these, one at a time; the design comes first for each):
  F2  weights that are not powers of r (Fibonacci, mixed radix; Q-016 section 8.4): a weight list replaces r^i.
"""
from __future__ import annotations

from dataclasses import dataclass, field

INTERPRETATIONS = ("positional", "complement", "unsigned", "sign_magnitude")


class ReprError(ValueError):
    """A representation this model refuses, or a value or pattern outside it; always named, never coerced."""


def _bits_for(count: int) -> int:
    """the bits that hold `count` distinct codes (0 .. count - 1)"""
    return max(1, (count - 1).bit_length())


@dataclass(frozen=True)
class Representation:
    """the four parameters of a word, validated, with every derived constant

    Errors and invariants: refuses r < 2, n < 1, an alphabet that is not r consecutive integers containing 0 (or
    r + 1 consecutive integers [-r//2, r//2] for even r >= 2 in Class N6 positional), an interpretation outside
    INTERPRETATIONS, complement/unsigned/sign_magnitude with an alphabet other than 0..r-1, a storage the
    interpretation has no meaning for; vmin <= 0 <= vmax always
    Why a function of its own: the one place a word's meaning is stated; every layer reads it
    Traces: MRD REP-01, REP-02, D18 | Design: DES-REPR-101, B-11 (Class N6)
    Tested by: tests/isb/test_representation.py::test_definition_refuses, tests/isb/test_representation.py::test_carried_encodings_are_residue, tests/isb/test_n6_normalisation.py
    """
    radix: int
    digits: int
    lo: int = 0
    interpretation: str = "complement"
    storage: str = "residue"
    sign_codes: tuple = ()              # sign_magnitude with sign_trailing: (code of +, code of -)
    name: str = field(default="", compare=False)
    alphabet_size: int = 0              # 0 defaults to radix; r + 1 for Class N6 (redundant balanced even radix)

    def __post_init__(self):
        r, n, lo = self.radix, self.digits, self.lo
        for v, what in ((r, "radix"), (n, "digits"), (lo, "alphabet's lowest digit"), (self.alphabet_size, "alphabet_size")):
            if isinstance(v, bool) or not isinstance(v, int):
                raise ReprError("%s: %s %r is not an integer" % (self.name or "representation", what, v))
        if r < 2:
            raise ReprError("radix %d: a radix is at least 2" % r)
        if n < 1:
            raise ReprError("%d digits: a word has at least one digit" % n)
        asize = r if self.alphabet_size == 0 else self.alphabet_size
        if self.alphabet_size == 0:
            object.__setattr__(self, "alphabet_size", r)
        if self.interpretation not in INTERPRETATIONS:
            raise ReprError("interpretation %r is not one of %s" % (self.interpretation, ", ".join(INTERPRETATIONS)))
        if asize == r:
            if not -(r - 1) <= lo <= 0:
                raise ReprError("alphabet [%d, %d] does not contain 0 (the all-zero word must be zero)" % (lo, lo + r - 1))
        elif asize == r + 1:
            if r % 2 != 0:
                raise ReprError("Class N6 redundant balanced alphabet (alphabet_size=%d) requires an even radix >= 2, not %d" % (asize, r))
            if lo != -(r // 2):
                raise ReprError("Class N6 for radix %d requires lo=%d, not %d" % (r, -(r // 2), lo))
            if self.interpretation != "positional":
                raise ReprError("Class N6 requires positional interpretation, not %r" % self.interpretation)
        else:
            raise ReprError("alphabet_size %d must equal radix %d (or %d for Class N6)" % (asize, r, r + 1))
        if self.interpretation != "positional" and lo != 0:
            raise ReprError("%s needs the standard alphabet 0..%d, not [%d, %d]" % (self.interpretation, r - 1, lo, lo + asize - 1))
        kind = self.storage.split(":")[0]
        if kind not in ("residue", "packed", "sign_trailing"):
            raise ReprError("storage %r is not residue, packed:k or sign_trailing" % self.storage)
        if kind == "packed":
            k = self.group
            if k < 1 or n % k:
                raise ReprError("packed:%d needs a group that divides the %d digits" % (k, n))
        if (kind == "sign_trailing") != (self.interpretation == "sign_magnitude"):
            raise ReprError("sign_trailing storage and the sign_magnitude interpretation go together")
        if kind == "sign_trailing":
            if len(self.sign_codes) != 2 or len(set(self.sign_codes)) != 2 or any(not r <= c < 1 << self.digit_bits for c in self.sign_codes):
                raise ReprError("sign_trailing needs two distinct sign codes outside the digit codes 0..%d" % (r - 1))

    @classmethod
    def n6(cls, radix: int, digits: int, storage: str = "residue", name: str = "") -> "Representation":
        """Construct a Class N6 (redundant balanced even radix) representation."""
        if isinstance(radix, bool) or not isinstance(radix, int) or radix < 2 or radix % 2 != 0:
            raise ReprError("Class N6 requires an even integer radix >= 2, not %r" % (radix,))
        return cls(radix, digits, -(radix // 2), "positional", storage, name=name or ("n6_r%d" % radix), alphabet_size=radix + 1)

    # ── derived constants ──────────────────────────────────────────────────────────────────────────────────────
    @property
    def is_redundant(self) -> bool:
        return self.alphabet_size > self.radix

    @property
    def is_n6(self) -> bool:
        return (
            self.alphabet_size == self.radix + 1
            and self.radix % 2 == 0
            and self.lo == -(self.radix // 2)
            and self.interpretation == "positional"
        )

    @property
    def hi(self) -> int:
        return self.lo + self.alphabet_size - 1

    @property
    def modulus(self) -> int:
        return self.radix ** self.digits

    @property
    def vmin(self) -> int:
        r, m = self.radix, self.modulus
        if self.interpretation == "positional":
            return self.lo * (m - 1) // (r - 1)
        if self.interpretation == "complement":
            return -(m // 2)
        if self.interpretation == "unsigned":
            return 0
        return -(m - 1)

    @property
    def vmax(self) -> int:
        r, m = self.radix, self.modulus
        if self.interpretation == "positional":
            return self.hi * (m - 1) // (r - 1)
        if self.interpretation == "complement":
            return (m - 1) // 2
        return m - 1

    @property
    def canonical_vmin(self) -> int:
        """Lowest canonical value (for Class N6: -r^n // 2; otherwise vmin)."""
        if self.is_n6:
            return -(self.modulus // 2)
        return self.vmin

    @property
    def canonical_vmax(self) -> int:
        """Highest canonical value (for Class N6: r^n // 2 - 1; otherwise vmax)."""
        if self.is_n6:
            return (self.modulus // 2) - 1
        return self.vmax

    @property
    def group(self) -> int:
        return int(self.storage.split(":")[1]) if self.storage.startswith("packed:") else 1

    @property
    def digit_bits(self) -> int:
        """bits of one stored digit (residue) or one group (packed); what the host layout places on limbs"""
        return _bits_for(self.unit_radix)

    @property
    def units(self) -> int:
        """stored units (digits, or groups for packed), plus the sign field for sign_trailing"""
        return self.digits // self.group + (1 if self.storage == "sign_trailing" else 0)

    @property
    def unit_radix(self) -> int:
        return self.alphabet_size ** self.group

    @property
    def pattern_bits(self) -> int:
        return self.units * self.digit_bits

    @property
    def overflow(self) -> str:
        return "truncate" if self.interpretation == "sign_magnitude" else "modular"

    def describe(self) -> str:
        tag = ", N6" if self.is_n6 else ""
        return "radix %d, %d digits, alphabet [%d, %d]%s, %s, storage %s" % (
            self.radix, self.digits, self.lo, self.hi, tag, self.interpretation, self.storage
        )

    # ── values and digits ──────────────────────────────────────────────────────────────────────────────────────
    def check(self, v: int) -> int:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ReprError("%r is not an integer" % (v,))
        if not self.vmin <= v <= self.vmax:
            raise ReprError("%d is outside [%d, %d] (%s)" % (v, self.vmin, self.vmax, self.describe()))
        return v

    def wrap(self, v: int) -> int:
        """any integer -> the value the overflow policy gives: modular (the unique value of the range congruent to v
        modulo r^n; for Class N6, the unique canonical representative modulo r^n in [-r^n // 2, r^n // 2 - 1]) or,
        for sign_magnitude, the magnitude's low n digits with the sign of v"""
        if self.overflow == "modular":
            if self.is_redundant:
                m = self.modulus
                half_m = m // 2
                return (v + half_m) % m - half_m
            return (v - self.vmin) % self.modulus + self.vmin
        mag = abs(v) % self.modulus
        return -mag if v < 0 else mag

    def to_digits(self, v: int) -> list:
        """a value -> its n canonical digits, least significant first, each in the alphabet (sign_magnitude: of |v|)"""
        self.check(v)
        r = self.radix
        if self.interpretation == "complement":
            v %= self.modulus
        elif self.interpretation == "sign_magnitude":
            v = abs(v)
        out = []
        if self.is_n6:
            half = r // 2
            for _ in range(self.digits):
                lo_eff = -half + 1 if v >= 0 else -half
                d = (v - lo_eff) % r + lo_eff
                out.append(d)
                v = (v - d) // r
        else:
            for _ in range(self.digits):
                d = (v - self.lo) % r + self.lo          # the digit of the alphabet congruent to v modulo r
                out.append(d)
                v = (v - d) // r
        if v != 0:
            raise ReprError("internal: %d left after %d digits" % (v, self.digits))
        return out

    def from_digits(self, ds: list, negative: bool = False) -> int:
        if len(ds) != self.digits or any(isinstance(d, bool) or not isinstance(d, int) or not self.lo <= d <= self.hi for d in ds):
            raise ReprError("%r is not %d digits of the alphabet [%d, %d]" % (ds, self.digits, self.lo, self.hi))
        v = 0
        for d in reversed(ds):
            v = v * self.radix + d
        if self.interpretation == "complement" and v > self.vmax:
            v -= self.modulus
        if self.interpretation == "sign_magnitude" and negative:
            v = -v
        return v

    def normalise(self, x):
        """Canonical normalisation to the unique canonical representative modulo r^n in [-r^n//2, r^n//2 - 1].

        Accepts either an n-digit vector (list/tuple of ints in [lo, hi]) -> returns canonical n-digit list,
        or an integer value in [vmin, vmax] -> returns canonical integer in [canonical_vmin, canonical_vmax].
        Idempotent: normalise(normalise(x)) == normalise(x).
        """
        if isinstance(x, (list, tuple)):
            return self.normalise_digits(list(x))
        if isinstance(x, int) and not isinstance(x, bool):
            return self.wrap(self.check(x))
        raise ReprError("%r cannot be normalised (expected int or %d-digit sequence)" % (x, self.digits))

    def normalise_digits(self, ds: list, negative: bool = False) -> list:
        """An n-digit vector -> the unique canonical n-digit vector representing wrap(from_digits(ds))."""
        v = self.from_digits(ds, negative)
        return self.to_digits(self.wrap(v))

    def normalise_pattern(self, p: int):
        """A stored pattern -> its unique canonical stored pattern, or None when p holds an invalid code."""
        v = self.decode(p)
        if v is None:
            return None
        return self.encode(self.wrap(v))

    # ── patterns (the storage) ─────────────────────────────────────────────────────────────────────────────────
    def encode_digits(self, ds: list, negative: bool = False) -> int:
        """An explicit n-digit vector (possibly non-canonical for Class N6) -> its stored pattern."""
        if len(ds) != self.digits or any(isinstance(d, bool) or not isinstance(d, int) or not self.lo <= d <= self.hi for d in ds):
            raise ReprError("%r is not %d digits of the alphabet [%d, %d]" % (ds, self.digits, self.lo, self.hi))
        asize, b, k = self.alphabet_size, self.digit_bits, self.group
        codes = []
        if self.storage == "sign_trailing":
            codes.append(self.sign_codes[1] if negative else self.sign_codes[0])
        for j in range(0, self.digits, k):
            c = 0
            for i in reversed(range(k)):
                c = c * asize + (ds[j + i] % asize)      # residues: digit d is stored as d mod alphabet_size
            codes.append(c)
        p = 0
        for j, c in enumerate(codes):
            p |= c << (b * j)
        return p

    def decode_digits(self, p: int):
        """A stored pattern -> its n-digit list (least significant first), or None when a unit holds an invalid code."""
        if isinstance(p, bool) or not isinstance(p, int) or not 0 <= p < 1 << self.pattern_bits:
            return None
        asize, b, k, ur = self.alphabet_size, self.digit_bits, self.group, self.unit_radix
        mask = (1 << b) - 1
        codes = [(p >> (b * j)) & mask for j in range(self.units)]
        if self.storage == "sign_trailing":
            s = codes.pop(0)
            if s not in self.sign_codes:
                return None
        ds = []
        for c in codes:
            if c >= ur:
                return None
            for _ in range(k):
                res = c % asize
                ds.append(res if res <= self.hi else res - asize)
                c //= asize
        return ds

    def encode(self, v: int) -> int:
        """a value -> its stored pattern: unit j (a digit's residue, or a group's) at bits [b*j, b*j + b)

        Traces: MRD REP-01 | Design: DES-REPR-102
        Tested by: tests/isb/test_representation.py::test_pattern_round_trip_exhaustive, tests/isb/test_representation.py::test_carried_encodings_are_residue
        """
        ds = self.to_digits(v)
        return self.encode_digits(ds, negative=(v < 0))

    def decode(self, p: int):
        """a stored pattern -> its value, or None when a unit holds an invalid code (never a guessed value)

        Traces: MRD REP-01 | Design: DES-REPR-102
        Tested by: tests/isb/test_representation.py::test_pattern_round_trip_exhaustive, tests/isb/test_representation.py::test_invalid_codes_refused
        """
        if isinstance(p, bool) or not isinstance(p, int) or not 0 <= p < 1 << self.pattern_bits:
            return None
        asize, b, k, ur = self.alphabet_size, self.digit_bits, self.group, self.unit_radix
        mask = (1 << b) - 1
        codes = [(p >> (b * j)) & mask for j in range(self.units)]
        negative = False
        if self.storage == "sign_trailing":
            s = codes.pop(0)
            if s not in self.sign_codes:
                return None
            negative = s == self.sign_codes[1]
        ds = []
        for c in codes:
            if c >= ur:
                return None
            for _ in range(k):
                res = c % asize
                ds.append(res if res <= self.hi else res - asize)   # residue -> the alphabet's digit
                c //= asize
        return self.from_digits(ds, negative)   # minus zero decodes to 0: valid, not canonical (NUM-01's canonical
                                                 # form gives zero the plus sign; encode always writes that)

    # ── the operations (the reference semantics) ──────────────────────────────────────────────────────────────
    def neg(self, a: int) -> int:
        return self.wrap(-self.check(a))

    def add(self, a: int, b: int) -> int:
        return self.wrap(self.check(a) + self.check(b))

    def sub(self, a: int, b: int) -> int:
        return self.wrap(self.check(a) - self.check(b))

    def mul(self, a: int, b: int) -> int:
        return self.wrap(self.check(a) * self.check(b))

    def cmp(self, a: int, b: int) -> int:
        a, b = self.check(a), self.check(b)
        if self.is_redundant:
            a, b = self.wrap(a), self.wrap(b)
        return (a > b) - (a < b)

    def shl(self, a: int, k: int) -> int:
        """a * r^k, by the overflow policy; k >= n gives 0"""
        self.check(a)
        return 0 if k >= self.digits else self.wrap(a * self.radix ** k)

    def shr(self, a: int, k: int) -> int:
        """drop the low k digits: the value of the remaining digits (balanced: rounding to nearest; complement:
        floor; unsigned: floor; sign_magnitude: the magnitude truncated, sign kept); k >= n gives 0"""
        a = self.check(a)
        if self.is_redundant:
            a = self.wrap(a)
        if k <= 0:
            return a
        if k >= self.digits:
            return 0
        p = self.radix ** k
        if self.interpretation == "sign_magnitude":
            q = abs(a) // p
            return -q if a < 0 else q
        if self.interpretation == "positional":
            low = self.from_digits_partial(self.to_digits(a)[:k])
            return (a - low) // p
        return a // p

    def from_digits_partial(self, ds: list) -> int:
        v = 0
        for d in reversed(ds):
            v = v * self.radix + d
        return v

    def from_int(self, x: int, host_bits: int = 64) -> int:
        """a host two's-complement integer of host_bits -> the word, by the overflow policy"""
        x %= 1 << host_bits
        if x >> (host_bits - 1):
            x -= 1 << host_bits
        return self.wrap(x)

    def to_int(self, a: int, host_bits: int = 64) -> int:
        """the value as a host two's-complement integer (modulo 2^host_bits)"""
        v = self.check(a)
        if self.is_redundant:
            v = self.wrap(v)
        v %= 1 << host_bits
        return v - (1 << host_bits) if v >> (host_bits - 1) else v

    OPS = ("neg", "add", "sub", "mul", "cmp", "shl", "shr")


# ── the carried numeric specifications as representations (they keep their files; their sha256 does not move) ──
def of_numeric(num_id: str, digits: int, storage: str = "") -> Representation:
    """a carried numeric specification and a width -> its representation, by the rule that it IS one:
    binary_integer is radix 2, complement, residue ("twos"); balanced_ternary is radix 3, balanced, residue ("pair");
    packed_decimal is radix 10, sign_magnitude, sign_trailing with sign codes C and D

    Errors and invariants: refuses an unknown specification, and a storage it does not have
    Traces: MRD REP-01, NUM-01, NUM-02 | Design: DES-REPR-103
    Tested by: tests/isb/test_representation.py::test_carried_encodings_are_residue
    """
    if num_id == "binary_integer":
        if storage not in ("", "twos", "twos_complement", "residue"):
            raise ReprError("binary_integer is stored as twos, not %r" % storage)
        return Representation(2, digits, 0, "complement", "residue", name="binary_integer")
    if num_id == "balanced_ternary":
        if storage == "planes":
            raise ReprError("the planes encoding of balanced_ternary is a placement of the pair codes on two bit-planes; "
                            "not laid out here (work item WI-REPR-PLANES)")
        if storage not in ("", "pair", "residue"):
            raise ReprError("balanced_ternary storage %r is not pair" % storage)
        return Representation(3, digits, -1, "positional", "residue", name="balanced_ternary")
    if num_id == "packed_decimal":
        return Representation(10, digits, 0, "sign_magnitude", "sign_trailing", sign_codes=(0xC, 0xD), name="packed_decimal")
    raise ReprError("numeric specification %r has no representation" % num_id)


def from_params(par: dict, name: str = "") -> Representation:
    """an instance's parameters -> its representation: the carried numeric names, or `numeric: positional` with
    radix, digits, alphabet (standard | balanced | n6 | an integer lo), interpretation and storage given explicitly

    Errors and invariants: a balanced alphabet of an even radix has no centre: refused by name (choose lo or n6)
    Traces: MRD REP-02, D18 | Design: DES-REPR-104, B-11
    Tested by: tests/isb/test_representation.py::test_from_params, tests/isb/test_n6_normalisation.py
    """
    nid = par.get("numeric")
    if nid != "positional":
        return of_numeric(nid, int(par["digits"]), str(par.get("storage_encoding", "")))
    r, n = int(par["radix"]), int(par["digits"])
    alpha = par.get("alphabet", "standard")
    asize = int(par.get("alphabet_size", 0))
    if alpha == "standard":
        lo = 0
    elif alpha == "balanced":
        if r % 2 == 0:
            raise ReprError("%s: radix %d is even; a balanced alphabet has no centre: give alphabet as an integer lo or 'n6'" % (name, r))
        lo = -(r - 1) // 2
    elif alpha == "n6":
        if r % 2 != 0:
            raise ReprError("%s: radix %d is odd; Class N6 requires an even radix >= 2" % (name, r))
        lo = -(r // 2)
        if asize == 0:
            asize = r + 1
    elif isinstance(alpha, int) and not isinstance(alpha, bool):
        lo = alpha
    else:
        raise ReprError("%s: alphabet %r is not standard, balanced, n6 or an integer" % (name, alpha))
    interp = par.get("interpretation", "positional" if (lo != 0 or asize == r + 1) else "complement")
    sc = tuple(par.get("sign_codes", ()))
    return Representation(r, n, lo, interp, str(par.get("storage_encoding", "residue")), sign_codes=sc, name=name, alphabet_size=asize)
