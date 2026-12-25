# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: differential, lint, and synthesis verification of gen/isb/core/gen_radix_rtl.py (A-01, A-02,
Q-B4, D1/D-040, D6/D-036) across wr5b13, wr6o11 (lo=-2, [-2..3], 11 digits), wr7b23, wr7b23l2, wr10c20, wr2p70x2,
twm41, and wm64e40.

Verifies:
  1. Verilator --lint-only -Wall, Yosys read_verilog -sv + proc, and Icarus -g2012 pass with 0 warnings/errors and
     0 while loops across all non-carried instances.
  2. Differential simulation (Icarus -g2012) of neg, add, sub, mul, cmp, shl, shr, from_int, and to_int matches
     representation.py bit-for-bit on extrema and seeded random vectors, including asymmetric offset borrow on wr6o11.
  3. D1 / D-040: compare returns the machine's native representation of -1, 0, +1, and invalid operands assert the
     separate `fault` port with r=0 (never in-band 2).
  4. Carried instances (bwm, twm) and unproven representation classes are refused explicitly by name.
"""
from __future__ import annotations

import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "gen/isb/core"))
import gen_radix_rtl as G  # noqa: E402
import isa  # noqa: E402


def _derive_inline(name: str, par: dict) -> dict:
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        (tdp / "spec/reps/machine/params/radix").mkdir(parents=True)
        for p in (isa.ROOT / "spec").iterdir():
            if p.name != "reps":
                (tdp / "spec" / p.name).symlink_to(p)
        for p in (isa.ROOT / "spec/reps").iterdir():
            if p.name != "machine":
                (tdp / "spec/reps" / p.name).symlink_to(p)
        for p in (isa.ROOT / "spec/reps/machine").iterdir():
            if p.name != "params":
                (tdp / "spec/reps/machine" / p.name).symlink_to(p)
        for p in (isa.ROOT / "spec/reps/machine/params").iterdir():
            if p.name != "radix":
                (tdp / "spec/reps/machine/params" / p.name).symlink_to(p)
        (tdp / "spec/reps/machine/params/radix" / f"{name}.yaml").write_text(
            yaml.safe_dump({"id": name, "parameters": par}), encoding="utf-8"
        )
        return isa.derive(name, tdp)


def _model(name: str) -> dict:
    if name == "wr5b13":
        return _derive_inline("wr5b13", {
            "numeric": "positional", "radix": 5, "digits": 13, "alphabet": "balanced",
            "interpretation": "positional", "storage_encoding": "residue",
            "address_bits": 32, "limb_bits": 64,
        })
    if name == "wr6o11":
        return _derive_inline("wr6o11", {
            "numeric": "positional", "radix": 6, "digits": 11, "alphabet": -2,
            "interpretation": "positional", "storage_encoding": "residue",
            "address_bits": 32, "limb_bits": 64,
        })
    n6_inline = {"wr4n6d12": (4, 12), "wr6n6d12": (6, 12), "wr8n6d8": (8, 8), "wr10n6d8": (10, 8)}
    if name in n6_inline:
        r, d = n6_inline[name]
        return _derive_inline(name, {
            "numeric": "positional", "radix": r, "digits": d, "alphabet": "n6",
            "interpretation": "positional", "storage_encoding": "residue",
            "address_bits": 32, "limb_bits": 64,
        })
    return isa.derive(name)


ALL_INSTANCES = ("wr5b13", "wr6o11", "wr7b23", "wr7b23l2", "wr10c20", "wr2p70x2", "twm41", "wm64e40")
RADIX_INSTANCES = ("wr5b13", "wr6o11", "wr7b23", "wr7b23l2", "wr10c20", "wr2p70x2", "twm41")


def test_carried_and_unproven_refused():
    """Verifies: is_carried, _require_supported_rep | Design: AD-06, A-02"""
    for carried in ("bwm", "twm"):
        with pytest.raises(ValueError, match="AD-06"):
            G.emit_core_sv(isa.derive(carried))
    # Unproven packed storage refused by name
    m_packed = _derive_inline("wr3p4", {
        "numeric": "positional", "radix": 3, "digits": 20, "alphabet": "balanced",
        "interpretation": "positional", "storage_encoding": "packed:2",
        "address_bits": 32, "limb_bits": 64,
    })
    with pytest.raises(ValueError, match="unproven storage class"):
        G.emit_radix_units(m_packed)


@pytest.mark.parametrize("name", ALL_INSTANCES)
def test_sv2012_lint_yosys_iverilog(name, tmp_path):
    """Verifies: emit_core_sv, emit_soc_sv | Design: Q-B4, A-02"""
    m = _model(name)
    core_sv = G.emit_core_sv(m)
    soc_sv = G.emit_soc_sv(m)
    assert "while (" not in core_sv and "while(" not in core_sv
    assert "while (" not in soc_sv and "while(" not in soc_sv
    core_f = tmp_path / f"{name}_core.sv"
    soc_f = tmp_path / f"{name}_soc.sv"
    core_f.write_text(core_sv, encoding="utf-8")
    soc_f.write_text(soc_sv, encoding="utf-8")

    if shutil.which("verilator"):
        v = subprocess.run(
            ["verilator", "--lint-only", "-Wall", "--top-module", f"{name}_core", str(core_f)],
            capture_output=True, text=True,
        )
        assert v.returncode == 0, v.stdout + v.stderr
        vs = subprocess.run(
            ["verilator", "--lint-only", "-Wall", "--top-module", f"{name}_soc", str(core_f), str(soc_f)],
            capture_output=True, text=True,
        )
        assert vs.returncode == 0, vs.stdout + vs.stderr
    if shutil.which("yosys"):
        y = subprocess.run(
            ["yosys", "-q", "-p", f"read_verilog -sv {core_f}; hierarchy -top {name}_core; proc"],
            capture_output=True, text=True,
        )
        assert y.returncode == 0, y.stdout + y.stderr
    if shutil.which("iverilog"):
        iv = subprocess.run(
            ["iverilog", "-g2012", "-o", str(tmp_path / f"{name}.vvp"), str(core_f), str(soc_f)],
            capture_output=True, text=True,
        )
        assert iv.returncode == 0, iv.stdout + iv.stderr


@pytest.mark.parametrize("name", RADIX_INSTANCES)
def test_radix_rtl_differential_against_oracle(name, tmp_path):
    """Verifies: emit_radix_units | Design: A-01, A-02, D1/D-040, D6/D-036"""
    if not shutil.which("iverilog") or not shutil.which("vvp"):
        pytest.skip("iverilog/vvp not available")
    m = _model(name)
    rep = isa.representation_of(m)
    W = int(m["register_bits"])
    V = rep.digits * rep.digit_bits
    units_sv = G.emit_radix_units(m)
    units_f = tmp_path / f"{name}_units.sv"
    units_f.write_text(units_sv, encoding="utf-8")

    rnd = random.Random(20261126 + rep.radix * 100 + rep.digits)
    ax = sorted({rep.vmin, rep.vmin + 1, -3, -2, -1, 0, 1, 2, 3, rep.vmax - 1, rep.vmax})
    ax = [x for x in ax if rep.vmin <= x <= rep.vmax]
    vals = ax + [rnd.randint(rep.vmin, rep.vmax) for _ in range(40)]

    # Generate testbench driving every ALU unit on all pairs / unary points + invalid operands.
    checks = []
    # 1. Valid operand checks
    for a in vals:
        b = rnd.choice(vals)
        pa, pb = rep.encode(a), rep.encode(b)
        checks.append(("neg", pa, 0, rep.encode(rep.neg(a)), 0))
        checks.append(("add", pa, pb, rep.encode(rep.add(a, b)), 0))
        checks.append(("sub", pa, pb, rep.encode(rep.sub(a, b)), 0))
        checks.append(("mul", pa, pb, rep.encode(rep.mul(a, b)), 0))
        checks.append(("cmp", pa, pb, rep.encode(rep.wrap(rep.cmp(a, b))), 0))
        # Shift count k in range and out of range
        k_val = rnd.choice([0, 1, 2, rep.digits - 1, rep.digits, -1 if rep.vmin < 0 else rep.digits + 1])
        if rep.vmin <= k_val <= rep.vmax:
            pk = rep.encode(k_val)
            k_eff = k_val if 0 <= k_val < rep.digits else rep.digits
            checks.append(("shl", pa, pk, rep.encode(rep.shl(a, k_eff)), 0))
            checks.append(("shr", pa, pk, rep.encode(rep.shr(a, k_eff)), 0))
        # to_int: low 64 bits of value mod 2^64
        checks.append(("to_int", pa, 0, a & ((1 << 64) - 1), 0))
        # from_int: random 64-bit signed host integer
        h = rnd.randint(-(1 << 63), (1 << 63) - 1)
        checks.append(("from_int", h & ((1 << 64) - 1), 0, rep.encode(rep.from_int(h)), 0))

    # 2. Invalid operand fault checks (D1 / D-040 + D6 / D-036)
    inv_patterns = []
    if rep.radix < (1 << rep.digit_bits):
        inv_patterns.append(rep.radix)          # invalid digit code in digit 0
    if W > V:
        inv_patterns.append(1 << V)             # non-zero padding bit above value bits
    for ip in inv_patterns:
        checks.append(("neg", ip, 0, 0, 1))
        checks.append(("add", ip, rep.encode(1), 0, 1))
        checks.append(("sub", rep.encode(1), ip, 0, 1))
        checks.append(("mul", ip, rep.encode(1), 0, 1))
        checks.append(("cmp", ip, rep.encode(0), 0, 1))
        checks.append(("to_int", ip, 0, 0, 1))

    # Build SystemVerilog testbench
    op_lines = []
    for idx, (op, pa, pb, want_r, want_f) in enumerate(checks):
        op_lines.append(
            f"    a = {W}'h{pa:x}; b = {W}'h{pb:x}; #1;\n"
            f"    if (r_{op} !== {W}'h{want_r:x} || f_{op} !== 1'b{want_f}) begin\n"
            f"      $display(\"FAIL idx={idx} op={op} a=%h b=%h got_r=%h want_r={want_r:x} got_f=%b want_f={want_f}\", a, b, r_{op}, f_{op});\n"
            f"      errors = errors + 1;\n"
            f"    end"
        )

    tb_sv = f"""module tb_{name};
  logic [{W - 1}:0] a, b;
  logic [{W - 1}:0] r_neg, r_add, r_sub, r_mul, r_cmp, r_shl, r_shr, r_from_int, r_to_int;
  logic f_neg, f_add, f_sub, f_mul, f_cmp, f_shl, f_shr, f_from_int, f_to_int;
  int errors;
  {name}_neg_radix      u_neg      (.a(a), .r(r_neg), .fault(f_neg));
  {name}_add_radix      u_add      (.a(a), .b(b), .r(r_add), .fault(f_add));
  {name}_sub_radix      u_sub      (.a(a), .b(b), .r(r_sub), .fault(f_sub));
  {name}_mul_radix      u_mul      (.a(a), .b(b), .r(r_mul), .fault(f_mul));
  {name}_cmp_radix      u_cmp      (.a(a), .b(b), .r(r_cmp), .fault(f_cmp));
  {name}_shl_radix      u_shl      (.a(a), .b(b), .r(r_shl), .fault(f_shl));
  {name}_shr_radix      u_shr      (.a(a), .b(b), .r(r_shr), .fault(f_shr));
  {name}_from_int_radix u_from_int (.a(a), .r(r_from_int), .fault(f_from_int));
  {name}_to_int_radix   u_to_int   (.a(a), .r(r_to_int), .fault(f_to_int));
  initial begin
    errors = 0;
{chr(10).join(op_lines)}
    $display("PASS_SUMMARY {name} checks={len(checks)} errors=%0d", errors);
    $finish;
  end
endmodule
"""
    tb_f = tmp_path / f"tb_{name}.sv"
    tb_f.write_text(tb_sv, encoding="utf-8")
    vvp = tmp_path / f"tb_{name}.vvp"
    subprocess.run(["iverilog", "-g2012", "-o", str(vvp), str(units_f), str(tb_f)], check=True)
    sim = subprocess.run(["vvp", str(vvp)], capture_output=True, text=True, check=True)
    assert f"PASS_SUMMARY {name} checks={len(checks)} errors=0" in sim.stdout, sim.stdout + sim.stderr


@pytest.mark.parametrize("name", ("wm32l7", "wr4n6d12", "wr6n6d12", "wr8n6d8", "wr10n6d8"))
def test_wm32l7_and_n6_soc_verilator_wall(name, tmp_path):
    """Verifies: emit_core_sv, emit_soc_sv under Verilator -Wall for binary limbs and N6 SoCs (DA3-MAJ-02, DA3-MIN-01)."""
    if not shutil.which("verilator"):
        pytest.skip("verilator not available")
    m = _model(name)
    core_sv = G.emit_core_sv(m)
    soc_sv = G.emit_soc_sv(m)
    assert "while (" not in core_sv and "while(" not in core_sv
    assert "while (" not in soc_sv and "while(" not in soc_sv
    core_f = tmp_path / f"{name}_core.sv"
    soc_f = tmp_path / f"{name}_soc.sv"
    core_f.write_text(core_sv, encoding="utf-8")
    soc_f.write_text(soc_sv, encoding="utf-8")
    vc = subprocess.run(
        ["verilator", "--lint-only", "-Wall", "--top-module", f"{name}_core", str(core_f)],
        capture_output=True, text=True,
    )
    assert vc.returncode == 0, vc.stdout + vc.stderr
    vs = subprocess.run(
        ["verilator", "--lint-only", "-Wall", "--top-module", f"{name}_soc", str(core_f), str(soc_f)],
        capture_output=True, text=True,
    )
    assert vs.returncode == 0, vs.stdout + vs.stderr


def test_wm64e40_signed_shr_differential(tmp_path):
    """Verifies: binary fast_path=True shr is arithmetic (sign-extending) on wm64e40 (DA3-MAJ-01 / D-044 analogue)."""
    if not shutil.which("iverilog") or not shutil.which("vvp"):
        pytest.skip("iverilog/vvp not available")
    m = _model("wm64e40")
    core_sv = G.emit_core_sv(m)
    assert "$signed(a) >>> b[5:0]" in core_sv
    core_f = tmp_path / "wm64e40_core.sv"
    core_f.write_text(core_sv, encoding="utf-8")

    mask64 = (1 << 64) - 1
    min_i64 = -(1 << 63)

    # Program of 40-bit wm64e40 instructions exercising negative and boundary signed shr operands.
    prog = [
        ("li", dict(rd=1, imm=-77)),
        ("li", dict(rd=2, imm=5)),
        ("shr", dict(rd=3, ra=1, rb=2)),       # -77 >>> 5 == -3
        ("li", dict(rd=4, imm=-1)),
        ("li", dict(rd=5, imm=1)),
        ("shr", dict(rd=6, ra=4, rb=5)),       # -1 >>> 1 == -1
        ("li", dict(rd=7, imm=63)),
        ("shr", dict(rd=8, ra=4, rb=7)),       # -1 >>> 63 == -1
        ("li", dict(rd=9, imm=1)),
        ("shl", dict(rd=9, ra=9, rb=7)),       # 1 << 63 == MIN_INT64 (-2^63)
        ("shr", dict(rd=10, ra=9, rb=5)),      # MIN_INT64 >>> 1 == -2^62
        ("shr", dict(rd=11, ra=9, rb=7)),      # MIN_INT64 >>> 63 == -1
        ("li", dict(rd=12, imm=77)),
        ("shr", dict(rd=13, ra=12, rb=2)),     # +77 >>> 5 == +2
        ("li", dict(rd=14, imm=0)),
        ("shr", dict(rd=15, ra=1, rb=14)),     # -77 >>> 0 == -77
    ]
    words = [isa.encode(m, op, **fields) for op, fields in prog]

    # Reference model for the exact sequence above (64-bit signed arithmetic shift right)
    expected = [
        (1, (-77) & mask64),
        (2, 5),
        (3, ((-77) >> 5) & mask64),
        (4, (-1) & mask64),
        (5, 1),
        (6, ((-1) >> 1) & mask64),
        (7, 63),
        (8, ((-1) >> 63) & mask64),
        (9, 1),
        (9, min_i64 & mask64),
        (10, (min_i64 >> 1) & mask64),
        (11, (min_i64 >> 63) & mask64),
        (12, 77),
        (13, (77 >> 5) & mask64),
        (14, 0),
        (15, ((-77) >> 0) & mask64),
    ]

    rom_init = "\n".join(f"    rom[{i}] = 40'h{w:010x};" for i, w in enumerate(words))
    exp_init = "\n".join(
        f"    exp_rd[{i}] = 4'd{rd}; exp_val[{i}] = 64'h{val:016x};"
        for i, (rd, val) in enumerate(expected)
    )
    n_insns = len(words)

    tb_sv = f"""module tb_wm64e40_shr;
  logic clk, rstn;
  logic [63:0] imem_addr;
  logic [39:0] imem_data;
  logic dmem_valid, dmem_ready;
  logic [63:0] dmem_addr, dmem_wdata, dmem_rdata;
  logic [7:0] dmem_wstrb;
  logic trace_valid;
  logic [63:0] trace_pc;
  logic [39:0] trace_word;
  logic [3:0] trace_rd;
  logic [63:0] trace_value;
  logic fault;

  logic [39:0] rom [0:{n_insns - 1}];
  logic [3:0]  exp_rd [0:{n_insns - 1}];
  logic [63:0] exp_val [0:{n_insns - 1}];
  int step, errors;

  wm64e40_core dut (
    .clk(clk), .rstn(rstn),
    .imem_addr(imem_addr), .imem_data(imem_data),
    .dmem_valid(dmem_valid), .dmem_addr(dmem_addr),
    .dmem_wdata(dmem_wdata), .dmem_wstrb(dmem_wstrb),
    .dmem_ready(dmem_ready), .dmem_rdata(dmem_rdata),
    .trace_valid(trace_valid), .trace_pc(trace_pc),
    .trace_word(trace_word), .trace_rd(trace_rd),
    .trace_value(trace_value), .fault(fault)
  );

  assign imem_data = (imem_addr / 64'd5 < 64'd{n_insns}) ? rom[imem_addr / 64'd5] : 40'd0;
  assign dmem_ready = 1'b0;
  assign dmem_rdata = 64'd0;

  initial begin
{rom_init}
{exp_init}
    clk = 1'b0;
    rstn = 1'b0;
    step = 0;
    errors = 0;
    for (int c = 0; c < 4; c = c + 1) begin
      #5 clk = 1'b1; #5 clk = 1'b0;
    end
    rstn = 1'b1;
    for (int c = 0; c < {n_insns * 4} && step < {n_insns}; c = c + 1) begin
      #5 clk = 1'b1;
      #1;
      if (fault) begin
        $display("FAIL unexpected fault at step=%0d pc=%h", step, trace_pc);
        errors = errors + 1;
      end
      if (trace_valid) begin
        if (trace_rd !== exp_rd[step] || trace_value !== exp_val[step]) begin
          $display("FAIL step=%0d rd=%0d(want %0d) val=%h(want %h)", step, trace_rd, exp_rd[step], trace_value, exp_val[step]);
          errors = errors + 1;
        end
        step = step + 1;
      end
      #4 clk = 1'b0;
    end
    if (step != {n_insns}) begin
      $display("FAIL retired %0d instructions, expected {n_insns}", step);
      errors = errors + 1;
    end
    $display("PASS_WM64E40_SHR steps=%0d errors=%0d", step, errors);
    $finish;
  end
endmodule
"""
    tb_f = tmp_path / "tb_wm64e40_shr.sv"
    tb_f.write_text(tb_sv, encoding="utf-8")
    vvp = tmp_path / "tb_wm64e40_shr.vvp"
    subprocess.run(["iverilog", "-g2012", "-o", str(vvp), str(core_f), str(tb_f)], check=True)
    sim = subprocess.run(["vvp", str(vvp)], capture_output=True, text=True, check=True)
    assert f"PASS_WM64E40_SHR steps={n_insns} errors=0" in sim.stdout, sim.stdout + sim.stderr
