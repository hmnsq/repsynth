# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""G0 paired tests (written, not run). Run: python3 -m unittest tests/os/test_contract.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/os"))
import contract  # noqa: E402
import isa  # noqa: E402


class Contract(unittest.TestCase):
    def test_complete_for_both(self):
        for n in ("bwm", "twm"):
            mc = contract.machine_contract(n)
            self.assertEqual(contract.validate_contract(mc), [], n)
            self.assertEqual(mc["page"]["bytes"], 4096)
            self.assertEqual(mc["csrs"]["epc"], 0x341)

    def test_planted_missing_csr(self):
        mc = contract.machine_contract("bwm")
        del mc["csrs"]["tvec"]
        self.assertIn("csrs: missing tvec", contract.validate_contract(mc))

    def test_dialect(self):
        d = contract.asm_dialect(contract.machine_contract("twm"))
        self.assertEqual(d["load"].format(rd=1, off=8, base=14), "ld r1, 8(r14)")
        self.assertEqual(d["ret"], "jalr r0, 0(r15)")


class ElfMachine(unittest.TestCase):
    """The ELF machine number agrees across binutils, Linux and glibc (found by configuring glibc 2.41)."""
    def test_same_number_everywhere(self):
        sys.path.insert(0, str(ROOT / "gen/isb/binutils"))
        import gen_binutils
        for n in ("bwm", "twm"):
            mc = contract.machine_contract(n)
            self.assertEqual(mc["elf_machine"], gen_binutils.EM_BASE + sorted(isa.instances()).index(n))
            sys.path.insert(0, str(ROOT / "gen/os"))
            import ports
            self.assertIn(f"#define EM_{n.upper()} 0x{mc['elf_machine']:04X}", ports.linux_arch(mc)[f"arch/{n}/include/asm/elf.h"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
