# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""G1 priv_rtl and G2 paired tests (written, not run). Text checks here; the Verilator runs (csrrw readback, trap on
ecall, mret round trip, page walk of a handmade table) are round-4 tasks for a peer, listed in tests/registry.yaml.
Run: python3 -m unittest tests/isb/test_priv_rtl.py -v"""
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "gen/isb/core"))
import isa  # noqa: E402
import priv  # noqa: E402
import priv_rtl  # noqa: E402
import gen_wmcore  # noqa: E402


class PrivRtl(unittest.TestCase):
    def test_csr_unit_has_every_number(self):
        for n in ("bwm", "twm"):
            p, m = priv.derive_priv(n), isa.derive(n)
            t = priv_rtl.emit_csr_unit(p, m)
            self.assertIn(f"module {n}_csr", t)
            for c in p["priv"]["csrs"]:
                self.assertIn(f"12'h{c['number']:03X}:", t)

    def test_mmu_walk_parameters(self):
        p, m = priv.derive_priv("bwm"), isa.derive("bwm")
        t = priv_rtl.emit_mmu(p, m)
        self.assertIn("module bwm_mmu", t)
        self.assertIn("level <= 2'd2", t)
        self.assertIn("satp[63:60] == 4'd8", t)

    def test_integrated_core_decodes_every_privileged_opcode(self):
        for n in ("bwm", "twm"):
            m = isa.derive(n)
            p = priv.derive_priv(n)
            t = priv_rtl.integrate_core(gen_wmcore.CoreGen(m).emit_core(), p)
            for i in p["instructions"]:
                if i.get("privileged"):
                    self.assertIn(f"6'd{i['opcode']}: begin kind = K_PRIV; op = OP_{i['name'].upper()};", t)
            self.assertIn(f"{n}_csr u_csr", t)
            self.assertIn(f"{n}_mmu u_mmu", t)
            self.assertIn("input logic irq_timer, input logic irq_ext", t)   # changed in phase 5 (DES-WM-RTL-101)

    def test_core_body_uses_mmu_side_port(self):
        m = isa.derive("bwm")
        t = priv_rtl.integrate_core(gen_wmcore.CoreGen(m).emit_core(), priv.derive_priv("bwm"))
        body = t.split("// RC2 privileged integration")[1]
        self.assertNotRegex(body.split("bwm_mmu u_mmu")[1].split(");", 1)[1], r"\bdmem_valid <=")

    def test_missing_anchor_raises(self):
        with self.assertRaises(ValueError):
            priv_rtl.integrate_core("module x; endmodule", priv.derive_priv("bwm"))

    def test_emit_core_priv_has_three_modules(self):
        t = gen_wmcore.CoreGen(isa.derive("bwm")).emit_core_priv()
        self.assertEqual(len(re.findall(r"^module ", t, re.M)), 3)


class SocPriv(unittest.TestCase):
    """Gap 2 (written, not run)."""
    def test_clint_in_soc(self):
        for n in ("bwm", "twm"):
            t = gen_wmcore.CoreGen(isa.derive(n)).emit_soc_priv()
            self.assertIn(f"module {n}_soc_priv", t)
            self.assertIn("assign irq_timer = mtime >= mtimecmp;", t)   # changed in phase 5 (DES-WM-RTL-101)
            self.assertIn("64'h2004000", t)
            self.assertIn("64'h200bff8", t)


class FetchTranslation(unittest.TestCase):
    """D-004 (written, not run): one-entry ITLB filled by a probe of the walker; lint with
    verilator --lint-only --top-module bwm_soc_priv passed on 8 November (a syntax check, not a test)."""
    def test_itlb_and_probe(self):
        t = gen_wmcore.CoreGen(isa.derive("bwm")).emit_core_priv()
        self.assertIn("assign imem_addr = fetch_xlate ? {itlb_ppn, pc[11:0]} : pc;", t)
        self.assertIn("else if (ifill) begin", t)
        self.assertIn(".c_probe(c_dmem_probe)", t)
        self.assertIn("c_probe ? 64'd12", t)
        self.assertIn("st <= c_probe ? S_PDONE : S_ACCESS;", t)


if __name__ == "__main__":
    unittest.main()


def test_irq_priority_matches_qemu():
    """Verifies: emit_irq_inputs | Design: DES-WM-RTL-101 | MRD WMS-01, HDL-09

    Behaviour checked: two core inputs, irq_timer and irq_ext, setting ip.MTIP and ip.MEIP; the trap logic takes 11 before 7.
    Command: python3 -m pytest tests/isb/test_priv_rtl.py::test_irq_priority_matches_qemu
    """
    import priv_qemu_target

    assert shutil.which("verilator"), "verilator is required to simulate bwm_csr interrupt priority"

    # Cross-check RTL and QEMU specifications agree on bit positions and 11-before-7 priority.
    for n in ("bwm", "twm"):
        p = priv.derive_priv(n)
        rtl_irq = priv_rtl.emit_irq_inputs(p)
        qemu_irq = priv_qemu_target.emit_exec_interrupt(p)
        assert "64'd11" in rtl_irq and "64'd7" in rtl_irq
        assert rtl_irq.index("64'd11") < rtl_irq.index("64'd7")
        assert "11ULL" in qemu_irq and "7ULL" in qemu_irq
        assert qemu_irq.index("11ULL") < qemu_irq.index("7ULL")

    p = priv.derive_priv("bwm")
    m = isa.derive("bwm")
    csr_sv = priv_rtl.emit_csr_unit(p, m)

    tb_cpp = r"""#include "Vbwm_csr.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>

static void tick(Vbwm_csr &d) {
  d.clk = 0; d.eval();
  d.clk = 1; d.eval();
}

static void csr_write(Vbwm_csr &d, uint16_t num, uint64_t val) {
  d.csr_sel = 1; d.csr_we = 1; d.csr_op = 0; d.csr_num = num; d.csr_wdata = val;
  tick(d);
  d.csr_sel = 0; d.csr_we = 0; d.eval();
}

static uint64_t csr_read(Vbwm_csr &d, uint16_t num) {
  d.csr_sel = 1; d.csr_we = 0; d.csr_op = 1; d.csr_num = num; d.csr_wdata = 0;
  d.eval();
  uint64_t v = d.csr_rdata;
  d.csr_sel = 0; d.eval();
  return v;
}

int main(int argc, char **argv) {
  Verilated::commandArgs(argc, argv);
  Vbwm_csr d;
  d.rstn = 0; d.csr_sel = 0; d.csr_we = 0; d.csr_op = 0; d.csr_num = 0; d.csr_wdata = 0;
  d.trap = 0; d.trap_cause = 0; d.trap_tval = 0; d.trap_pc = 0; d.mret = 0;
  d.irq_timer = 0; d.irq_ext = 0; d.mtime = 0;
  tick(d); tick(d);
  d.rstn = 1; tick(d);

  const uint64_t CAUSE_EXT = (1ULL << 63) | 11ULL;
  const uint64_t CAUSE_TMR = (1ULL << 63) | 7ULL;

  // Exhaustive 32-case truth table matching QEMU emit_exec_interrupt priority.
  for (int mie = 0; mie <= 1; ++mie) {
    for (int mtie = 0; mtie <= 1; ++mtie) {
      for (int meie = 0; meie <= 1; ++meie) {
        csr_write(d, 0x300, mie ? (1ULL << 3) : 0ULL);
        csr_write(d, 0x304, (mtie ? (1ULL << 7) : 0ULL) | (meie ? (1ULL << 11) : 0ULL));
        for (int tmr = 0; tmr <= 1; ++tmr) {
          for (int ext = 0; ext <= 1; ++ext) {
            d.irq_timer = tmr;
            d.irq_ext = ext;
            d.eval();

            uint64_t want_ip = (tmr ? (1ULL << 7) : 0ULL) | (ext ? (1ULL << 11) : 0ULL);
            uint64_t got_ip = csr_read(d, 0x344);
            if (got_ip != want_ip) {
              fprintf(stderr, "ip mismatch: got 0x%llx want 0x%llx\n",
                      (unsigned long long)got_ip, (unsigned long long)want_ip);
              return 1;
            }

            uint64_t pending = want_ip & ((mtie ? (1ULL << 7) : 0ULL) | (meie ? (1ULL << 11) : 0ULL));
            int want_irq = (mie && pending != 0ULL) ? 1 : 0;
            if ((int)d.irq != want_irq) {
              fprintf(stderr, "irq mismatch (mie=%d mtie=%d meie=%d tmr=%d ext=%d): got %d want %d\n",
                      mie, mtie, meie, tmr, ext, (int)d.irq, want_irq);
              return 2;
            }
            if (want_irq) {
              uint64_t want_cause = (pending & (1ULL << 11)) ? CAUSE_EXT : CAUSE_TMR;
              if (d.irq_cause != want_cause) {
                fprintf(stderr, "cause mismatch (mie=%d mtie=%d meie=%d tmr=%d ext=%d): got 0x%llx want 0x%llx\n",
                        mie, mtie, meie, tmr, ext,
                        (unsigned long long)d.irq_cause, (unsigned long long)want_cause);
                return 3;
              }
            }
          }
        }
      }
    }
  }

  // Trap entry with both lines asserted takes external (11), then mret + clearing ext takes timer (7).
  csr_write(d, 0x300, 1ULL << 3);
  csr_write(d, 0x304, (1ULL << 7) | (1ULL << 11));
  d.irq_timer = 1;
  d.irq_ext = 1;
  d.eval();
  if (!d.irq || d.irq_cause != CAUSE_EXT) {
    fprintf(stderr, "expected external cause 11 first\n");
    return 4;
  }
  d.trap = 1; d.trap_cause = d.irq_cause; d.trap_tval = 0; d.trap_pc = 0x100;
  tick(d);
  d.trap = 0; d.eval();
  if (csr_read(d, 0x342) != CAUSE_EXT || d.irq != 0) {
    fprintf(stderr, "trap did not latch cause 11 or clear MIE\n");
    return 5;
  }

  // External serviced (irq_ext lowered), timer still asserted; mret restores MIE so timer (7) fires.
  d.irq_ext = 0;
  d.mret = 1;
  tick(d);
  d.mret = 0; d.eval();
  if (!d.irq || d.irq_cause != CAUSE_TMR) {
    fprintf(stderr, "expected timer cause 7 after external cleared and mret\n");
    return 6;
  }
  return 0;
}
"""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "bwm_csr.sv").write_text(csr_sv)
        (d / "tb.cpp").write_text(tb_cpp)
        subprocess.run(
            [
                "verilator", "--cc", "--exe", "--build", "-j", "3",
                "-Wno-fatal", "-Wno-lint",
                "--top-module", "bwm_csr",
                "--Mdir", str(d / "obj"),
                str(d / "bwm_csr.sv"), str(d / "tb.cpp"),
                "-o", "sim",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        run = subprocess.run([str(d / "obj" / "sim")], capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, f"bwm_csr IRQ priority simulation failed: {run.stderr}"


def test_fetch_translated():
    """Verifies: emit_itlb | Design: DES-WM-RTL-102 | MRD WMS-01

    Behaviour checked: a one-entry instruction TLB and a page-walker probe, so fetch is translated.
    Command: python3 -m pytest tests/isb/test_priv_rtl.py::test_fetch_translated
    """
    assert shutil.which("verilator"), "verilator is required to simulate translated fetch on bwm_soc_priv"

    p = priv.derive_priv("bwm")
    m = isa.derive("bwm")
    itlb_sv = priv_rtl.emit_itlb(p)
    assert "assign fetch_xlate = satp[63:60] == 4'd8;" in itlb_sv
    assert "assign ihit = itlb_v && itlb_vpn == pc[63:12];" in itlb_sv

    def enc(name: str, **kw) -> int:
        return isa.encode(p, name, **kw)

    # Flat RAM image (64 KiB covers entry 0x0000, trap 0x1000, decoy 0x2000, page tables 0x4000-0x6000,
    # translated target 0x8000, and non-executable decoy 0x9000).
    ram = bytearray(0xA000)

    def put_insns(addr: int, words: list[int]) -> None:
        for i, w in enumerate(words):
            struct.pack_into("<I", ram, addr + 4 * i, w)

    def put_u64(addr: int, val: int) -> None:
        struct.pack_into("<Q", ram, addr, val)

    UART_BASE = m["memory_map"]["uart"]["base"]   # 0x10000000
    EXIT_BASE = m["memory_map"]["exit"]["base"]   # 0x10100000
    PTE_V, PTE_R, PTE_W, PTE_X = 1, 2, 4, 8

    # Constants at 0x0200 (identity-mapped page 0).
    satp_val = (8 << 60) | (0x4000 >> 12)
    put_u64(0x0200, satp_val)
    put_u64(0x0208, UART_BASE)
    put_u64(0x0210, EXIT_BASE)
    put_u64(0x0218, 0x00013333)  # fail code 1 (decoy 0x2000 executed untranslated)
    put_u64(0x0220, 0x00023333)  # fail code 2 (non-executable 0x3000 executed)
    put_u64(0x0228, 0x00033333)  # fail code 3 (wrong trap cause or tval)

    # 3-level Sv39 page table: L2 at 0x4000, L1 at 0x5000, L0 at 0x6000.
    put_u64(0x4000 + 0 * 8, ((0x5000 >> 12) << 10) | PTE_V)
    put_u64(0x5000 + 0 * 8, ((0x6000 >> 12) << 10) | PTE_V)
    # 2 MiB superpage identity mapping 0x10000000..0x101FFFFF (UART and finisher).
    put_u64(0x5000 + (0x10000000 >> 21) * 8, ((0x10000000 >> 12) << 10) | PTE_V | PTE_R | PTE_W)
    # L0 leaf PTEs:
    put_u64(0x6000 + 0 * 8, ((0x0000 >> 12) << 10) | PTE_V | PTE_R | PTE_W | PTE_X)  # VA 0x0000 -> PA 0x0000
    put_u64(0x6000 + 1 * 8, ((0x1000 >> 12) << 10) | PTE_V | PTE_R | PTE_W | PTE_X)  # VA 0x1000 -> PA 0x1000
    put_u64(0x6000 + 2 * 8, ((0x8000 >> 12) << 10) | PTE_V | PTE_R | PTE_X)          # VA 0x2000 -> PA 0x8000
    put_u64(0x6000 + 3 * 8, ((0x9000 >> 12) << 10) | PTE_V | PTE_R)                  # VA 0x3000 -> PA 0x9000 (no X)

    # 0x0000: set tvec = 0x1000, enable Sv39 satp, jump to VA 0x2000.
    put_insns(0x0000, [
        enc("li", rd=1, imm=0x1000),
        enc("csrrw", rd=0, ra=1, imm=0x305),
        enc("ld", rd=2, ra=0, imm=0x200),
        enc("csrrw", rd=0, ra=2, imm=0x180),
        enc("li", rd=3, imm=0x2000),
        enc("jalr", rd=0, ra=3, imm=0),
    ])

    # 0x2000 (physical decoy): must never execute when VA 0x2000 is translated to PA 0x8000.
    put_insns(0x2000, [
        enc("ld", rd=4, ra=0, imm=0x210),
        enc("ld", rd=5, ra=0, imm=0x218),
        enc("sw", rd=5, ra=4, imm=0),
    ])

    # 0x8000 (translated physical page for VA 0x2000): emit "TLB" on UART, then jump to non-exec VA 0x3000.
    put_insns(0x8000, [
        enc("ld", rd=4, ra=0, imm=0x208),
        enc("li", rd=5, imm=ord("T")),
        enc("sb", rd=5, ra=4, imm=0),
        enc("li", rd=5, imm=ord("L")),
        enc("sb", rd=5, ra=4, imm=0),
        enc("li", rd=5, imm=ord("B")),
        enc("sb", rd=5, ra=4, imm=0),
        enc("li", rd=3, imm=0x3000),
        enc("jalr", rd=0, ra=3, imm=0),
    ])

    # 0x9000 (non-executable decoy for VA 0x3000): must never execute.
    put_insns(0x9000, [
        enc("ld", rd=4, ra=0, imm=0x210),
        enc("ld", rd=5, ra=0, imm=0x220),
        enc("sw", rd=5, ra=4, imm=0),
    ])

    # 0x1000 (trap handler): verify cause == 12 (fetch_page_fault) and tval == 0x3000, emit "F", exit 0.
    put_insns(0x1000, [
        enc("csrrs", rd=6, ra=0, imm=0x342),     # 0: r6 = cause
        enc("li", rd=7, imm=12),                 # 1: r7 = 12
        enc("bne", ra=6, rb=7, imm=10),          # 2 -> 12 (fail)
        enc("csrrs", rd=8, ra=0, imm=0x343),     # 3: r8 = tval
        enc("li", rd=9, imm=0x3000),             # 4: r9 = 0x3000
        enc("bne", ra=8, rb=9, imm=7),           # 5 -> 12 (fail)
        enc("ld", rd=4, ra=0, imm=0x208),        # 6: UART
        enc("li", rd=5, imm=ord("F")),           # 7: 'F'
        enc("sb", rd=5, ra=4, imm=0),            # 8: print 'F'
        enc("ld", rd=4, ra=0, imm=0x210),        # 9: EXIT
        enc("li", rd=5, imm=0x5555),             # 10: pass
        enc("sw", rd=5, ra=4, imm=0),            # 11: exit 0
        enc("ld", rd=4, ra=0, imm=0x210),        # 12 (fail): EXIT
        enc("ld", rd=5, ra=0, imm=0x228),        # 13: fail code 3
        enc("sw", rd=5, ra=4, imm=0),            # 14: exit 3
    ])

    g = gen_wmcore.CoreGen(m)
    core_priv_sv = g.emit_core_priv()
    soc_priv_sv = g.emit_soc_priv()
    tb_cpp = r"""#include "Vbwm_soc_priv.h"
#include "Vbwm_soc_priv___024root.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>

int main(int argc, char **argv) {
  Verilated::commandArgs(argc, argv);
  Vbwm_soc_priv t;
  FILE *f = fopen(argv[1], "rb");
  if (!f) { perror(argv[1]); return 2; }
  uint64_t w; size_t i = 0;
  while (fread(&w, 8, 1, f) == 1) t.rootp->bwm_soc_priv__DOT__ram[i++] = w;
  fclose(f);
  t.rstn = 0;
  for (uint64_t cyc = 0; cyc < 100000ULL && !t.done; ++cyc) {
    if (cyc > 4) t.rstn = 1;
    t.clk = 0; t.eval();
    t.clk = 1; t.eval();
    if (t.uart_valid) putchar(t.uart_byte);
  }
  return t.done ? t.exit_code : 124;
}
"""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "bwm_core_priv.sv").write_text(core_priv_sv)
        (d / "bwm_soc_priv.sv").write_text(soc_priv_sv)
        (d / "tb.cpp").write_text(tb_cpp)
        img = d / "fetch_xlate.bin"
        img.write_bytes(ram)
        subprocess.run(
            [
                "verilator", "--cc", "--exe", "--build", "--public-flat-rw", "-j", "3",
                "-Wno-fatal", "-Wno-lint",
                "--top-module", "bwm_soc_priv",
                "--Mdir", str(d / "obj"),
                str(d / "bwm_core_priv.sv"), str(d / "bwm_soc_priv.sv"), str(d / "tb.cpp"),
                "-o", "sim",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        run = subprocess.run([str(d / "obj" / "sim"), str(img)], capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, f"translated fetch simulation failed (rc={run.returncode}, stdout={run.stdout!r}, stderr={run.stderr!r})"
        assert run.stdout == "TLBF", f"expected UART output 'TLBF', got {run.stdout!r}"
