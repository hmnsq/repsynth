# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""G1 priv_qemu paired tests (written, not run). Run: python3 -m unittest tests/isb/test_priv_qemu.py -v"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import priv  # noqa: E402
import priv_qemu  # noqa: E402

MACHINES = ("bwm", "twm")


class PrivQemu(unittest.TestCase):
    def test_every_csr_once_in_read_switch(self):
        for n in MACHINES:
            p = priv.derive_priv(n)
            t = priv_qemu.emit_csr_c(p)
            read = t.split("_csr_write")[0]
            for c in p["priv"]["csrs"]:
                self.assertEqual(read.count(f"case 0x{c['number']:03X}:"), 1, c["name"])

    def test_read_only_csr_not_writable(self):
        p = priv.derive_priv("bwm")
        write = priv_qemu.emit_csr_c(p).split("_csr_write")[1]
        self.assertNotIn("case 0xC01:", write)

    def test_decode_opcodes_equal_allocation(self):
        for n in MACHINES:
            p = priv.derive_priv(n)
            alloc = priv.allocate_opcodes(priv.load(), __import__("isa").derive(n))
            lines = priv_qemu.emit_decode_lines(p).splitlines()
            self.assertEqual(len(lines), len(alloc))
            for line in lines:
                name, bits = line.split()[:2]
                self.assertEqual(int(bits, 2), alloc[name])
                bits = "".join(x for x in line.split()[1:] if not x.startswith("@"))
                self.assertEqual(len(bits) + (18 if "@i" in line else 0), 32)

    def test_one_trans_per_privileged_instruction(self):
        p = priv.derive_priv("bwm")
        t = priv_qemu.emit_trans_functions(p)
        names = [i["name"] for i in p["instructions"] if i.get("privileged")]
        self.assertEqual(sorted(re.findall(r"static bool trans_(\w+)\(", t)), sorted(names))

    def test_helper_names_match(self):
        p = priv.derive_priv("bwm")
        h, c = priv_qemu.emit_helpers(p)
        for name in re.findall(r"DEF_HELPER\w*\((\w+),", h):
            self.assertIn(f"helper_{name}(", c)
        self.assertIn("env->csr_epc = env->pc;", c)

    def test_tlb_fill_parameters(self):
        p = priv.derive_priv("bwm")
        t = priv_qemu.emit_tlb_fill(p)
        self.assertIn("levels=3", t)
        self.assertIn("page 4096", t)
        self.assertIn("#define PG_SHIFT 12", t)
        for cause in (12, 13, 15):
            self.assertIn(str(cause), t)

    def test_cpu_state_field_per_csr(self):
        p = priv.derive_priv("twm")
        t = priv_qemu.emit_cpu_state(p)
        for c in p["priv"]["csrs"]:
            self.assertIn(f"uint64_t csr_{c['name']};", t)
        self.assertIn("uint64_t mode;", t)


if __name__ == "__main__":
    unittest.main()
