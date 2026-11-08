# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""D-006 paired tests (written, not run). Text checks of the regenerated ports; the real proof is a link with data
above 4 MiB on a built <m>-elf toolchain (docs/release-0.3.3/CODEX_TASKS.md C3).
Run: python3 -m unittest tests/isb/test_d006.py -v"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/os"))


class D006(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/binutils/gen_binutils.py")], check=True)
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)

    def test_li_never_reloc32(self):
        for m in ("bwm", "twm"):
            tc = (ROOT / f"gen/isb/binutils/out/{m}/gas/config/tc-{m}.c").read_text()
            M = m.upper()
            self.assertIn(f"op->format == {M}_FMT_J ? BFD_RELOC_{M}_LI22 : BFD_RELOC_32", tc)
            self.assertIn('if (!strcmp (name, "la"))', tc)
            self.assertIn('"%hi22("', tc)
            self.assertIn("r11 is the assembler temporary", tc)

    def test_relocs_and_elf64(self):
        m, M = "bwm", "BWM"
        h = (ROOT / f"gen/isb/binutils/out/{m}/include/elf/{m}.h").read_text()
        for r in ("LI22, 4", "HI22, 5", "LO22, 6"):
            self.assertIn(f"R_{M}_{r}", h)
        e64 = (ROOT / f"gen/isb/binutils/out/{m}/bfd/elf64-{m}.c").read_text()
        self.assertIn("elf64-target.h", e64)
        self.assertIn(f"{m}_elf64_le_vec", e64)
        self.assertIn(f"{m}_li22_reloc", e64)

    def test_hi_lo_split(self):
        """The split used by the assembler and BFD: value == (hi << 22) + lo with lo signed 22-bit."""
        for v in (0, 1, 0x1FFFFF, 0x200000, 0x3FFFFF, 0x400000, 0x123456789, (1 << 43) - 1):
            lo = ((v & 0x3FFFFF) ^ 0x200000) - 0x200000
            hi = (v - lo) >> 22
            self.assertEqual((hi << 22) + lo, v)
            self.assertTrue(-(1 << 21) <= lo < (1 << 21) and -(1 << 21) <= hi < (1 << 21))

    def test_gcc_la_and_r11(self):
        md = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.md").read_text()
        h = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.h").read_text()
        self.assertIn("la%A1\t%0, %1", md)
        self.assertIn("{ 1,0,0,0,0,0,0,0,0,0,1,1,0,0,1,0, 1,1 }", h)

    def test_ports_use_la_for_symbols(self):
        import contract
        import ports
        mc = contract.machine_contract("bwm")
        self.assertIn("la r14, init_thread_union", ports.linux_arch(mc)["arch/bwm/kernel/head.S"])
        self.assertIn("la r1, TRAPFRAME", ports.xv6_port(mc)["kernel/trampoline.S"])


class Tls(D006):
    """Gap 5: local-exec TLS (written, not run). Real test: CODEX_TASKS.md C4 (__thread int x; TPREL relocations)."""
    def test_tls_text(self):
        tc = (ROOT / "gen/isb/binutils/out/bwm/gas/config/tc-bwm.c").read_text()
        self.assertIn('!strcmp (name, "la.tls")', tc)
        self.assertIn('emit_word ("add", rd, rd, 10, NULL, 0)', tc)
        h = (ROOT / "gen/isb/binutils/out/bwm/include/elf/bwm.h").read_text()
        self.assertIn("R_BWM_TPREL_HI22, 7", h)
        md = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.md").read_text()
        self.assertIn('(define_insn "tls_le"', md)
        cc = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.cc").read_text()
        self.assertIn("#define TARGET_HAVE_TLS true", cc)


if __name__ == "__main__":
    unittest.main()
