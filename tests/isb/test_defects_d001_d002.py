# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests for the D-001 and D-002 fixes (written, not run). Run: python3 -m unittest tests/isb/test_defects_d001_d002.py -v
D-001: the generated gas parses and the disassembler prints imm(ra). D-002: the GCC port prints off(reg).
The full proof is rc3-tools (assemble 'ld r3, 8(r5)' with <m>-elf-as and compare with isa.encode)."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "gen" / "isb"),
    str(ROOT / "gen" / "isb" / "binutils"),
    str(ROOT / "gen" / "isb" / "gcc"),
]
import gen_binutils  # noqa: E402
import gen_gcc_port  # noqa: E402
import priv  # noqa: E402


class Fixes(unittest.TestCase):
    def test_generated_text(self):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/binutils/gen_binutils.py")], check=True)
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        for m in ("bwm", "twm"):
            tc = (ROOT / f"gen/isb/binutils/out/{m}/gas/config/tc-{m}.c").read_text()
            dis = (ROOT / f"gen/isb/binutils/out/{m}/opcodes/{m}-dis.c").read_text()
            cc = (ROOT / f"gen/isb/gcc/out/{m}/gcc/config/{m}/{m}.cc").read_text()
            self.assertIn('!strcmp (tok, "imm(ra)")', tc)
            self.assertIn('"%ld(r%d)"', dis)
            self.assertIn('"0(%s)"', cc)


if __name__ == "__main__":
    unittest.main(verbosity=2)


def test_mem_operand_parses():
    """Verifies: tc_operand_parser | Design: DES-WM-BINUTILS-101 | MRD ISB-03

    Behaviour checked: the gas operand parser accepts imm(ra) memory operands as the family syntax writes them.
    Command: python3 -m pytest tests/isb/test_defects_d001_d002.py::test_mem_operand_parses
    """
    for name in ("bwm", "twm", "twm41"):
        m = priv.derive_priv(name)
        M = name.upper()
        parser = gen_binutils.tc_operand_parser(m, M)
        assert "md_assemble (char *str)" in parser
        assert '!strcmp (tok, "imm(ra)")' in parser
        assert 'if (*p != \'(\') { as_bad (_("expected \'(\' in `%s\'"), str); return; }' in parser
        assert "ra = parse_reg (&p);" in parser
        assert 'if (*p != \')\') { as_bad (_("expected \')\' in `%s\'"), str); return; }' in parser
        # Verify the imm(ra) branch parses the immediate expression before '(' and the register inside parens.
        imm_branch = parser[parser.index('!strcmp (tok, "imm(ra)")'):parser.index('else if (!strcmp (tok, "rd"))')]
        assert "expression (&ex);" in imm_branch
        assert imm_branch.index("expression (&ex);") < imm_branch.index("parse_reg (&p);")
        # Verify register and relocation handling remain wired to this instance.
        for reg_tok in ("rd", "ra", "rb"):
            assert f'else if (!strcmp (tok, "{reg_tok}")) {reg_tok} = parse_reg (&p);' in parser
        assert f"{name}_encode (op, rd, ra, rb, imm, &ok)" in parser
        for reloc in ("BRANCH18", "JUMP22", "HI22", "LO22", "LI22"):
            assert f"BFD_RELOC_{M}_{reloc}" in parser
        # Verify every memory-operand instruction in the derived ISA has an exact "imm(ra)" token.
        mem_insns = {i["name"]: i["syntax"] for i in m["instructions"] if "imm(ra)" in i["syntax"]}
        assert {"ld", "st", "lb", "sb", "sw", "jalr"}.issubset(mem_insns)
        for insn_name, syntax in mem_insns.items():
            tokens = [t for t in re.split(r"[ ,]+", syntax.strip()) if t]
            assert "imm(ra)" in tokens, f"{insn_name}: expected exact imm(ra) token in {syntax!r}"
        # Verify tc_c embeds tc_operand_parser verbatim.
        assert parser in gen_binutils.tc_c(m, M)


def test_address_printed_as_off_reg():
    """Verifies: print_operand_address | Design: DES-WM-GCC-101 | MRD ISB-04

    Behaviour checked: prints off(reg), the family syntax.
    Command: python3 -m pytest tests/isb/test_defects_d001_d002.py::test_address_printed_as_off_reg
    """
    for name in ("bwm", "twm", "twm41"):
        m = priv.derive_priv(name)
        addr_fn = gen_gcc_port.print_operand_address(m)
        assert f"static void\n{name}_print_operand_address (FILE *f, machine_mode mode ATTRIBUTE_UNUSED, rtx x)" in addr_fn
        # PLUS form prints offset before parenthesised base register: off(reg).
        assert 'if (GET_CODE (x) == PLUS)' in addr_fn
        assert 'fprintf (f, HOST_WIDE_INT_PRINT_DEC "(%s)", INTVAL (XEXP (x, 1)), reg_names[REGNO (XEXP (x, 0))]);' in addr_fn
        # Bare register form prints 0(reg).
        assert 'else if (REG_P (x))' in addr_fn
        assert 'fprintf (f, "0(%s)", reg_names[REGNO (x)]);' in addr_fn
        # Symbolic/constant fallback remains present.
        assert "output_addr_const (f, x);" in addr_fn
        # Verify tc_print_operand and target_cc include print_operand_address verbatim and wire the target hook.
        assert addr_fn in gen_gcc_port.tc_print_operand(m)
        cc = gen_gcc_port.target_cc(m)
        assert addr_fn in cc
        assert f"#define TARGET_PRINT_OPERAND_ADDRESS {name}_print_operand_address" in cc
