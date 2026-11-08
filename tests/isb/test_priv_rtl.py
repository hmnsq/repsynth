# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""G1 priv_rtl and G2 paired tests (written, not run). Text checks here; the Verilator runs (csrrw readback, trap on
ecall, mret round trip, page walk of a handmade table) are round-4 tasks for a peer, listed in tests/registry.yaml.
Run: python3 -m unittest tests/isb/test_priv_rtl.py -v"""
import re
import sys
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
            self.assertIn("input logic timer_irq", t)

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
            self.assertIn("assign timer_irq = mtime >= mtimecmp;", t)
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
