# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the executable definition of a word machine of any radix (twm41, balanced ternary with binary
memory, was the first; DES-REPR-112 made it generic), as an instruction-set simulator and a small assembler, both derived from the instance model (isa.derive) and nothing else.
It is the layer between the reference functions of exact arithmetic (gen/isb/exact.py) and the compiler's helper
kernel (gen/isb/twm41_kernel.py): a kernel routine is proved by running its instructions here and comparing the
result with exact.py at the axis points and at random points.

The machine state is the program counter, sixteen register VALUES and a byte memory. A register value is an integer
in [-M, M], M = (3^T - 1) / 2; the pair pattern of the value (two bits per trit) is a bijection of it
(exact.to_pattern, proved in tests/isb/test_exact.py), so a simulator on values and one on patterns have the same
states. Arithmetic wraps modulo 3^T into the balanced range (the numeric specification). Memory is reached only
through the translator (design Part G.2): a store writes the value modulo 2^(8 x size); the word load gives the
signed 64-bit value of the eight bytes; the byte load gives the byte, unsigned.

What goes in it: the step function, the assembler, the loader. What must not: anything of the compiler, and any
operation the family specification does not define. Three operations are refused, never guessed: shl and shr with a
count outside [0, T) and from_int and to_int (their operand is "the register's host bits", which a value does not
carry; the kernel uses none of them).

FILL-IN (a small model can do these, one at a time):
  F1  a pattern-level twin: keep each register as its 82-bit pair pattern and do add by the 27-row trit adder of
      gen/hdl/hdl.py; assert after every step that exact.from_pattern(pattern) equals the value here. Read
      gen/hdl/hdl.py (the adder cell) and exact.to_pattern. Done when test_iss.py::test_value_and_pattern_twins passes.
  F2  done (DES-REPR-112): every instance runs, its arithmetic the representation's; bwm by the same code
Architecture and design: docs/build/07_PILLAR1_BALANCED_TERNARY.md; DES-TWM41-119.
"""
from __future__ import annotations

import re

import isa


class IssError(ValueError):
    """A program or a machine this simulator refuses: an unknown mnemonic, an operand outside its field, an
    operation the specification leaves undefined on values, an instance that is not ternary with binary memory."""


class Fault(RuntimeError):
    """The machine's fault rule (family specification, decoding): an illegal word, a misaligned target or an access
    outside the memory given to the simulator. The real machine exits with code 99; the simulator raises."""


MASK64 = (1 << 64) - 1


class Machine:
    """an instance model and a memory size → a machine in its reset state

    Generic in the radix (DES-REPR-112; the author's direction of 17 November 2026): a register holds a VALUE of the
    instance's representation (gen/isb/representation.py), any radix, alphabet and interpretation; arithmetic is the
    representation's (its overflow policy). Memory: an instance with a system whose core reaches a binary memory through
    a translator (twm41) stores the value modulo 2^(8 x size) and the word load gives the signed value of the bytes;
    every other instance keeps its register's stored pattern in memory (word_bytes bytes, little-endian), and a word
    load of a pattern that holds an invalid code is a Fault, never a guessed value.
    Errors and invariants: refuses an instance whose representation truncates on overflow (sign_magnitude: the family's
    machine functions wrap); every register always holds a value in [vmin, vmax]; register 0 reads zero and discards
    writes
    Why a function of its own: the constants are read from the model once
    Traces: MRD REP-01, REP-02, ISB-01, D16 | Design: DES-TWM41-119, DES-REPR-112
    Tested by: tests/isb/test_iss.py::test_reset_state_and_refusals, tests/isb/test_iss_radix.py::test_alu_equals_digit_serial_oracle
    """

    def __init__(self, m: dict, mem_bytes: int = 1 << 16):
        rep = isa.representation_of(m)
        if rep.overflow != "modular":
            raise IssError("%s: %s truncates on overflow; the family's machine functions wrap" % (m.get("name", "?"), rep.describe()))
        self.m = m
        self.rep = rep
        self.radix = rep.radix
        self.trits = self.digits = rep.digits
        self.mod3 = self.modulus = rep.modulus
        self.vmin, self.vmax = rep.vmin, rep.vmax
        self.big = rep.vmax                       # M for a balanced radix
        self.translator = bool((m.get("params") or {}).get("system"))
        self.word_bytes = int(m["data"]["word_bytes"])
        self.reg = [0] * 16
        self.pc = 0
        self.mem = bytearray(mem_bytes)
        self.steps = 0
        self.halted = False

    # ------------------------------------------------------------------ the machine functions (family: semantics)
    def _wrap3(self, v: int) -> int:
        """any integer → the register value the representation's overflow policy gives (modulo r^T into the range)"""
        return self.rep.wrap(v)

    def _host_bits(self, v: int) -> int:
        """the low 64 host bits of the register holding v (an instance of any radix): limb j at bit L j"""
        import wordlib
        pl = wordlib.placement(self.rep, int(self.m["host"]["limb_bits"]))
        u = 0
        for j, x in enumerate(wordlib.to_limbs(self.rep, pl, self.rep.encode(v))):
            if j * pl.limb_bits < 64:
                u |= x << (j * pl.limb_bits)
        return u & MASK64

    def _ea(self, ra: int, imm: int) -> int:
        """ea(a, b): val(a) + b modulo 2^64"""
        return (self.reg[ra] + imm) & MASK64

    def _load(self, addr: int, size: int) -> int:
        if addr + size > len(self.mem):
            raise Fault("load of %d bytes at %#x is outside the %d bytes of memory" % (size, addr, len(self.mem)))
        return int.from_bytes(self.mem[addr:addr + size], "little")

    def _store(self, addr: int, size: int, value: int) -> None:
        if addr + size > len(self.mem):
            raise Fault("store of %d bytes at %#x is outside the %d bytes of memory" % (size, addr, len(self.mem)))
        self.mem[addr:addr + size] = (value % (1 << (8 * size))).to_bytes(size, "little")

    def _get_valid(self, idx: int, role: str) -> int:
        v = self.reg[idx]
        if v is None or isinstance(v, bool) or not isinstance(v, int) or not self.vmin <= v <= self.vmax:
            raise Fault("invalid ALU operand %s in r%d (D-036)" % (role, idx))
        return v

    def _set(self, rd: int, v: int) -> None:
        if not self.vmin <= v <= self.vmax:
            raise AssertionError("internal: %d is not a register value" % v)
        if rd:
            self.reg[rd] = v

    def step(self) -> None:
        """one instruction: fetch at pc, decode by the instance's table, apply its semantics

        Errors and invariants: Fault on an illegal word, a misaligned target, an access outside memory; IssError on
        an operation refused above; register values stay in [-M, M]
        Why a function of its own: it is the family specification's "semantics" paragraph, executable
        Traces: MRD ISB-01, REP-02, D16 | Design: DES-TWM41-119
        Tested by: tests/isb/test_iss.py::test_each_instruction_at_axis_points, tests/isb/test_iss.py::test_alu_equals_numeric_oracle
        """
        if self.pc % 4 or self.pc + 4 > len(self.mem):
            raise Fault("pc %#x is misaligned or outside memory" % self.pc)
        dec = isa.decode(self.m, self._load(self.pc, 4))
        if dec is None:
            raise Fault("illegal instruction at %#x" % self.pc)
        name, f = dec
        r, nxt = self.reg, self.pc + 4
        if name == "neg":
            a = self._get_valid(f["ra"], "a")
            self._set(f["rd"], self._wrap3(-a))
        elif name in ("add", "sub", "mul"):
            a, b = self._get_valid(f["ra"], "a"), self._get_valid(f["rb"], "b")
            self._set(f["rd"], self._wrap3(a + b if name == "add" else a - b if name == "sub" else a * b))
        elif name == "cmp":
            a, b = self._get_valid(f["ra"], "a"), self._get_valid(f["rb"], "b")
            self._set(f["rd"], self._wrap3(self.rep.cmp(a, b)))
        elif name in ("shl", "shr"):
            a, k = self._get_valid(f["ra"], "a"), self._get_valid(f["rb"], "b")
            if not 0 <= k < self.trits:
                raise IssError("%s by %d: a count outside [0, %d) is read from host bits, which a value does not carry" % (name, k, self.trits))
            # by digits of the radix: shl multiplies by r^k; shr drops the low k digits (the representation's rule:
            # to nearest for a balanced alphabet, floor for a standard one)
            self._set(f["rd"], self.rep.shl(a, k) if name == "shl" else self.rep.shr(a, k))
        elif name == "from_int" and self.m["numeric"]["identity"]["id"] == "positional":
            # the register's host bits are a function of its value for an instance of any radix: the stored pattern
            # placed on its limbs (wordlib.py); their low 64 bits read as a two's complement integer, then wrapped
            self._set(f["rd"], self.rep.from_int(self._host_bits(r[f["ra"]])))
        elif name in ("from_int", "to_int"):
            raise IssError("%s works on the register's host bits and is not modelled on values" % name)
        elif name == "li":
            self._set(f["rd"], self._wrap3(f["imm"]))
        elif name == "ld":
            ea = self._ea(f["ra"], f["imm"])
            if self.translator:
                v = self._load(ea, 8)
                self._set(f["rd"], v - (1 << 64) if v >> 63 else v)     # the translator: the signed value of the pattern
            else:
                v = self.rep.decode(self._load(ea, self.word_bytes))
                if v is None:
                    raise Fault("word load at %#x: the pattern holds an invalid code" % ea)
                self._set(f["rd"], self.rep.wrap(v))
        elif name == "lb":
            self._set(f["rd"], self._wrap3(self._load(self._ea(f["ra"], f["imm"]), 1)))
        elif name == "st" and not self.translator:
            self._store(self._ea(f["ra"], f["imm"]), self.word_bytes, self.rep.encode(r[f["rd"]]))
        elif name in ("st", "sb", "sw"):
            self._store(self._ea(f["ra"], f["imm"]), {"st": 8, "sb": 1, "sw": 4}[name], r[f["rd"]])
        elif name in ("beq", "bne", "blt", "bge"):
            a, b = self._get_valid(f["ra"], "a"), self._get_valid(f["rb"], "b")
            c = self.rep.cmp(a, b)
            if (name == "beq" and c == 0) or (name == "bne" and c != 0) or (name == "blt" and c < 0) or (name == "bge" and c >= 0):
                nxt = self.pc + 4 * f["imm"]
        elif name == "jal":
            self._set(f["rd"], self._wrap3(self.pc + 4))
            nxt = self.pc + 4 * f["imm"]
        elif name == "jalr":
            t = self._ea(f["ra"], f["imm"])
            self._set(f["rd"], self._wrap3(self.pc + 4))
            nxt = t
        else:
            raise IssError("instruction %s has no semantics here" % name)
        self.pc = nxt
        self.steps += 1

    def call(self, entry: int, args: list, limit: int = 100000) -> int:
        """run the routine at entry with the ABI's argument registers set, until it returns → the result register

        Errors and invariants: the return address is one past the program's use (the top of memory, never
        executed); Fault when the routine does not return within `limit` steps; the stack pointer starts at the
        top of memory less 64 bytes and must be equal on return (checked); the callee-saved registers must be
        unchanged on return (checked)
        Why a function of its own: every kernel proof calls a routine the way compiled code will
        Traces: MRD ISB-01, WMS-02, D16 | Design: DES-TWM41-119
        Tested by: tests/isb/test_iss.py::test_call_checks_the_abi
        """
        abi = self.m["data"]["registers"]
        if len(args) > len(abi["args"]):
            raise IssError("%d arguments, the ABI passes %d in registers" % (len(args), len(abi["args"])))
        for i in range(1, 16):
            self.reg[i] = 0
        for reg, v in zip(abi["args"], args):
            self._set(reg, v)
        stop = len(self.mem) - 8
        sp0 = stop - 64
        self.reg[abi["sp"]] = sp0
        self.reg[abi["ra"]] = stop
        saved = [self.reg[i] for i in abi["callee_saved"]]
        self.pc = entry
        n = 0
        while self.pc != stop:
            if n >= limit:
                raise Fault("no return within %d steps" % limit)
            self.step()
            n += 1
        if self.reg[abi["sp"]] != sp0:
            raise Fault("the stack pointer is %d on return, it was %d" % (self.reg[abi["sp"]], sp0))
        if [self.reg[i] for i in abi["callee_saved"]] != saved:
            raise Fault("a callee-saved register changed")
        return self.reg[abi["ret"]]


_OPERAND = re.compile(r"^(-?\w+)\((r\d+)\)$")


def assemble(m: dict, text: str, base: int = 0) -> tuple:
    """assembly text in the instance's own syntax → (bytes, {label: address})

    The syntax is the `syntax` field of each instruction of the instance (the same text the generated customasm
    definition and the binutils port accept): one instruction per line, mnemonic and operands separated by spaces
    or a tab, `label:` on its own line or before an instruction, numeric local labels as in GNU as (`1:` may be
    defined many times; `1f` is the next definition, `1b` the last one), `;` or `#` to the end of the line a
    comment. Immediates are decimal or 0x hexadecimal.

    Errors and invariants: refuses an unknown mnemonic, a wrong operand count, a register outside r0 to r15, an
    undefined or doubly defined label, an immediate or a branch distance outside its field (never truncates)
    Why a function of its own: the kernel's text is the text the real assembler will read, so it is proved as written
    Traces: MRD ISB-01, ENC-01 | Design: DES-TWM41-119
    Tested by: tests/isb/test_iss.py::test_assembler_round_trip_and_refusals
    """
    by_name = {i["name"]: i for i in m["instructions"]}
    lines, labels, local, addr = [], {}, [], base
    for raw in text.splitlines():
        line = re.split(r"[;#]", raw, maxsplit=1)[0].strip()
        while True:
            mt = re.match(r"^([A-Za-z_.][\w.]*|\d+):\s*(.*)$", line)
            if not mt:
                break
            if mt.group(1).isdigit():          # a numeric local label: may be defined many times (GNU as)
                local.append((mt.group(1), len(lines), addr))
            else:
                if mt.group(1) in labels:
                    raise IssError("label %s is defined twice" % mt.group(1))
                labels[mt.group(1)] = addr
            line = mt.group(2)
        if line:
            lines.append((addr, line))
            addr += 4

    def reg(tok: str) -> int:
        if not re.fullmatch(r"r\d+", tok) or int(tok[1:]) > 15:
            raise IssError("%r is not a register" % tok)
        return int(tok[1:])

    def num(tok: str) -> int:
        try:
            return int(tok, 0)
        except ValueError:
            raise IssError("%r is not a number" % tok) from None

    def target(tok: str, at: int, index: int) -> int:
        lm = re.fullmatch(r"(\d+)([fb])", tok)
        if lm:   # Nf: the first definition of N after this instruction; Nb: the last one at or before it
            defs = [(seq, a) for (name, seq, a) in local if name == lm.group(1)]
            pick = [a for seq, a in defs if seq > index] if lm.group(2) == "f" else [a for seq, a in defs if seq <= index]
            if not pick:
                raise IssError("local label %s has no definition %s" % (tok, "after it" if lm.group(2) == "f" else "before it"))
            dest = pick[0] if lm.group(2) == "f" else pick[-1]
        elif tok in labels:
            dest = labels[tok]
        else:
            raise IssError("label %s is not defined" % tok)
        return (dest - at) // 4

    out = bytearray()
    for index, (at, line) in enumerate(lines):
        parts = re.split(r"\s+", line, maxsplit=1)
        mn, rest = parts[0], (parts[1] if len(parts) > 1 else "")
        ops = [o.strip() for o in rest.split(",")] if rest.strip() else []
        ins = by_name.get(mn)
        if ins is None:
            raise IssError("unknown mnemonic %r" % mn)
        fmt = ins["format"]
        want = {"R": 3, "U": 2, "J": 2, "B": 3, "I": 2}[fmt]
        if len(ops) != want:
            raise IssError("%s takes %d operands, %d given: %r" % (mn, want, len(ops), line))
        try:
            if fmt == "R":
                word = isa.encode(m, mn, rd=reg(ops[0]), ra=reg(ops[1]), rb=reg(ops[2]))
            elif fmt == "U":
                word = isa.encode(m, mn, rd=reg(ops[0]), ra=reg(ops[1]))
            elif fmt == "J":
                word = isa.encode(m, mn, rd=reg(ops[0]), imm=num(ops[1]) if mn == "li" else target(ops[1], at, index))
            elif fmt == "B":
                word = isa.encode(m, mn, ra=reg(ops[0]), rb=reg(ops[1]), imm=target(ops[2], at, index))
            else:
                mo = _OPERAND.match(ops[1])
                if not mo:
                    raise IssError("%r is not imm(register)" % ops[1])
                word = isa.encode(m, mn, rd=reg(ops[0]), ra=reg(mo.group(2)), imm=num(mo.group(1)))
        except ValueError as e:
            if isinstance(e, IssError):
                raise
            raise IssError("%s: %s" % (line, e)) from None
        out += word.to_bytes(4, "little")
    return bytes(out), labels


def load(mach: Machine, image: bytes, base: int = 0) -> None:
    """an assembled image → the machine's memory at base

    Errors and invariants: refuses an image that does not fit
    Why a function of its own: the loader is the family's boot rule (a raw image at an address)
    Traces: MRD ISB-01 | Design: DES-TWM41-119
    Tested by: tests/isb/test_iss.py::test_reset_state_and_refusals
    """
    if base < 0 or base + len(image) > len(mach.mem):
        raise IssError("an image of %d bytes at %#x does not fit %d bytes of memory" % (len(image), base, len(mach.mem)))
    mach.mem[base:base + len(image)] = image
