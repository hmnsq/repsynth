# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Digit-serial oracle for a word of any radix (NUM-04; design DES-REPR-108). Written from the definition of a
positional numeral, not from gen/isb/representation.py: it never forms the word's value to compute. Each operation
works on the n digits, least significant first, as a person does on paper, with carries normalised into the alphabet:

  add, sub   column by column: s = a_i +/- b_i + carry; digit = the alphabet's member congruent to s modulo r;
             carry = (s - digit) / r; the carry out of digit n is dropped (that IS arithmetic modulo r^n, and the n
             digits left are the unique representative of the range, for positional, complement and unsigned)
  mul        column sums of digit products, then one normalising pass, dropping beyond n
  cmp        positional and unsigned: the first differing digit from the top (any alphabet of r consecutive
             integers: the spread of the lower k digits is r^k - 1 < r^k); complement: the same after adding the
             bias M - vmax - 1 digit-serially, which maps the range onto 0 .. M - 1 in order; sign_magnitude: the
             sign, then the magnitude
  shl        the digits moved up, zeros in; shr: the digits moved down (positional and unsigned), the magnitude's
             digits moved down (sign_magnitude); for complement, shr is floor division, taken here as the defining
             formula on the digits' unsigned reading, since no digit fill expresses it at an odd radix

It reads only radix, digits, lo, interpretation from the representation, and value <-> digits only through its own
to_digits/value, which are the definition (sum of d_i r^i).
"""
from __future__ import annotations


class Positional:
    def __init__(self, radix: int, digits: int, lo: int, interpretation: str):
        self.r, self.n, self.lo, self.kind = radix, digits, lo, interpretation
        self.hi = lo + radix - 1
        self.M = radix ** digits

    # the definition, for the boundary only (operands in, results out)
    def digits_of(self, v: int):
        """value -> (digits, negative): for sign_magnitude the magnitude's digits; for complement those of v mod M"""
        neg = False
        if self.kind == "complement":
            v %= self.M
        elif self.kind == "sign_magnitude":
            neg, v = v < 0, abs(v)
        ds = []
        for _ in range(self.n):
            d = v % self.r
            if d > self.hi:
                d -= self.r
            ds.append(d)
            v = (v - d) // self.r
        assert v == 0, "value outside the word"
        return ds, neg

    def value(self, ds, neg=False) -> int:
        v = sum(d * self.r ** i for i, d in enumerate(ds))
        if self.kind == "complement" and v > (self.M - 1) // 2:
            v -= self.M
        return -v if neg else v

    # digit-serial work
    def _norm(self, cols):
        out, c = [], 0
        for i in range(self.n):
            s = cols[i] + c
            d = (s - self.lo) % self.r + self.lo
            out.append(d)
            c = (s - d) // self.r
        return out

    def _addsub(self, a, b, sign):
        return self._norm([x + sign * y for x, y in zip(a, b)])

    def _mul(self, a, b):
        cols = [0] * self.n
        for i, x in enumerate(a):
            for j, y in enumerate(b):
                if i + j < self.n:
                    cols[i + j] += x * y
        return self._norm(cols)

    @staticmethod
    def _lex(a, b):
        for x, y in zip(reversed(a), reversed(b)):
            if x != y:
                return 1 if x > y else -1
        return 0

    def _mag_trunc(self, ds):
        """sign_magnitude: column sums may need more than n digits; keep the low n (NUM-01 truncation)"""
        return self._norm(ds)

    def op(self, name, a, b=0, k=0) -> int:
        A, na = self.digits_of(a)
        B, nb = self.digits_of(b)
        if self.kind == "sign_magnitude":
            return self._op_sm(name, A, na, B, nb, k)
        if name == "add":
            return self.value(self._addsub(A, B, 1))
        if name == "sub":
            return self.value(self._addsub(A, B, -1))
        if name == "neg":
            return self.value(self._addsub([0] * self.n, A, -1))
        if name == "mul":
            return self.value(self._mul(A, B))
        if name == "cmp":
            if self.kind == "complement":
                bias, _ = Positional(self.r, self.n, 0, "unsigned").digits_of(self.M - (self.M - 1) // 2 - 1)
                A, B = self._addsub(A, bias, 1), self._addsub(B, bias, 1)
            return self._lex(A, B)
        if name == "shl":
            return self.value(([0] * k + A)[:self.n] if k < self.n else [0] * self.n)
        if name == "shr":
            if k >= self.n:
                return 0
            if self.kind == "complement":
                u = sum(d * self.r ** i for i, d in enumerate(A))      # the unsigned reading of the digits
                v = u - self.M if u > (self.M - 1) // 2 else u
                return v // self.r ** k
            return self.value(A[k:] + [0] * k)
        raise ValueError(name)

    def _op_sm(self, name, A, na, B, nb, k):
        def signed(ds, neg):
            return 0 if not any(ds) else (-1 if neg else 1)
        sa, sb = signed(A, na), signed(B, nb)
        if name == "neg":
            return self.value(A, sa > 0)
        if name in ("add", "sub"):
            if name == "sub":
                sb = -sb
            if sa == 0:
                return self.value(B, sb < 0)
            if sb == 0:
                return self.value(A, sa < 0)
            if sa == sb:
                return self.value(self._addsub(A, B, 1), sa < 0)
            c = self._lex(A, B)
            if c == 0:
                return 0
            big, small, s = (A, B, sa) if c > 0 else (B, A, sb)
            return self.value(self._addsub(big, small, -1), s < 0)
        if name == "mul":
            return self.value(self._mul(A, B), sa * sb < 0)
        if name == "cmp":
            if sa != sb:
                return 1 if sa > sb else -1
            c = self._lex(A, B)
            return -c if sa < 0 else c
        if name == "shl":
            return self.value(([0] * k + A)[:self.n] if k < self.n else [0] * self.n, sa < 0)
        if name == "shr":
            return 0 if k >= self.n else self.value(A[k:] + [0] * k, sa < 0)
        raise ValueError(name)
