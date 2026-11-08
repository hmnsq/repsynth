# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Item F, dynamic linking (written, not run). Text checks of the generated binutils, GCC and glibc pieces, and
arithmetic checks of the pc-relative sequence and the PLT encodings against the family's own encoder (isa.encode).
The real proof is the laptop run: lanes/wmlinux.py bwm --step userland, then the boot with /usr/bin/dyncheck.
Run: python3 -m unittest tests/isb/test_dynlink.py -v"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gen/isb"), str(ROOT / "gen/isb/binutils"), str(ROOT / "gen/os")]
import isa  # noqa: E402
import contract  # noqa: E402
import glibc_port  # noqa: E402


class DynLink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/binutils/gen_binutils.py")], check=True)
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        cls.out = ROOT / "gen/isb/binutils/out/bwm"

    def test_backend_hooks_in_elf64_only(self):
        e64 = (self.out / "bfd/elf64-bwm.c").read_text()
        for hook in ("check_relocs", "adjust_dynamic_symbol", "late_size_sections", "relocate_section",
                     "finish_dynamic_symbol", "finish_dynamic_sections", "link_hash_table_create"):
            self.assertIn(f"bwm_{hook}", e64)
        self.assertIn('"/lib/ld-linux-bwm.so.1"', e64)
        self.assertNotIn("bwm_relocate_section", (self.out / "bfd/elf32-bwm.c").read_text())

    def test_relocation_numbers_unique_and_ordered(self):
        h = (self.out / "include/elf/bwm.h").read_text()
        nums = [int(x) for x in re.findall(r"RELOC_NUMBER \(R_BWM_\w+, (\d+)\)", h)]
        self.assertEqual(nums, list(range(len(nums))))
        self.assertIn("R_BWM_JUMP_SLOT, 18", h)

    def test_no_manual_steps_and_headers_edited(self):
        import json
        p = json.loads((self.out / "patches.json").read_text())
        self.assertEqual(p["manual"], [])
        files = {i["file"] for i in p["insertions"]}
        for f in ("bfd/bfd-in2.h", "bfd/libbfd.h", "bfd/config.bfd", "opcodes/disassemble.c", "ld/configure.tgt", "ld/Makefile.am"):
            self.assertIn(f, files)
        self.assertTrue((self.out / "ld/emulparams/bwmelf64linux.sh").exists())

    def test_pcrel_split(self):
        """la.pc: HI at P, LO at P+12, L = P+24; (hi << 22) + lo + L == target for both anchors' formulas."""
        for P, S in ((0x10000, 0x20000), (0x7fff0000, 0x1000), (0x400000, 0x123456789)):
            d_hi = S - (P + 24)
            d_lo = S - ((P + 12) + 12)
            self.assertEqual(d_hi, d_lo)
            lo = ((d_hi & 0x3FFFFF) ^ 0x200000) - 0x200000
            hi = (d_hi - lo) >> 22
            self.assertEqual((hi << 22) + lo + (P + 24), S)

    def test_plt_words_match_family_encoder(self):
        m = isa.derive("bwm")
        ops = {i["name"]: i["opcode"] for i in m["instructions"]}
        enc_j = lambda op, rd, imm: (op << 26) | (rd << 22) | (imm & 0x3FFFFF)  # noqa: E731
        enc_r = lambda op, rd, ra, rb: (op << 26) | (rd << 22) | (ra << 18) | (rb << 14)  # noqa: E731
        self.assertEqual(enc_j(ops["li"], 11, 22), isa.encode(m, "li", rd=11, imm=22))
        self.assertEqual(enc_r(ops["shl"], 7, 7, 11), isa.encode(m, "shl", rd=7, ra=7, rb=11))
        self.assertEqual(enc_r(ops["add"], 7, 7, 11), isa.encode(m, "add", rd=7, ra=7, rb=11))

    def test_gcc_pic_and_linux(self):
        md = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.md").read_text()
        self.assertIn("la%A1\t%0, %1", md)
        self.assertIn('(define_insn "tls_ie"', md)
        cc = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.cc").read_text()
        self.assertIn('fputs (".got", f);', cc)
        lh = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/linux.h").read_text()
        self.assertIn('"/lib/ld-linux-bwm.so.1"', lh)

    def test_glibc_loader(self):
        f = glibc_port.glibc_port(contract.machine_contract("bwm"))
        d = f["sysdeps/bwm/dl-machine.h"]
        for s in ("elf_machine_rela (", "RTLD_START", "_GLOBAL_OFFSET_TABLE_[0]", "__ehdr_start", "R_BWM_TPREL64"):
            self.assertIn(s, d)
        self.assertIn("la.got r1, main", f["sysdeps/bwm/start.S"])
        self.assertIn("sysdeps/bwm/dl-tls.h", f)


if __name__ == "__main__":
    unittest.main()
