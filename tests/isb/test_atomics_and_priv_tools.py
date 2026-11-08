# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""cas (RC2 draft) and the toolchain's knowledge of the privileged instructions (written, not run).
Run: python3 -m unittest tests/isb/test_atomics_and_priv_tools.py -v"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gen/isb"), str(ROOT / "gen/isb/core")]
import isa  # noqa: E402
import priv  # noqa: E402
import priv_qemu  # noqa: E402
import gen_wmcore  # noqa: E402


class Atomics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/binutils/gen_binutils.py")], check=True)
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)

    def test_cas_in_spec_and_allocated(self):
        p = priv.derive_priv("bwm")
        cas = [i for i in p["instructions"] if i["name"] == "cas"]
        self.assertEqual(len(cas), 1)
        self.assertEqual(cas[0]["format"], "R")

    def test_assembler_knows_privileged_instructions(self):
        opc = (ROOT / "gen/isb/binutils/out/bwm/opcodes/bwm-opc.c").read_text()
        for n in ("csrrw", "csrrs", "csrrc", "ecall", "ebreak", "mret", "wfi", "sfence", "cas"):
            self.assertIn(f'"{n}"', opc)

    def test_gcc_cas(self):
        md = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.md").read_text()
        self.assertIn('(define_expand "atomic_compare_and_swapdi"', md)
        self.assertIn("cas\t%0, %1, %2", md)

    def test_qemu_and_rtl_cas(self):
        p = priv.derive_priv("bwm")
        self.assertIn("helper_cas(", priv_qemu.emit_helpers(p)[1])
        self.assertIn("static bool trans_cas(DisasContext *ctx, arg_r *a)", priv_qemu.emit_trans_functions(p))
        t = gen_wmcore.CoreGen(isa.derive("bwm")).emit_core_priv()
        self.assertIn("OP_CAS: begin", t)
        self.assertIn("cas_phase == 2'd2", t)


if __name__ == "__main__":
    unittest.main()
