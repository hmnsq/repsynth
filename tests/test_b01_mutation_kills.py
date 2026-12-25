# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Targeted regression tests closing B-01 surviving planted faults from da_baseline/mutation_campaign_44.tsv.

Each test exercises the exact code path mutated by a previously surviving fault (M01, M04, M06, M16, M17,
M18, M20, M24, M27, M30, M31, M42) so that injecting the fault causes an immediate assertion failure
while clean code passes.

Verifies: B-01 mutation kills | Design: DES-PRC-STATIC-110, DES-WM-SPEC-003, DES-REP-XLAT-103, DES-REPR-109 | MRD PRC-06, ISB-01, REP-05
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for rel in ("gen/isb", "gen/isb/core", "gen/isb/gcc", "gen/isb/binutils", "gen/llvm", "tools"):
    p = str(ROOT / rel)
    if p not in sys.path:
        sys.path.insert(0, p)


def test_m01_radix_rtl_sv_hex_literal_lsb():
    """Kill M01: flipped LSB in Verilog hex literal emitter gen/isb/core/gen_radix_rtl.py::_sv_hex."""
    import gen_radix_rtl
    import isa

    assert gen_radix_rtl._sv_hex(8, 0) == "8'h0"
    assert gen_radix_rtl._sv_hex(8, 1) == "8'h1"
    assert gen_radix_rtl._sv_hex(8, 0xA4) == "8'ha4"
    assert gen_radix_rtl._sv_hex(8, 0xA5) == "8'ha5"
    assert gen_radix_rtl._sv_hex(3, 7) == "3'h7"
    assert gen_radix_rtl._sv_hex(3, 0xFF) == "3'h7"
    assert gen_radix_rtl._sv_hex(64, 0) == "64'h0"
    assert gen_radix_rtl._sv_hex(64, (1 << 64) - 1) == "64'hffffffffffffffff"

    m = isa.derive("wr7b23", ROOT)
    rep = isa.representation_of(m)
    w = int(m["register_bits"])
    core_sv = gen_radix_rtl.emit_core_sv(m)
    for val in (-1, 0, 1):
        enc = rep.encode(rep.wrap(val))
        expected_lit = f"{w}'h{enc & ((1 << w) - 1):x}"
        assert expected_lit in core_sv, f"missing exact hex literal {expected_lit} for value {val}"


def test_m04_gcc_port_emitter_helpers_non_empty():
    """Kill M04: empty return in any gen/isb/gcc/gen_gcc_port.py emitter helper."""
    import gen_gcc_port
    import isa

    m = isa.derive("bwm", ROOT)
    helpers = [
        ("target_h", gen_gcc_port.target_h(m)),
        ("md_moves", gen_gcc_port.md_moves(m)),
        ("md_alu", gen_gcc_port.md_alu(m)),
        ("md_branches", gen_gcc_port.md_branches(m)),
        ("md_calls", gen_gcc_port.md_calls(m)),
        ("md_atomics", gen_gcc_port.md_atomics(m)),
        ("md", gen_gcc_port.md(m)),
        ("tc_frame", gen_gcc_port.tc_frame(m)),
        ("tc_legitimate_address", gen_gcc_port.tc_legitimate_address(m)),
        ("tc_print_operand", gen_gcc_port.tc_print_operand(m)),
        ("tc_libfuncs", gen_gcc_port.tc_libfuncs(m)),
        ("tc_pic_tls", gen_gcc_port.tc_pic_tls(m)),
        ("tc_hooks_table", gen_gcc_port.tc_hooks_table(m)),
        ("target_cc", gen_gcc_port.target_cc(m)),
        ("print_operand_address", gen_gcc_port.print_operand_address(m)),
        ("config_gcc_entry", gen_gcc_port.config_gcc_entry(m)),
        ("lib1funcs", gen_gcc_port.lib1funcs(m)),
        ("setjmp_asm", gen_gcc_port.setjmp_asm(m)),
        ("longjmp_asm", gen_gcc_port.longjmp_asm(m)),
    ]
    for name, out in helpers:
        assert isinstance(out, str) and len(out.strip()) > 20, f"{name} returned empty/short text"
    assert "bwm-*-linux*)" in gen_gcc_port.config_gcc_entry(m)
    assert "bwm_print_operand_address" in gen_gcc_port.print_operand_address(m)


def test_m06_llvm_tablegen_bitfield_and_encoding():
    """Kill M06: off-by-one bitfield range or encoding shift in gen/llvm/gen_tablegen.py."""
    import gen_tablegen

    ctx = {
        "sid": "balanced_ternary",
        "version": "0.4.0rc1",
        "slice_sha256": "deadbeef",
        "ext": {"extension": "xayebt"},
        "ops": [
            ("neg", {"name": "neg", "arity": 1}),
            ("add", {"name": "add", "arity": 2}),
        ],
        "entries": [
            {
                "op": "neg",
                "mnemonic": "aye.bt.neg",
                "funct7": 0,
                "funct3": 7,
                "opcode_space": "custom-0",
                "match": "0x0000700b",
            },
            {
                "op": "add",
                "mnemonic": "aye.bt.add",
                "funct7": 1,
                "funct3": 7,
                "opcode_space": "custom-0",
                "match": "0x0200700b",
            },
        ],
    }
    files = gen_tablegen.render_spec(ctx, ROOT)
    td = files["gen/llvm/out/balanced_ternary/RISCVInstrInfoXAYEBT.td"]
    expect = files["gen/llvm/out/balanced_ternary/xayebt.expect"]
    assert 'def FeatureVendorXAYEBT : SubtargetFeature<"xayebt"' in td
    assert "let rs2 = 0 in def AYE_BT_NEG : RVInstR<0, 7, OPC_CUSTOM_0" in td
    assert "def AYE_BT_ADD : RVInstR<1, 7, OPC_CUSTOM_0" in td
    # Exact 32-bit encodings with a0=10 (bits 11:7), a1=11 (bits 19:15), a2=12 (bits 24:20)
    neg_word = 0x0000700B | (10 << 7) | (11 << 15)
    add_word = 0x0200700B | (10 << 7) | (11 << 15) | (12 << 20)
    neg_bytes = "[" + ",".join(f"0x{(neg_word >> (8 * k)) & 0xFF:02x}" for k in range(4)) + "]"
    add_bytes = "[" + ",".join(f"0x{(add_word >> (8 * k)) & 0xFF:02x}" for k in range(4)) + "]"
    assert f"aye.bt.neg\t0x{neg_word:08x}\t{neg_bytes}" in expect
    assert f"aye.bt.add\t0x{add_word:08x}\t{add_bytes}" in expect


def test_m16_xlat_needs_translator_polarity():
    """Kill M16: inverted representation-equality check in gen/isb/xlat.py::needs_translator."""
    import xlat

    p_same_a = xlat.PortDecl("c1", "p", "balanced_ternary", "utf8", "fixed32", 64, "little")
    p_same_b = xlat.PortDecl("c2", "p", "balanced_ternary", "utf8", "fixed32", 64, "little")
    p_diff = xlat.PortDecl("c3", "p", "binary_integer", "utf8", "fixed32", 64, "little")

    same_link = xlat.LinkDecl(a=p_same_a, b=p_same_b, policy="wrap", name="same")
    diff_link = xlat.LinkDecl(a=p_same_a, b=p_diff, policy="wrap", name="diff")

    assert xlat.needs_translator(same_link) is False
    assert xlat.needs_translator(diff_link) is True


def test_m17_resources_disk_free_bytes_positive():
    """Kill M17: disk_free_bytes returning 0 in repsynth/resources.py."""
    from repsynth import resources

    free = resources.disk_free_bytes(ROOT)
    st = os.statvfs(ROOT)
    expected = st.f_bavail * st.f_frsize
    assert free > 0
    assert abs(free - expected) < 512 * 1024 * 1024


def test_m18_misra_template_rules_non_empty():
    """Kill M18: empty rules list returned by tools/misra_records.py::load_template_rules."""
    import misra_records

    rules = misra_records.load_template_rules(ROOT / "compliance/misra/template_rules.yaml")
    assert isinstance(rules, list) and len(rules) >= 1
    assert all("id" in r and "guidelines" in r for r in rules)


def test_m20_static_check_num_parser():
    """Kill M20: integer parser _num forced to return 0 in tools/static_check.py."""
    import static_check

    assert static_check._num("0") == 0
    assert static_check._num("42") == 42
    assert static_check._num("-17") == -17
    assert static_check._num("0x10") == 16
    assert static_check._num("not_an_int") is None


def test_m24_binutils_imm_ra_operand_parser_token():
    """Kill M24: corrupted imm(ra) operand parser token in gen/isb/binutils/gen_binutils.py."""
    import gen_binutils
    import isa

    m = isa.derive("bwm", ROOT)
    parser = gen_binutils.tc_operand_parser(m, "BWM")
    tc_legacy = gen_binutils._tc_c_0_3_3(m, "BWM")
    dis = gen_binutils.dis_c(m, "BWM")
    assert 'if (!strcmp (tok, "imm(ra)"))' in parser
    assert 'if (!strcmp (tok, "imm(ra)"))' in tc_legacy
    assert 'if (!strcmp (tok, "imm(ra)"))' in dis


def test_m27_m31_m42_isa_instances_non_empty():
    """Kill M27, M31, M42: empty instances dict returned by gen/isb/isa.py::instances."""
    import isa

    insts = isa.instances(ROOT)
    assert isinstance(insts, dict) and len(insts) >= 2
    assert "bwm" in insts and "twm" in insts
    assert "numeric" in insts["bwm"] and "numeric" in insts["twm"]


def test_m30_priv_rtl_bit_slices():
    """Kill M30: off-by-one bit slice in gen/isb/priv_rtl.py."""
    import isa
    import priv
    import priv_rtl

    p = priv.derive_priv("bwm")
    m = isa.derive("bwm", ROOT)
    csr_sv = priv_rtl.emit_csr_unit(p, m)
    mmu_sv = priv_rtl.emit_mmu(p, m)
    assert "assign tvec_pc = {csr_tvec[63:2], 2'b00};" in csr_sv
    assert "input logic [11:0] csr_num" in csr_sv
    assert "output logic [1:0] mode" in csr_sv
    assert "input logic [63:0] c_wdata" in mmu_sv
    assert "output logic [63:0] dmem_wdata" in mmu_sv
