#!/usr/bin/env python3
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""B-10 Verilator --public-flat-rw lockstep harness for bwm RTL core vs gen/isb/iss.py.

Builds bwm_soc (and bwm_soc_priv for the UART/timer MMIO step) with Verilator
passing --public-flat-rw, runs assembled test programs on both the Verilated
RTL and gen/isb/iss.py, and compares every retired instruction's (pc, word, rd, val),
UART output bytes, and finisher exit code.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "gen/isb/core"))

import gen_wmcore  # noqa: E402
import isa  # noqa: E402
import iss  # noqa: E402
import priv  # noqa: E402

MASK64 = (1 << 64) - 1
MEM_BYTES = 1 << 16
MEM_WORDS = MEM_BYTES // 8
STORE_OPS = frozenset({"st", "sb", "sw"})
BRANCH_OPS = frozenset({"beq", "bne", "blt", "bge"})


@dataclass
class TraceEntry:
    pc: int
    word: int
    rd: int
    val: int
    op: str = ""
    mmio_mtime: bool = False


@dataclass
class ProgramResult:
    name: str
    soc: str
    rtl_steps: int
    iss_steps: int
    mismatches: int
    rtl_exit: int
    iss_exit: int
    rtl_uart: str
    iss_uart: str
    passed: bool
    details: list[str]
    reg_mismatches: int = 0
    ram_mismatches: int = 0


class LockstepMachine(iss.Machine):
    """iss.Machine subclass with bwm MMIO (UART, finisher, CLINT mtime/mtimecmp) and trace recording."""

    def __init__(self, m: dict, mem_bytes: int = 1 << 16, with_clint: bool = False):
        super().__init__(m, mem_bytes=mem_bytes)
        mm = m["memory_map"]
        self.uart_base = int(mm["uart"]["base"])
        self.exit_base = int(mm["exit"]["base"])
        self.with_clint = with_clint
        if with_clint:
            cl = priv.derive_priv(m["name"])["priv"]["devices"]["clint"]
            self.mtimecmp_addr = int(cl["base"]) + int(cl["mtimecmp"])
            self.mtime_addr = int(cl["base"]) + int(cl["mtime"])
        else:
            self.mtimecmp_addr = -1
            self.mtime_addr = -1
        self.mtime = 10
        self.mtimecmp = MASK64
        self.uart_bytes = bytearray()
        self.exit_code: int | None = None
        self.trace: list[TraceEntry] = []

    def _load(self, addr: int, size: int) -> int:
        if self.with_clint and addr == self.mtimecmp_addr:
            return self.mtimecmp & ((1 << (8 * size)) - 1)
        if self.with_clint and addr == self.mtime_addr:
            return self.mtime & ((1 << (8 * size)) - 1)
        return super()._load(addr, size)

    def _store(self, addr: int, size: int, value: int) -> None:
        if addr == self.uart_base:
            self.uart_bytes.append(value & 0xFF)
            return
        if addr == self.exit_base:
            low16 = value & 0xFFFF
            self.exit_code = 0 if low16 == 0x5555 else ((value >> 16) & 0xFFFF)
            self.halted = True
            return
        if self.with_clint and addr == self.mtimecmp_addr:
            self.mtimecmp = value & MASK64
            return
        if self.with_clint and addr == self.mtime_addr:
            return
        super()._store(addr, size, value)

    def step_traced(self) -> TraceEntry:
        pc_before = self.pc
        word = super()._load(pc_before, 4)
        dec = isa.decode(self.m, word)
        if dec is None:
            raise iss.Fault(f"illegal instruction at {pc_before:#x}")
        name, f = dec
        rd = f.get("rd", 0)
        is_mtime_load = False
        if name in ("ld", "lb") and self.with_clint:
            ea = self._ea(f["ra"], f["imm"])
            if ea == self.mtime_addr:
                is_mtime_load = True

        self.mtime += 3
        self.step()

        if name in BRANCH_OPS:
            val = 0
        elif name in STORE_OPS:
            val = 0
        else:
            val = (self.reg[rd] & MASK64) if rd != 0 else 0

        entry = TraceEntry(pc=pc_before, word=word, rd=rd, val=val, op=name, mmio_mtime=is_mtime_load)
        # tb.cpp exits the cycle SoC asserts done=1 (same cycle as dmem_ready), before core asserts trace_valid for the finisher store.
        if not self.halted:
            self.trace.append(entry)
        return entry


# ---------------------------------------------------------------------------
# Test programs (bwm ISA)
# ---------------------------------------------------------------------------

PROG_ARITH_BRANCHES_SHR = """
    ; Program 1: arithmetic, signed shr (-77 >> 5 == -3), and branches
    li r1, -77
    li r2, 5
    shr r3, r1, r2          ; arithmetic shift right: -3 (0xfffffffffffffffd)
    li r4, 19
    add r5, r3, r4          ; -3 + 19 = 16
    sub r6, r4, r3          ; 19 - (-3) = 22
    mul r7, r5, r2          ; 16 * 5 = 80
    neg r8, r7              ; -80
    shl r9, r2, r2          ; 5 << 5 = 160
    cmp r10, r8, r7         ; -1
    cmp r11, r7, r7         ; 0
    cmp r12, r9, r7         ; +1
    beq r11, r0, eq_ok
    li r13, 1
eq_ok:
    bne r10, r12, ne_ok
    li r13, 2
ne_ok:
    blt r8, r7, lt_ok
    li r13, 3
lt_ok:
    bge r9, r7, ge_ok
    li r13, 4
ge_ok:
    jal r13, subr
    ; return here -> finish pass
    li r14, 0x101
    li r15, 20
    shl r14, r14, r15       ; 0x10100000 finisher
    li r15, 0x5555
    st r15, 0(r14)
subr:
    add r5, r5, r12         ; 16 + 1 = 17
    jalr r0, 0(r13)
"""

PROG_WORD_STORE_SW = """
    ; Program 2: 32-bit word store (sw, D-041) at aligned offset +0
    li r1, 0x400
    st r0, 0(r1)            ; clear 8-byte word at 0x400
    li r2, 0x12345
    li r3, 8
    shl r2, r2, r3          ; 0x01234500
    li r4, 0x67
    add r2, r2, r4          ; 0x01234567
    sw r2, 0(r1)            ; D-041: sw to 0x400
    ld r5, 0(r1)            ; read back 64-bit word -> 0x0000000001234567
    add r6, r5, r4          ; propagate loaded value
    li r14, 0x101
    li r15, 20
    shl r14, r14, r15
    li r15, 0x5555
    sw r15, 0(r14)          ; finisher pass via sw
"""

PROG_BYTE_LANES_SB_LB = """
    ; Program 3: sub-word byte lanes sb/lb (D-045) at non-zero offsets
    li r1, 0x408
    st r0, 0(r1)            ; zero 64-bit word at 0x408..0x40f
    li r2, 0xd2
    li r3, 0xb3
    sb r2, 0(r1)            ; byte 0 (0x408) = 0xd2
    sb r2, 1(r1)            ; byte 1 (0x409) = 0xd2
    sb r3, 7(r1)            ; byte 7 (0x40f) = 0xb3
    ld r4, 0(r1)            ; expect 0xb30000000000d2d2
    lb r5, 1(r1)            ; expect 0xd2
    lb r6, 7(r1)            ; expect 0xb3
    add r7, r5, r6          ; 0xd2 + 0xb3 = 0x185
    li r14, 0x101
    li r15, 20
    shl r14, r14, r15
    li r15, 0x5555
    st r15, 0(r14)
"""

PROG_UPPER_HALF_WORD_STORE = """
    ; Program 4: word store sw into upper half (offset +4, D-041 + D-045)
    li r1, 0x410
    st r0, 0(r1)
    li r2, 0x11223
    li r3, 12
    shl r2, r2, r3          ; 0x11223000
    li r4, 0x456
    add r2, r2, r4          ; 0x11223456
    sw r2, 0(r1)            ; lower half [31:0] = 0x11223456
    li r5, 0x55667
    shl r5, r5, r3          ; 0x55667000
    li r6, 0x89a
    add r5, r5, r6          ; 0x5566789a
    sw r5, 4(r1)            ; upper half [63:32] = 0x5566789a
    ld r7, 0(r1)            ; expect 0x5566789a11223456
    lb r8, 4(r1)            ; expect 0x9a
    lb r9, 7(r1)            ; expect 0x55
    add r10, r8, r9         ; 0xef
    li r14, 0x101
    li r15, 20
    shl r14, r14, r15
    li r15, 0x5555
    st r15, 0(r14)
"""

PROG_UART_TIMER_MMIO = """
    ; Program 5: UART TX (0x10000000) + CLINT timer MMIO (mtimecmp 0x2004000, mtime 0x200bff8)
    li r1, 0x100
    li r2, 20
    shl r1, r1, r2          ; r1 = 0x10000000 (UART TX)
    li r3, 0x4f             ; 'O'
    sb r3, 0(r1)
    li r3, 0x4b             ; 'K'
    sb r3, 0(r1)
    li r3, 0x0a             ; '\\n'
    sb r3, 0(r1)

    ; CLINT mtimecmp write + readback
    li r4, 0x2004
    li r5, 12
    shl r4, r4, r5          ; r4 = 0x02004000 (mtimecmp)
    li r6, 0x12345
    st r6, 0(r4)
    ld r7, 0(r4)            ; read back mtimecmp == 0x12345

    ; CLINT mtime monotonic read check
    li r8, 0x200b
    shl r8, r8, r5          ; r8 = 0x0200b000
    ld r9, 0xff8(r8)        ; t1 = mtime at 0x0200bff8
    add r10, r7, r6         ; burn cycles
    add r10, r10, r6
    ld r11, 0xff8(r8)       ; t2 = mtime at 0x0200bff8
    cmp r12, r11, r9        ; must be +1 (t2 > t1)

    ; Finisher PASS
    li r14, 0x101
    shl r14, r14, r2        ; 0x10100000
    li r15, 0x5555
    sw r15, 0(r14)
"""

PROGRAMS = [
    ("arith_branches_shr", "bwm_soc", PROG_ARITH_BRANCHES_SHR, False),
    ("word_store_sw", "bwm_soc", PROG_WORD_STORE_SW, False),
    ("byte_lanes_sb_lb", "bwm_soc", PROG_BYTE_LANES_SB_LB, False),
    ("upper_half_word_store", "bwm_soc", PROG_UPPER_HALF_WORD_STORE, False),
    ("uart_timer_mmio", "bwm_soc_priv", PROG_UART_TIMER_MMIO, True),
]


PROG_UNREAD_STORE_PROBE = """
    ; Planted store-corrupt probe: writes to unread RAM at 0x500 and halts without reading back
    li r1, 0x500
    li r2, 0x12345
    li r3, 8
    shl r2, r2, r3          ; 0x01234500
    li r4, 0x67
    add r2, r2, r4          ; 0x01234567
    sw r2, 0(r1)            ; unread 32-bit store at 0x500
    li r5, 0xab
    sb r5, 6(r1)            ; unread byte store at 0x506
    li r14, 0x101
    li r15, 20
    shl r14, r14, r15       ; 0x10100000 finisher
    li r15, 0x5555
    st r15, 0(r14)
"""


def _emit_lockstep_tb(top: str, mem_words: int = MEM_WORDS) -> str:
    """Emit Verilator C++ testbench with --public-flat-rw post-halt regfile and RAM snapshot dump."""
    return f"""// Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
// SPDX-License-Identifier: GPL-3.0-only
#include "V{top}.h"
#include "V{top}___024root.h"
#include "verilated.h"
#include <cstdio>
#include <cstdint>
int main(int argc, char **argv) {{
  Verilated::commandArgs(argc, argv);
  V{top} t;
  for (size_t z = 0; z < {mem_words}u; z++) t.rootp->{top}__DOT__ram[z] = 0ULL;
  FILE *f = fopen(argv[1], "rb");
  if (!f) {{ perror(argv[1]); return 2; }}
  uint64_t w; size_t i = 0;
  while (fread(&w, 8, 1, f) == 1) t.rootp->{top}__DOT__ram[i++] = w;
  fclose(f);
  t.rstn = 0;
  for (uint64_t cyc = 0; cyc < 200000000ULL && !t.done; cyc++) {{
    if (cyc > 4) t.rstn = 1;
    t.clk = 0; t.eval(); t.clk = 1; t.eval();
    if (t.uart_valid) putchar(t.uart_byte);
    if (t.rootp->{top}__DOT__trace_valid)
      fprintf(stderr, "%016llx %08x %u %016llx\\n", (unsigned long long) t.rootp->{top}__DOT__trace_pc,
              (unsigned) t.rootp->{top}__DOT__trace_word, (unsigned) t.rootp->{top}__DOT__trace_rd,
              (unsigned long long) t.rootp->{top}__DOT__trace_value);
  }}
  if (argc >= 3) {{
    FILE *sf = fopen(argv[2], "wb");
    if (!sf) {{ perror(argv[2]); return 3; }}
    uint64_t regs_out[16];
    for (size_t r = 0; r < 16; r++) regs_out[r] = (uint64_t) t.rootp->{top}__DOT__core__DOT__regs[r];
    if (fwrite(regs_out, sizeof(uint64_t), 16, sf) != 16) {{ fclose(sf); return 4; }}
    for (size_t k = 0; k < {mem_words}u; k++) {{
      uint64_t word = (uint64_t) t.rootp->{top}__DOT__ram[k];
      if (fwrite(&word, sizeof(uint64_t), 1, sf) != 1) {{ fclose(sf); return 5; }}
    }}
    fclose(sf);
  }}
  return t.done ? t.exit_code : 124;
}}
"""


def build_verilator_sim(
    d: Path,
    priv_soc: bool = False,
    soc_patch: Callable[[str], str] | None = None,
    mdir_name: str | None = None,
) -> Path:
    m = isa.derive("bwm")
    g = gen_wmcore.CoreGen(m)
    if priv_soc:
        top = "bwm_soc_priv"
        core_sv = d / "bwm_core_priv.sv"
        soc_sv = d / "bwm_soc_priv.sv"
        tb_cpp = d / "tb_priv.cpp"
        core_sv.write_text(g.emit_core_priv())
        soc_text = g.emit_soc_priv()
        if soc_patch is not None:
            soc_text = soc_patch(soc_text)
        soc_sv.write_text(soc_text)
        tb_cpp.write_text(_emit_lockstep_tb(top))
        mdir = d / (mdir_name or "obj_priv")
    else:
        top = "bwm_soc"
        core_sv = d / "bwm_core.sv"
        soc_sv = d / (f"{mdir_name}_bwm_soc.sv" if mdir_name else "bwm_soc.sv")
        tb_cpp = d / "tb.cpp"
        core_sv.write_text(g.emit_core())
        soc_text = g.emit_soc()
        if soc_patch is not None:
            soc_text = soc_patch(soc_text)
        soc_sv.write_text(soc_text)
        tb_cpp.write_text(_emit_lockstep_tb(top))
        mdir = d / (mdir_name or "obj_base")

    cmd = [
        "verilator",
        "--cc",
        "--exe",
        "--build",
        "--public-flat-rw",
        "-j",
        "3",
        "-Wno-fatal",
        "-Wno-lint",
        "--top-module",
        top,
        "--Mdir",
        str(mdir),
        str(core_sv),
        str(soc_sv),
        str(tb_cpp),
        "-o",
        "sim",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Verilator build failed for {top}:\n{r.stdout}\n{r.stderr}")
    return mdir / "sim"


def parse_rtl_trace(stderr_text: str) -> list[TraceEntry]:
    entries = []
    for line in stderr_text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 4:
            continue
        entries.append(
            TraceEntry(
                pc=int(parts[0], 16),
                word=int(parts[1], 16),
                rd=int(parts[2], 10),
                val=int(parts[3], 16),
            )
        )
    return entries


def run_iss_program(m: dict, image: bytes, with_clint: bool, max_steps: int = 10000) -> LockstepMachine:
    mach = LockstepMachine(m, mem_bytes=1 << 16, with_clint=with_clint)
    iss.load(mach, image, base=0)
    for _ in range(max_steps):
        if mach.halted:
            break
        mach.step_traced()
    if not mach.halted:
        raise RuntimeError(f"ISS did not halt within {max_steps} steps")
    return mach


def compare_program(
    name: str,
    soc_name: str,
    asm_text: str,
    with_clint: bool,
    sim_bin: Path,
    work_dir: Path,
) -> ProgramResult:
    m = isa.derive("bwm")
    image, _ = iss.assemble(m, asm_text, base=0)
    # Pad image to 8-byte multiple so tb.cpp fread(&w, 8, 1, f) loads every instruction
    padded = image + (b"\x00" * ((8 - len(image) % 8) % 8))
    bin_path = work_dir / f"{name}.bin"
    bin_path.write_bytes(padded)

    snap_path = work_dir / f"{name}.snap"
    mach = run_iss_program(m, image, with_clint=with_clint)
    proc = subprocess.run([str(sim_bin), str(bin_path), str(snap_path)], capture_output=True, timeout=60)
    rtl_uart = proc.stdout.decode("latin1")
    iss_uart = mach.uart_bytes.decode("latin1")
    rtl_trace = parse_rtl_trace(proc.stderr.decode("latin1"))
    iss_trace = mach.trace

    mismatches = 0
    details: list[str] = []
    rtl_mtimes: list[int] = []

    n_cmp = max(len(rtl_trace), len(iss_trace))
    for idx in range(n_cmp):
        if idx >= len(rtl_trace):
            mismatches += 1
            ie = iss_trace[idx]
            if len(details) < 12:
                details.append(f"step {idx}: RTL missing (stopped early); ISS pc={ie.pc:#x} op={ie.op} rd=r{ie.rd} val={ie.val:#x}")
            continue
        if idx >= len(iss_trace):
            mismatches += 1
            re_ = rtl_trace[idx]
            if len(details) < 12:
                details.append(f"step {idx}: ISS missing; RTL pc={re_.pc:#x} word={re_.word:#x} rd=r{re_.rd} val={re_.val:#x}")
            continue

        re_ = rtl_trace[idx]
        ie = iss_trace[idx]
        step_bad = False
        if re_.pc != ie.pc or re_.word != ie.word or re_.rd != ie.rd:
            step_bad = True
        elif ie.op in STORE_OPS or ie.op in BRANCH_OPS:
            # Stores do not write a destination register; branches trace rd=0, val=0
            if ie.op in BRANCH_OPS and re_.val != 0:
                step_bad = True
        elif ie.mmio_mtime:
            # Cycle-accurate RTL mtime differs in absolute count from ISS; verify >0 and monotonic
            rtl_mtimes.append(re_.val)
            if re_.val == 0 or (len(rtl_mtimes) >= 2 and rtl_mtimes[-1] <= rtl_mtimes[-2]):
                step_bad = True
        else:
            if ie.rd != 0 and re_.val != ie.val:
                step_bad = True

        if step_bad:
            mismatches += 1
            if len(details) < 12:
                details.append(
                    f"step {idx} ({ie.op}): RTL(pc={re_.pc:#x} w={re_.word:#010x} rd={re_.rd} val={re_.val:#018x}) "
                    f"!= ISS(pc={ie.pc:#x} w={ie.word:#010x} rd={ie.rd} val={ie.val:#018x})"
                )

    # Post-halt register file and RAM snapshot comparison via --public-flat-rw (DA3-MAJ-03)
    reg_mismatches = 0
    ram_mismatches = 0
    expected_snap_bytes = (16 + MEM_WORDS) * 8
    if not snap_path.exists() or snap_path.stat().st_size != expected_snap_bytes:
        mismatches += 1
        details.append(f"Snapshot missing or wrong size: {snap_path}")
    else:
        snap_raw = snap_path.read_bytes()
        rtl_regs = struct.unpack_from("<16Q", snap_raw, 0)
        rtl_ram = struct.unpack_from(f"<{MEM_WORDS}Q", snap_raw, 16 * 8)

        mtime_regs: set[int] = set()
        for ie in iss_trace:
            if ie.op not in STORE_OPS and ie.op not in BRANCH_OPS and ie.rd != 0:
                if ie.mmio_mtime:
                    mtime_regs.add(ie.rd)
                else:
                    mtime_regs.discard(ie.rd)

        for r in range(16):
            iss_r = 0 if r == 0 else (mach.reg[r] & MASK64)
            if r in mtime_regs:
                if rtl_regs[r] == 0:
                    reg_mismatches += 1
                    mismatches += 1
                    if len(details) < 16:
                        details.append(f"reg r{r} (mtime): RTL=0 expected > 0")
            elif rtl_regs[r] != iss_r:
                reg_mismatches += 1
                mismatches += 1
                if len(details) < 16:
                    details.append(f"reg r{r}: RTL={rtl_regs[r]:#018x} != ISS={iss_r:#018x}")

        for widx in range(MEM_WORDS):
            iss_w = int.from_bytes(mach.mem[8 * widx : 8 * widx + 8], "little")
            if rtl_ram[widx] != iss_w:
                ram_mismatches += 1
                mismatches += 1
                if len(details) < 16:
                    details.append(
                        f"RAM[{8 * widx:#06x}]: RTL={rtl_ram[widx]:#018x} != ISS={iss_w:#018x}"
                    )

    uart_ok = rtl_uart == iss_uart
    if not uart_ok:
        details.append(f"UART mismatch: RTL={rtl_uart!r} != ISS={iss_uart!r}")

    iss_exit = mach.exit_code if mach.exit_code is not None else -1
    exit_ok = proc.returncode == iss_exit == 0
    if not exit_ok:
        details.append(f"Exit code mismatch/nonzero: RTL={proc.returncode}, ISS={iss_exit}")

    passed = (mismatches == 0) and uart_ok and exit_ok
    return ProgramResult(
        name=name,
        soc=soc_name,
        rtl_steps=len(rtl_trace),
        iss_steps=len(iss_trace),
        mismatches=mismatches,
        rtl_exit=proc.returncode,
        iss_exit=iss_exit,
        rtl_uart=rtl_uart,
        iss_uart=iss_uart,
        passed=passed,
        details=details,
        reg_mismatches=reg_mismatches,
        ram_mismatches=ram_mismatches,
    )


def verify_planted_store_fault(work_dir: Path, sim_base: Path) -> tuple[ProgramResult, ProgramResult]:
    """Prove that unread RAM store corruption is caught by post-halt snapshot comparison (DA3-MAJ-03)."""
    clean_res = compare_program(
        "unread_store_clean", "bwm_soc", PROG_UNREAD_STORE_PROBE, False, sim_base, work_dir
    )

    def _corrupt_store(soc_text: str) -> str:
        target = "ram[dmem_addr >> 3][8*i +: 8] <= dmem_wdata[8*i +: 8];"
        corrupted = "ram[dmem_addr >> 3][8*i +: 8] <= dmem_wdata[8*i +: 8] ^ 8'hff;"
        if target not in soc_text:
            raise RuntimeError("Planted store fault anchor not found in bwm_soc")
        return soc_text.replace(target, corrupted, 1)

    sim_fault = build_verilator_sim(
        work_dir, priv_soc=False, soc_patch=_corrupt_store, mdir_name="obj_store_fault"
    )
    fault_res = compare_program(
        "unread_store_fault", "bwm_soc", PROG_UNREAD_STORE_PROBE, False, sim_fault, work_dir
    )
    return clean_res, fault_res


def _dir_allows_exec(directory: Path) -> bool:
    """Return True if executables can be run from directory (not mounted noexec)."""
    probe: Path | None = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".exec_probe_", dir=str(directory))
        probe = Path(name)
        try:
            os.write(fd, b"#!/bin/sh\nexit 0\n")
        finally:
            os.close(fd)
        os.chmod(probe, 0o700)
        r = subprocess.run([str(probe)], capture_output=True, timeout=10)
        return r.returncode == 0
    except OSError:
        return False
    finally:
        if probe is not None:
            try:
                probe.unlink(missing_ok=True)
            except OSError:
                pass


def _select_exec_tmpdir() -> str:
    """Choose an executable temporary directory, falling back to ROOT/.cache/tmp if TMPDIR is noexec."""
    candidate = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    if _dir_allows_exec(candidate):
        return str(candidate)
    fallback = ROOT / ".cache" / "tmp"
    fallback.mkdir(parents=True, exist_ok=True)
    return str(fallback)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="B-10 Verilator lockstep harness for bwm vs iss.py")
    ap.add_argument("--json", type=Path, help="Write JSON report to path")
    ap.add_argument("--only", nargs="*", help="Run only named programs")
    ap.add_argument(
        "--check-planted-store-fault",
        action="store_true",
        help="Also prove that a planted unread-store RAM corruption is caught",
    )
    args = ap.parse_args(argv)

    selected = [p for p in PROGRAMS if not args.only or p[0] in args.only]
    if not selected:
        print("No matching programs selected", file=sys.stderr)
        return 2

    need_base = any(not p[3] for p in selected) or args.check_planted_store_fault
    need_priv = any(p[3] for p in selected)

    tmp_root = _select_exec_tmpdir()
    results: list[ProgramResult] = []
    planted_ok = True
    with tempfile.TemporaryDirectory(prefix="lockstep_bwm_", dir=tmp_root) as td:
        d = Path(td)
        sim_base = build_verilator_sim(d, priv_soc=False) if need_base else None
        sim_priv = build_verilator_sim(d, priv_soc=True) if need_priv else None

        for name, soc_name, asm_text, with_clint in selected:
            sim_bin = sim_priv if with_clint else sim_base
            assert sim_bin is not None
            res = compare_program(name, soc_name, asm_text, with_clint, sim_bin, d)
            results.append(res)

        planted_pair: tuple[ProgramResult, ProgramResult] | None = None
        if args.check_planted_store_fault:
            assert sim_base is not None
            planted_pair = verify_planted_store_fault(d, sim_base)

    print(f"{'program':<24} {'soc':<13} {'rtl':>4} {'iss':>4} {'mismatch':>8} {'reg':>4} {'ram':>4} {'rtl_rc':>6} {'iss_rc':>6} {'status':<6}")
    for r in results:
        st = "PASS" if r.passed else "FAIL"
        print(
            f"{r.name:<24} {r.soc:<13} {r.rtl_steps:>4} {r.iss_steps:>4} {r.mismatches:>8} "
            f"{r.reg_mismatches:>4} {r.ram_mismatches:>4} {r.rtl_exit:>6} {r.iss_exit:>6} {st:<6}"
        )
        for line in r.details:
            print(f"  ! {line}")

    if planted_pair is not None:
        clean_r, fault_r = planted_pair
        caught = (clean_r.passed and not fault_r.passed and fault_r.ram_mismatches > 0)
        planted_ok = caught
        print(
            f"planted_store_fault      clean_pass={clean_r.passed} "
            f"fault_pass={fault_r.passed} fault_ram_mismatches={fault_r.ram_mismatches} "
            f"status={'CAUGHT' if caught else 'MISSED'}"
        )
        for line in fault_r.details:
            print(f"  ! {line}")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps([asdict(r) for r in results], indent=2) + "\n")

    return 0 if (all(r.passed for r in results) and planted_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
