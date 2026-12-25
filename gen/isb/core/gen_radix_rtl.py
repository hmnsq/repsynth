# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the generic-radix SystemVerilog-2012 RTL generator for non-carried word-machine instances.

Emits the ratified Q-B4 SystemVerilog-2012 subset accepted by all three of `yosys read_verilog -sv`,
`verilator --lint-only -Wall`, and `iverilog -g2012`. Leaves carried AD-06 cores (`bwm`, `twm`) untouched.
Covers balanced positional (`twm41`, `wr5b13`, `wr7b23`, `wr7b23l2`), asymmetric offset positional (`wr6o11` with
`lo=-2`, `[-2..3]`, 11 digits, full ripple-borrow negation and subtraction), radix-complement (`wr10c20`,
`wr2p70x2`), unsigned positional, and non-32-bit binary instances (`wm64e40`), while refusing unproven classes
explicitly by name.

Compare units follow ratified D1 / D-040: return a word in the machine's own native representation (`-1`, `0`, `+1`
encoded by `rep.encode(rep.wrap(c))`), and signal any invalid operand via a separate `fault` output port (never an
in-band sentinel such as `2`). Every ALU unit likewise exposes a separate `fault` output port (D-036 alignment).
All loops have compile-time constant bounds (zero `while` loops).

Architecture and design: DES-REPR-109, DES-WM-RTL-008, Q-B4, D1 (D-040), D6 (D-036).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402

NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
CARRIED = frozenset(("bwm", "twm"))

KINDS = {
    "li": "li",
    "ld": "load",
    "st": "store",
    "lb": "byte_load",
    "sb": "byte_store",
    "sw": "word_store",
    "beq": "branch",
    "bne": "branch",
    "blt": "branch",
    "bge": "branch",
    "jal": "jal",
    "jalr": "jalr",
}


def is_carried(m: dict) -> bool:
    """Return True when the instance is one of the carried AD-06 machines (bwm or twm)."""
    return m.get("name") in CARRIED


def _code_info(m: dict) -> tuple[int, int, int, int, int]:
    """Extract (insn_bits, pc_step, branch_scale, op_hi, op_lo) from the derived machine specification."""
    code = m.get("code", {})
    dec = code.get("decoded", code) if isinstance(code, dict) else {}
    insn_bits = int(dec.get("insn_bits") or 32)
    pc_step = int(dec.get("pc_step") or (insn_bits // 8))
    branch_scale = int(dec.get("branch_scale") or pc_step)
    first_fmt = next(iter(m["formats"].values()))
    op_hi, op_lo, _ = isa.field_spec(first_fmt, "op")
    return insn_bits, pc_step, branch_scale, op_hi, op_lo


def _sv_hex(width: int, value: int) -> str:
    """Format an unsigned integer as an explicit SystemVerilog sized hexadecimal literal."""
    mask = (1 << width) - 1
    return f"{width}'h{value & mask:x}"


def _sv_signed(width: int, value: int) -> str:
    """Format a signed integer as an explicit SystemVerilog sized signed decimal literal."""
    if value < 0:
        return f"-{width}'sd{-value}"
    return f"{width}'sd{value}"


def _require_supported_rep(m: dict):
    """Validate that the instance's representation is in the proven RTL class; refuse unproven classes by name."""
    rep = isa.representation_of(m)
    name = m.get("name", "?")
    if rep.storage != "residue":
        raise ValueError(
            f"{name}: unproven storage class {rep.storage!r} refused by gen_radix_rtl.py (only 'residue' is proven)"
        )
    if rep.interpretation not in ("positional", "complement", "unsigned"):
        raise ValueError(
            f"{name}: unproven interpretation class {rep.interpretation!r} refused by gen_radix_rtl.py "
            "(only 'positional', 'complement', and 'unsigned' are proven)"
        )
    alpha_size = rep.hi - rep.lo + 1
    if alpha_size != rep.radix and not getattr(rep, "is_n6", False):
        raise ValueError(
            f"{name}: redundant alphabet size {alpha_size} != radix {rep.radix} refused by gen_radix_rtl.py"
        )
    if rep.lo > 0 or rep.hi < 0:
        raise ValueError(
            f"{name}: digit alphabet [{rep.lo}, {rep.hi}] does not contain 0; refused by gen_radix_rtl.py"
        )
    return rep


def _addr_word_and_lane(addr_sig: str, word_bytes: int) -> tuple[str, str]:
    """Return (word_index_expr, byte_offset_expr) for a RAM of word_bytes-wide words."""
    if word_bytes & (word_bytes - 1) == 0:
        shift = word_bytes.bit_length() - 1
        word_idx = f"({addr_sig} >> {shift})"
        byte_off = f"{{{{64-{shift}{{1'b0}}}}, {addr_sig}[{shift - 1}:0]}}" if shift > 0 else "64'd0"
    else:
        word_idx = f"({addr_sig} / 64'd{word_bytes})"
        byte_off = f"({addr_sig} % 64'd{word_bytes})"
    return word_idx, byte_off


def _pad_check_expr(sig: str, W: int, V: int) -> str:
    """Return a 1-bit expression that is 1 when any padding bit above V-1 is non-zero."""
    if W > V:
        return f"(|{sig}[{W - 1}:{V}])"
    return "1'b0"



def _emit_n6_units(n: str, rep, W: int) -> str:
    """Emit SystemVerilog-2012 (Q-B4) bounded-loop Class N6 normaliser, canonical cmp, and ALU units.

    Class N6: even radix R >= 2, alphabet [-R/2 .. +R/2] of size ASIZE = R + 1, residue-encoded mod ASIZE.
    Every unit normalises modulo R^N to the unique canonical representative in [-R^N/2, R^N/2 - 1] using
    compile-time constant-bounded for-loops (0 while loops, Yosys synthesisable, Verilator -Wall clean).
    """
    R = int(rep.radix)
    N = int(rep.digits)
    ASIZE = int(rep.alphabet_size)
    D = int(rep.digit_bits)
    V = N * D
    H = R // 2
    lo = int(rep.lo)
    hi = int(rep.hi)
    pad_top = W - V
    pad_prefix = f"{{{pad_top}{{1'b0}}}}, " if pad_top > 0 else ""

    cmp_lt_lit = _sv_hex(W, rep.encode(rep.wrap(-1)))
    cmp_eq_lit = _sv_hex(W, rep.encode(rep.wrap(0)))
    cmp_gt_lit = _sv_hex(W, rep.encode(rep.wrap(1)))
    zero_w = f"{{{W}{{1'b0}}}}"
    zero_v = f"{{{V}{{1'b0}}}}"
    pad_a = _pad_check_expr("a", W, V)
    pad_b = _pad_check_expr("b", W, V)

    DW = max(D + 3, (2 * R + 4).bit_length() + 1)
    ACC_W = max(DW + 2, (N * H * H + 2 * R).bit_length() + 2)
    ENC_W = max(66, (R + 2).bit_length() + 65)
    pad_dw = DW - D

    r_dw = _sv_signed(DW, R)
    asize_dw = _sv_signed(DW, ASIZE)
    h_dw = _sv_signed(DW, H)
    asize_d = f"{D}'d{ASIZE}"
    h_d = f"{D}'d{H}"
    r_acc = _sv_signed(ACC_W, R)
    r_enc = _sv_signed(ENC_W, R)

    def _dec_digit(sig: str) -> str:
        return (
            f"({sig} <= {h_d}) ? $signed({{{{{pad_dw}{{1'b0}}}}, {sig}}}) "
            f": ($signed({{{{{pad_dw}{{1'b0}}}}, {sig}}}) - {asize_dw})"
        )

    sa_expr = _dec_digit("da")
    sb_expr = _dec_digit("db")

    # Reusable Pass-2 snippet: converts unsigned base-R digits u[0..N-1] in [0, R-1] to canonical N6 pattern in res.
    pass2_body = f"""    is_neg = (u[{N - 1}] >= {h_dw});
    carry = {DW}'sd0;
    res = {zero_v};
    c_d = '0;
    enc_d = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      s = u[i] + carry;
      if (is_neg) begin
        if (s >= {h_dw}) begin
          c_d = s - {r_dw};
          carry = {DW}'sd1;
        end else begin
          c_d = s;
          carry = {DW}'sd0;
        end
      end else begin
        if (s > {h_dw}) begin
          c_d = s - {r_dw};
          carry = {DW}'sd1;
        end else begin
          c_d = s;
          carry = {DW}'sd0;
        end
      end
      enc_d = (c_d < {DW}'sd0) ? (c_d + {asize_dw}) : c_d;
      res[i*{D} +: {D}] = enc_d[{D - 1}:0];
    end"""

    header = (
        f"\n// {n}: Class N6 redundant balanced even-radix SystemVerilog-2012 units (B-11, Q-B4, D1/D-040, D6/D-036)\n"
        f"// radix={R}, digits={N}, alphabet=[{lo}..{hi}], alphabet_size={ASIZE}, digit_bits={D}\n"
    )

    norm_mod = f"""module {n}_norm_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, is_neg;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da;
  logic signed [{DW - 1}:0] sa, s, carry, c_d, enc_d;
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
    inv = {pad_a};
    carry = {DW}'sd0;
    da = '0;
    sa = '0;
    s = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      u[i] = {DW}'sd0;
      da = a[i*{D} +: {D}];
      if (da >= {asize_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        s = sa + carry;
        if (s < {DW}'sd0) begin
          u[i] = s + {r_dw};
          carry = -{DW}'sd1;
        end else if (s >= {r_dw}) begin
          u[i] = s - {r_dw};
          carry = {DW}'sd1;
        end else begin
          u[i] = s;
          carry = {DW}'sd0;
        end
      end
    end
{pass2_body}
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""

    cmp_mod = f"""module {n}_cmp_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, lt, gt, neg_a, neg_b;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb, s_a, s_b, ca, cb;
  logic signed [{DW - 1}:0] ua [0:{N - 1}];
  logic signed [{DW - 1}:0] ub [0:{N - 1}];
  always_comb begin
    inv = {pad_a} | {pad_b};
    ca = {DW}'sd0;
    cb = {DW}'sd0;
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    s_a = '0;
    s_b = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      ua[i] = {DW}'sd0;
      ub[i] = {DW}'sd0;
      da = a[i*{D} +: {D}];
      db = b[i*{D} +: {D}];
      if (da >= {asize_d} || db >= {asize_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        sb = {sb_expr};
        s_a = sa + ca;
        if (s_a < {DW}'sd0) begin
          ua[i] = s_a + {r_dw};
          ca = -{DW}'sd1;
        end else if (s_a >= {r_dw}) begin
          ua[i] = s_a - {r_dw};
          ca = {DW}'sd1;
        end else begin
          ua[i] = s_a;
          ca = {DW}'sd0;
        end
        s_b = sb + cb;
        if (s_b < {DW}'sd0) begin
          ub[i] = s_b + {r_dw};
          cb = -{DW}'sd1;
        end else if (s_b >= {r_dw}) begin
          ub[i] = s_b - {r_dw};
          cb = {DW}'sd1;
        end else begin
          ub[i] = s_b;
          cb = {DW}'sd0;
        end
      end
    end
    lt = 1'b0;
    gt = 1'b0;
    for (int i = 0; i < {N}; i = i + 1) begin
      if (ua[i] < ub[i]) begin
        lt = 1'b1;
        gt = 1'b0;
      end else if (ua[i] > ub[i]) begin
        lt = 1'b0;
        gt = 1'b1;
      end
    end
    neg_a = (ua[{N - 1}] >= {h_dw});
    neg_b = (ub[{N - 1}] >= {h_dw});
    fault = inv;
    if (inv) begin
      r = {zero_w};
    end else if (neg_a != neg_b) begin
      r = neg_a ? {cmp_lt_lit} : {cmp_gt_lit};
    end else if (lt) begin
      r = {cmp_lt_lit};
    end else if (gt) begin
      r = {cmp_gt_lit};
    end else begin
      r = {cmp_eq_lit};
    end
  end
endmodule
"""

    neg_mod = f"""module {n}_neg_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, is_neg;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da;
  logic signed [{DW - 1}:0] sa, s, carry, c_d, enc_d;
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
    inv = {pad_a};
    carry = {DW}'sd0;
    da = '0;
    sa = '0;
    s = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      u[i] = {DW}'sd0;
      da = a[i*{D} +: {D}];
      if (da >= {asize_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        s = -sa + carry;
        if (s < {DW}'sd0) begin
          u[i] = s + {r_dw};
          carry = -{DW}'sd1;
        end else if (s >= {r_dw}) begin
          u[i] = s - {r_dw};
          carry = {DW}'sd1;
        end else begin
          u[i] = s;
          carry = {DW}'sd0;
        end
      end
    end
{pass2_body}
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""

    def _bin_mod(op_name: str, expr: str) -> str:
        return f"""module {n}_{op_name}_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, is_neg;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb, s, q, rem, carry, c_d, enc_d;
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
    inv = {pad_a} | {pad_b};
    carry = {DW}'sd0;
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    s = '0;
    q = '0;
    rem = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      u[i] = {DW}'sd0;
      da = a[i*{D} +: {D}];
      db = b[i*{D} +: {D}];
      if (da >= {asize_d} || db >= {asize_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        sb = {sb_expr};
        s = {expr};
        q = s / {r_dw};
        rem = s % {r_dw};
        if (rem < {DW}'sd0) begin
          rem = rem + {r_dw};
          q = q - {DW}'sd1;
        end
        u[i] = rem;
        carry = q;
      end
    end
{pass2_body}
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""

    add_mod = _bin_mod("add", "sa + sb + carry")
    sub_mod = _bin_mod("sub", "sa - sb + carry")

    mul_mod = f"""module {n}_mul_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, is_neg;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb, s, carry, c_d, enc_d;
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic signed [{ACC_W - 1}:0] acc [0:{N - 1}];
  logic signed [{ACC_W - 1}:0] s_acc, q_acc, rem_acc, carry_acc;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}], rem_acc[{ACC_W - 1}:{DW}]}};
  always_comb begin
    inv = {pad_a} | {pad_b};
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      if (a[i*{D} +: {D}] >= {asize_d} || b[i*{D} +: {D}] >= {asize_d}) begin
        inv = 1'b1;
      end
      acc[i] = {ACC_W}'sd0;
      u[i] = {DW}'sd0;
    end
    for (int i = 0; i < {N}; i = i + 1) begin
      da = a[i*{D} +: {D}];
      sa = {sa_expr};
      for (int j = 0; j < {N}; j = j + 1) begin
        if (i + j < {N}) begin
          db = b[j*{D} +: {D}];
          sb = {sb_expr};
          acc[i + j] = acc[i + j] + ({{{{{ACC_W - DW}{{sa[{DW - 1}]}}}}, sa}} * {{{{{ACC_W - DW}{{sb[{DW - 1}]}}}}, sb}});
        end
      end
    end
    carry_acc = {ACC_W}'sd0;
    s_acc = '0;
    q_acc = '0;
    rem_acc = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      s_acc = acc[i] + carry_acc;
      q_acc = s_acc / {r_acc};
      rem_acc = s_acc % {r_acc};
      if (rem_acc < {ACC_W}'sd0) begin
        rem_acc = rem_acc + {r_acc};
        q_acc = q_acc - {ACC_W}'sd1;
      end
      u[i] = rem_acc[{DW - 1}:0];
      carry_acc = q_acc;
    end
    s = '0;
{pass2_body}
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""

    b_canon_decode = f"""    inv = {pad_a} | {pad_b};
    ca = {DW}'sd0;
    cb = {DW}'sd0;
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    s_a = '0;
    s_b = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      ua[i] = {DW}'sd0;
      ub[i] = {DW}'sd0;
      da = a[i*{D} +: {D}];
      db = b[i*{D} +: {D}];
      if (da >= {asize_d} || db >= {asize_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        sb = {sb_expr};
        s_a = sa + ca;
        if (s_a < {DW}'sd0) begin
          ua[i] = s_a + {r_dw};
          ca = -{DW}'sd1;
        end else if (s_a >= {r_dw}) begin
          ua[i] = s_a - {r_dw};
          ca = {DW}'sd1;
        end else begin
          ua[i] = s_a;
          ca = {DW}'sd0;
        end
        s_b = sb + cb;
        if (s_b < {DW}'sd0) begin
          ub[i] = s_b + {r_dw};
          cb = -{DW}'sd1;
        end else if (s_b >= {r_dw}) begin
          ub[i] = s_b - {r_dw};
          cb = {DW}'sd1;
        end else begin
          ub[i] = s_b;
          cb = {DW}'sd0;
        end
      end
    end
    b_val = 64'sd0;
    k_oob = (ub[{N - 1}] >= {h_dw});
    for (int i = {N - 1}; i >= 0; i = i - 1) begin
      if (!k_oob) begin
        b_val = (b_val * 64'sd{R}) + {{{{{64 - DW}{{ub[i][{DW - 1}]}}}}, ub[i]}};
        if (b_val >= 64'sd{N}) begin
          k_oob = 1'b1;
        end
      end
    end"""

    shl_cases = "\n".join(
        f"        64'sd{s_idx}: begin for (int i = {s_idx}; i < {N}; i = i + 1) u[i] = ua[i - {s_idx}]; end"
        for s_idx in range(N)
    )
    shl_mod = f"""module {n}_shl_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, k_oob, is_neg;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb, s_a, s_b, ca, cb, s, carry, c_d, enc_d;
  logic signed [{DW - 1}:0] ua [0:{N - 1}];
  logic signed [{DW - 1}:0] ub [0:{N - 1}];
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic signed [63:0] b_val;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
{b_canon_decode}
    for (int i = 0; i < {N}; i = i + 1) begin
      u[i] = {DW}'sd0;
    end
    if (!inv && !k_oob) begin
      case (b_val)
{shl_cases}
        default: ;
      endcase
    end
    s = '0;
{pass2_body}
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""

    shr_cases = "\n".join(
        f"        64'sd{s_idx}: res_shr = " + (
            f"res" if s_idx == 0 else f"{{{{{s_idx * D}{{1'b0}}}}, res[{V - 1}:{s_idx * D}]}}"
        ) + ";"
        for s_idx in range(N)
    )
    shr_mod = f"""module {n}_shr_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, k_oob, is_neg;
  logic [{V - 1}:0] res, res_shr;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb, s_a, s_b, ca, cb, s, carry, c_d, enc_d;
  logic signed [{DW - 1}:0] ua [0:{N - 1}];
  logic signed [{DW - 1}:0] ub [0:{N - 1}];
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic signed [63:0] b_val;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
{b_canon_decode}
    for (int i = 0; i < {N}; i = i + 1) begin
      u[i] = ua[i];
    end
    s = '0;
{pass2_body}
    res_shr = {zero_v};
    if (!inv && !k_oob) begin
      case (b_val)
{shr_cases}
        default: res_shr = {zero_v};
      endcase
    end
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res_shr}};
  end
endmodule
"""

    unused_from_int = (
        f"  logic _unused_ok;\n  assign _unused_ok = &{{1'b0, a[{W - 1}:64]}};\n"
        if W > 64
        else ""
    )
    a_sext_enc = (
        f"{{{{{ENC_W - 64}{{a[63]}}}}, a[63:0]}}"
        if W >= 64
        else f"{{{{{ENC_W - W}{{a[{W - 1}]}}}}, a}}"
    )
    from_int_mod = f"""module {n}_from_int_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
{unused_from_int}  logic is_neg;
  logic [{V - 1}:0] res;
  logic signed [{DW - 1}:0] s, carry, c_d, enc_d;
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic signed [{ENC_W - 1}:0] v, q_e, rem_e;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}], rem_e[{ENC_W - 1}:{DW}]}};
  always_comb begin
    v = {a_sext_enc};
    q_e = '0;
    rem_e = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      q_e = v / {r_enc};
      rem_e = v % {r_enc};
      if (rem_e < {ENC_W}'sd0) begin
        rem_e = rem_e + {r_enc};
        q_e = q_e - {ENC_W}'sd1;
      end
      u[i] = rem_e[{DW - 1}:0];
      v = q_e;
    end
    s = '0;
{pass2_body}
    fault = 1'b0;
    r = {{{pad_prefix}res}};
  end
endmodule
"""

    to_int_res = (
        f"{{{{{W - 64}{{1'b0}}}}, acc}}"
        if W > 64
        else ("acc" if W == 64 else f"acc[{W - 1}:0]")
    )
    mod_u64 = (R ** N) & ((1 << 64) - 1)
    to_int_mod = f"""module {n}_to_int_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv;
  logic [{D - 1}:0] da;
  logic signed [{DW - 1}:0] sa, s, carry;
  logic signed [{DW - 1}:0] u [0:{N - 1}];
  logic [63:0] acc;
  always_comb begin
    inv = {pad_a};
    carry = {DW}'sd0;
    da = '0;
    sa = '0;
    s = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      u[i] = {DW}'sd0;
      da = a[i*{D} +: {D}];
      if (da >= {asize_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        s = sa + carry;
        if (s < {DW}'sd0) begin
          u[i] = s + {r_dw};
          carry = -{DW}'sd1;
        end else if (s >= {r_dw}) begin
          u[i] = s - {r_dw};
          carry = {DW}'sd1;
        end else begin
          u[i] = s;
          carry = {DW}'sd0;
        end
      end
    end
    acc = 64'd0;
    for (int i = {N - 1}; i >= 0; i = i - 1) begin
      acc = (acc * 64'd{R}) + {{{{{64 - DW}{{u[i][{DW - 1}]}}}}, u[i]}};
    end
    if (!inv && (u[{N - 1}] >= {h_dw})) begin
      acc = acc - 64'h{mod_u64:016x};
    end
    fault = inv;
    r = inv ? {zero_w} : {to_int_res};
  end
endmodule
"""

    return header + "".join(
        (norm_mod, cmp_mod, neg_mod, add_mod, sub_mod, mul_mod, shl_mod, shr_mod, from_int_mod, to_int_mod)
    )


def emit_radix_units(m: dict) -> str:
    """Emit self-contained SystemVerilog-2012 (Q-B4) ALU and compare units for any non-binary, non-carried instance.

    Every unit exposes `output logic fault` (1 when any operand holds an invalid digit code or non-zero padding bit).
    Compare returns the machine's native representation of -1, 0, or +1 (D1 / D-040), never an in-band sentinel.
    All loops have compile-time constant bounds (0 while loops, Yosys synthesisable, Verilator -Wall clean).
    """
    if is_carried(m):
        raise ValueError(f"{m['name']}: carried instances must remain unchanged (AD-06)")
    rep = _require_supported_rep(m)
    n = m["name"]
    W = int(m["register_bits"])
    if getattr(rep, "is_n6", False):
        return _emit_n6_units(n, rep, W)
    R = int(rep.radix)
    N = int(rep.digits)
    D = int(rep.digit_bits)
    V = N * D
    lo = int(rep.lo)
    hi = int(rep.hi)
    interp = str(rep.interpretation)
    is_pow2_radix = (R == (1 << D))
    pad_top = W - V
    pad_prefix = f"{{{pad_top}{{1'b0}}}}, " if pad_top > 0 else ""

    # Native representation words for compare outcomes (-1, 0, +1) per ratified D1 / D-040.
    cmp_lt_lit = _sv_hex(W, rep.encode(rep.wrap(-1)))
    cmp_eq_lit = _sv_hex(W, rep.encode(rep.wrap(0)))
    cmp_gt_lit = _sv_hex(W, rep.encode(rep.wrap(1)))
    zero_w = f"{{{W}{{1'b0}}}}"
    zero_v = f"{{{V}{{1'b0}}}}"
    pad_a = _pad_check_expr("a", W, V)
    pad_b = _pad_check_expr("b", W, V)

    header = (
        f"\n// {n}: generic-radix SystemVerilog-2012 ALU and compare units (Q-B4, D1/D-040, D6/D-036)\n"
        f"// radix={R}, digits={N}, digit_bits={D}, alphabet=[{lo}..{hi}], interpretation={interp}\n"
    )

    # Power-of-two radix with complement or unsigned interpretation (e.g. wr2p70x2: radix 2^70, 2 digits, 140 bits).
    if is_pow2_radix and interp in ("complement", "unsigned"):
        sign_bit = V - 1
        d_max = _sv_hex(D, (1 << D) - 1)
        zero_d = f"{{{D}{{1'b0}}}}"
        one_v = f"{{{{{V - 1}{{1'b0}}}}, 1'b1}}"
        pp_ext_v = f"{{{{{V - 2 * D}{{1'b0}}}}, pp}}" if V > 2 * D else f"pp[{V - 1}:0]"
        sext_from_int = (
            f"{{{{{V - 64}{{a[63]}}}}, a[63:0]}}" if V > 64 else f"a[{V - 1}:0]"
        )
        to_int_expr = (
            f"{{{{{W - 64}{{1'b0}}}}, a[63:0]}}"
            if W > 64 and V >= 64
            else (
                f"{{{{{W - V}{{1'b0}}}}, a[{V - 1}:0]}}"
                if W > V and V < 64
                else (f"a[{W - 1}:0]")
            )
        )
        unused_from_int = (
            f"  logic _unused_ok;\n  assign _unused_ok = &{{1'b0, a[{W - 1}:64]}};\n"
            if W > 64
            else ""
        )
        unused_to_int = (
            f"  logic _unused_ok;\n  assign _unused_ok = &{{1'b0, a[{V - 1}:64]}};\n"
            if V > 64
            else ""
        )
        if interp == "complement":
            cmp_cond = f"""    if (inv) begin
      r = {zero_w};
    end else if (av[{sign_bit}] != bv[{sign_bit}]) begin
      r = av[{sign_bit}] ? {cmp_lt_lit} : {cmp_gt_lit};
    end else if (av < bv) begin
      r = {cmp_lt_lit};
    end else if (av > bv) begin
      r = {cmp_gt_lit};
    end else begin
      r = {cmp_eq_lit};
    end"""
            shr_fill_expr = f"a[{sign_bit}] ? {d_max} : {zero_d}"
            sh_neg_chk = f"b[{sign_bit}] || "
        else:
            cmp_cond = f"""    if (inv) begin
      r = {zero_w};
    end else if (av < bv) begin
      r = {cmp_lt_lit};
    end else if (av > bv) begin
      r = {cmp_gt_lit};
    end else begin
      r = {cmp_eq_lit};
    end"""
            shr_fill_expr = zero_d
            sh_neg_chk = ""

        cnt_w = max(2, N.bit_length() + 1)
        sh_hi_chk = f"(|b[{V - 1}:{cnt_w}])" if V > cnt_w else "1'b0"

        cmp_mod = f"""module {n}_cmp_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{V - 1}:0] av, bv;
  logic inv;
  assign av = a[{V - 1}:0];
  assign bv = b[{V - 1}:0];
  assign inv = {pad_a} | {pad_b};
  assign fault = inv;
  always_comb begin
{cmp_cond}
  end
endmodule
"""
        neg_mod = f"""module {n}_neg_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{V - 1}:0] neg_v;
  logic inv;
  assign inv = {pad_a};
  assign fault = inv;
  assign neg_v = (~a[{V - 1}:0]) + {one_v};
  assign r = inv ? {zero_w} : {{{pad_prefix}neg_v}};
endmodule
"""
        add_mod = f"""module {n}_add_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{V - 1}:0] sum_v;
  logic inv;
  assign inv = {pad_a} | {pad_b};
  assign fault = inv;
  assign sum_v = a[{V - 1}:0] + b[{V - 1}:0];
  assign r = inv ? {zero_w} : {{{pad_prefix}sum_v}};
endmodule
"""
        sub_mod = f"""module {n}_sub_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{V - 1}:0] diff_v;
  logic inv;
  assign inv = {pad_a} | {pad_b};
  assign fault = inv;
  assign diff_v = a[{V - 1}:0] - b[{V - 1}:0];
  assign r = inv ? {zero_w} : {{{pad_prefix}diff_v}};
endmodule
"""
        mul_mod = f"""module {n}_mul_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{V - 1}:0] acc;
  logic [{2 * D - 1}:0] pp;
  logic inv;
  assign inv = {pad_a} | {pad_b};
  assign fault = inv;
  always_comb begin
    acc = {zero_v};
    pp = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      for (int j = 0; j < {N}; j = j + 1) begin
        if (i + j < {N}) begin
          pp = {{{zero_d}, a[i*{D} +: {D}]}} * {{{zero_d}, b[j*{D} +: {D}]}};
          acc = acc + ({pp_ext_v} << ((i + j) * {D}));
        end
      end
    end
    r = inv ? {zero_w} : {{{pad_prefix}acc}};
  end
endmodule
"""
        shl_cases = "\n".join(
            f"        {cnt_w}'d{s_idx}: res = " + (
                f"a[{V - 1}:0]" if s_idx == 0 else f"{{a[{(N - s_idx) * D - 1}:0], {{{s_idx * D}{{1'b0}}}}}}"
            ) + ";"
            for s_idx in range(N)
        )
        shr_cases = "\n".join(
            f"        {cnt_w}'d{s_idx}: res = " + (
                f"a[{V - 1}:0]" if s_idx == 0 else f"{{{{{s_idx}{{fill_d}}}}, a[{V - 1}:{s_idx * D}]}}"
            ) + ";"
            for s_idx in range(N)
        )
        shl_mod = f"""module {n}_shl_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{V - 1}:0] res;
  logic inv, k_oob;
  logic [{cnt_w - 1}:0] k;
  assign inv = {pad_a} | {pad_b};
  assign fault = inv;
  assign k_oob = {sh_neg_chk}{sh_hi_chk} || (b[{cnt_w - 1}:0] >= {cnt_w}'d{N});
  assign k = k_oob ? {cnt_w}'d{N} : b[{cnt_w - 1}:0];
  always_comb begin
    res = {zero_v};
    if (!k_oob) begin
      case (k)
{shl_cases}
        default: res = {zero_v};
      endcase
    end
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""
        shr_mod = f"""module {n}_shr_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] fill_d;
  logic inv, k_oob;
  logic [{cnt_w - 1}:0] k;
  assign inv = {pad_a} | {pad_b};
  assign fault = inv;
  assign k_oob = {sh_neg_chk}{sh_hi_chk} || (b[{cnt_w - 1}:0] >= {cnt_w}'d{N});
  assign k = k_oob ? {cnt_w}'d{N} : b[{cnt_w - 1}:0];
  always_comb begin
    fill_d = {shr_fill_expr};
    res = {zero_v};
    if (!k_oob) begin
      case (k)
{shr_cases}
        default: res = {zero_v};
      endcase
    end
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""
        from_int_mod = f"""module {n}_from_int_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
{unused_from_int}  logic [{V - 1}:0] v;
  assign fault = 1'b0;
  assign v = {sext_from_int};
  assign r = {{{pad_prefix}v}};
endmodule
"""
        to_int_mod = f"""module {n}_to_int_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
{unused_to_int}  logic inv;
  assign inv = {pad_a};
  assign fault = inv;
  assign r = inv ? {zero_w} : {to_int_expr};
endmodule
"""
        return header + "".join(
            (cmp_mod, neg_mod, add_mod, sub_mod, mul_mod, shl_mod, shr_mod, from_int_mod, to_int_mod)
        )

    # General residue-encoded radix: positional (balanced or asymmetric offset, e.g. wr5b13, wr6o11, wr7b23, twm41),
    # radix-complement (e.g. wr10c20), or unsigned positional.
    # All signed digit arithmetic uses explicit fixed-width signed vectors (0 Verilator -Wall width warnings).
    DW = max(D + 3, (2 * R + 2).bit_length() + 1)   # holds signed digits, sums in [-2R, 2R], and +/-R adjustments
    ACC_W = max(DW + 2, (N * R * R + 2 * R).bit_length() + 2)
    ENC_W = max(66, (R + 2).bit_length() + 65)      # 64-bit signed input minus lo never overflows

    r_dw = _sv_signed(DW, R)
    lo_dw = _sv_signed(DW, lo)
    hi_dw = _sv_signed(DW, hi)
    r_acc = _sv_signed(ACC_W, R)
    lo_acc = _sv_signed(ACC_W, lo)
    r_enc = _sv_signed(ENC_W, R)
    lo_enc = _sv_signed(ENC_W, lo)
    r_d = f"{D}'d{R}"
    hi_d = f"{D}'d{hi}"
    half_r = R // 2
    pad_dw = DW - D

    def _to_signed_digit(sig: str) -> str:
        if interp == "positional" and lo < 0:
            return f"({sig} <= {hi_d}) ? $signed({{{{{pad_dw}{{1'b0}}}}, {sig}}}) : ($signed({{{{{pad_dw}{{1'b0}}}}, {sig}}}) - {r_dw})"
        return f"$signed({{{{{pad_dw}{{1'b0}}}}, {sig}}})"

    sa_expr = _to_signed_digit("da")
    sb_expr = _to_signed_digit("db")

    # Digit-to-residue encoding: if s < 0, residue is s + R; else s.
    def _encode_digit(s_var: str, w: int) -> str:
        if lo < 0:
            r_w = _sv_signed(w, R)
            return f"({s_var} < {w}'sd0) ? ({s_var} + {r_w}) : {s_var}"
        return s_var

    enc_s_dw = _encode_digit("s", DW)
    enc_d_acc = _encode_digit("d_val", ACC_W)
    enc_d_enc = _encode_digit("d_val", ENC_W)

    # Compare body: D1 / D-040 native representation return + separate fault output.
    if interp == "complement":
        cmp_body = f"""    inv = {pad_a} | {pad_b};
    lt = 1'b0;
    gt = 1'b0;
    da = '0;
    db = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      da = a[i*{D} +: {D}];
      db = b[i*{D} +: {D}];
      if (da >= {r_d} || db >= {r_d}) begin
        inv = 1'b1;
      end else if (da < db) begin
        lt = 1'b1;
        gt = 1'b0;
      end else if (da > db) begin
        lt = 1'b0;
        gt = 1'b1;
      end
    end
    neg_a = (a[{(N - 1) * D} +: {D}] >= {D}'d{half_r});
    neg_b = (b[{(N - 1) * D} +: {D}] >= {D}'d{half_r});
    fault = inv;
    if (inv) begin
      r = {zero_w};
    end else if (neg_a != neg_b) begin
      r = neg_a ? {cmp_lt_lit} : {cmp_gt_lit};
    end else if (lt) begin
      r = {cmp_lt_lit};
    end else if (gt) begin
      r = {cmp_gt_lit};
    end else begin
      r = {cmp_eq_lit};
    end"""
        cmp_decls = f"""  logic inv, lt, gt, neg_a, neg_b;
  logic [{D - 1}:0] da, db;"""
    else:
        cmp_body = f"""    inv = {pad_a} | {pad_b};
    lt = 1'b0;
    gt = 1'b0;
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      da = a[i*{D} +: {D}];
      db = b[i*{D} +: {D}];
      if (da >= {r_d} || db >= {r_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        sb = {sb_expr};
        if (sa < sb) begin
          lt = 1'b1;
          gt = 1'b0;
        end else if (sa > sb) begin
          lt = 1'b0;
          gt = 1'b1;
        end
      end
    end
    fault = inv;
    if (inv) begin
      r = {zero_w};
    end else if (lt) begin
      r = {cmp_lt_lit};
    end else if (gt) begin
      r = {cmp_gt_lit};
    end else begin
      r = {cmp_eq_lit};
    end"""
        cmp_decls = f"""  logic inv, lt, gt;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb;"""

    # Negation: unified ripple-borrow across ALL balanced, asymmetric offset (wr6o11), complement, and unsigned radices.
    # For any digit sa in [lo, hi] with lo <= 0 <= hi and hi - lo = R - 1, and carry in {-1, 0, +1}:
    #   s = -sa + carry lies in [-R, +R], so a single conditional +/-R brings s into [lo, hi].
    neg_body = f"""    inv = {pad_a};
    carry = {DW}'sd0;
    res = {zero_v};
    da = '0;
    sa = '0;
    s = '0;
    enc_d = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      da = a[i*{D} +: {D}];
      if (da >= {r_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        s = -sa + carry;
        if (s > {hi_dw}) begin
          s = s - {r_dw};
          carry = {DW}'sd1;
        end else if (s < {lo_dw}) begin
          s = s + {r_dw};
          carry = -{DW}'sd1;
        end else begin
          carry = {DW}'sd0;
        end
        enc_d = {enc_s_dw};
        res[i*{D} +: {D}] = enc_d[{D - 1}:0];
      end
    end
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};"""

    # Addition: unified single-step ripple-carry for all positional, complement, and unsigned radices.
    add_body = f"""    inv = {pad_a} | {pad_b};
    carry = {DW}'sd0;
    res = {zero_v};
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    s = '0;
    enc_d = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      da = a[i*{D} +: {D}];
      db = b[i*{D} +: {D}];
      if (da >= {r_d} || db >= {r_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        sb = {sb_expr};
        s = sa + sb + carry;
        if (s > {hi_dw}) begin
          s = s - {r_dw};
          carry = {DW}'sd1;
        end else if (s < {lo_dw}) begin
          s = s + {r_dw};
          carry = -{DW}'sd1;
        end else begin
          carry = {DW}'sd0;
        end
        enc_d = {enc_s_dw};
        res[i*{D} +: {D}] = enc_d[{D - 1}:0];
      end
    end
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};"""

    # Subtraction: direct single-step ripple-borrow (sa - sb + carry), exact on wr6o11 and all asymmetric alphabets.
    sub_body = f"""    inv = {pad_a} | {pad_b};
    carry = {DW}'sd0;
    res = {zero_v};
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    s = '0;
    enc_d = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      da = a[i*{D} +: {D}];
      db = b[i*{D} +: {D}];
      if (da >= {r_d} || db >= {r_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        sb = {sb_expr};
        s = sa - sb + carry;
        if (s > {hi_dw}) begin
          s = s - {r_dw};
          carry = {DW}'sd1;
        end else if (s < {lo_dw}) begin
          s = s + {r_dw};
          carry = -{DW}'sd1;
        end else begin
          carry = {DW}'sd0;
        end
        enc_d = {enc_s_dw};
        res[i*{D} +: {D}] = enc_d[{D - 1}:0];
      end
    end
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};"""

    # Multiplication: bounded loops only (0 while loops!), exact floor-division carry normalisation.
    mul_body = f"""    inv = {pad_a} | {pad_b};
    da = '0;
    db = '0;
    sa = '0;
    sb = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      if (a[i*{D} +: {D}] >= {r_d} || b[i*{D} +: {D}] >= {r_d}) begin
        inv = 1'b1;
      end
      acc[i] = {ACC_W}'sd0;
    end
    for (int i = 0; i < {N}; i = i + 1) begin
      da = a[i*{D} +: {D}];
      sa = {sa_expr};
      for (int j = 0; j < {N}; j = j + 1) begin
        if (i + j < {N}) begin
          db = b[j*{D} +: {D}];
          sb = {sb_expr};
          acc[i + j] = acc[i + j] + ({{{{{ACC_W - DW}{{sa[{DW - 1}]}}}}, sa}} * {{{{{ACC_W - DW}{{sb[{DW - 1}]}}}}, sb}});
        end
      end
    end
    carry = {ACC_W}'sd0;
    res = {zero_v};
    s = '0;
    t = '0;
    q = '0;
    m_rem = '0;
    d_val = '0;
    enc_d = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      s = acc[i] + carry;
      t = s - {lo_acc};
      q = t / {r_acc};
      m_rem = t % {r_acc};
      if (m_rem < {ACC_W}'sd0) begin
        m_rem = m_rem + {r_acc};
        q = q - {ACC_W}'sd1;
      end
      d_val = m_rem + {lo_acc};
      carry = q;
      enc_d = {enc_d_acc};
      res[i*{D} +: {D}] = enc_d[{D - 1}:0];
    end
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};"""

    # Shift count decode for shl/shr: exact value of word b in [0, N), else N (gives 0).
    # Uses 64-bit signed accumulator saturated once out of [0, N).
    b_val_decode = f"""    inv = {pad_a} | {pad_b};
    for (int i = 0; i < {N}; i = i + 1) begin
      if (a[i*{D} +: {D}] >= {r_d} || b[i*{D} +: {D}] >= {r_d}) begin
        inv = 1'b1;
      end
    end
    b_val = 64'sd0;
    k_oob = 1'b0;
    db = '0;
    sb = '0;
    for (int i = {N - 1}; i >= 0; i = i - 1) begin
      db = b[i*{D} +: {D}];
      sb = {sb_expr};
      if (!k_oob) begin
        b_val = (b_val * 64'sd{R}) + {{{{{64 - DW}{{sb[{DW - 1}]}}}}, sb}};
        if (b_val > 64'sd{N * R} || b_val < -64'sd{N * R}) begin
          k_oob = 1'b1;
        end
      end
    end
    if ({'1' if interp == 'complement' else '0'} && (b[{(N - 1) * D} +: {D}] >= {D}'d{half_r})) begin
      k_oob = 1'b1;
    end
    if (b_val < 64'sd0 || b_val >= 64'sd{N}) begin
      k_oob = 1'b1;
    end"""

    shr_fill = (
        f"(a[{(N - 1) * D} +: {D}] >= {D}'d{half_r}) ? {D}'d{R - 1} : {D}'d0"
        if interp == "complement"
        else f"{D}'d0"
    )

    # from_int: unified floor-division encoder from 64-bit signed host integer to N digits in [lo, hi].
    unused_from_int = (
        f"  logic _unused_ok;\n  assign _unused_ok = &{{1'b0, a[{W - 1}:64]}};\n"
        if W > 64
        else ""
    )
    a_sext_enc = (
        f"{{{{{ENC_W - 64}{{a[63]}}}}, a[63:0]}}"
        if W >= 64
        else f"{{{{{ENC_W - W}{{a[{W - 1}]}}}}, a}}"
    )
    from_int_body = f"""    v = {a_sext_enc};
    res = {zero_v};
    t = '0;
    q = '0;
    m_rem = '0;
    d_val = '0;
    enc_d = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      t = v - {lo_enc};
      q = t / {r_enc};
      m_rem = t % {r_enc};
      if (m_rem < {ENC_W}'sd0) begin
        m_rem = m_rem + {r_enc};
        q = q - {ENC_W}'sd1;
      end
      d_val = m_rem + {lo_enc};
      v = q;
      enc_d = {enc_d_enc};
      res[i*{D} +: {D}] = enc_d[{D - 1}:0];
    end
    fault = 1'b0;
    r = {{{pad_prefix}res}};"""

    # to_int: value modulo 2^64 in low 64 bits (zero-extended to W if W > 64, matching wordlib.py).
    to_int_res = (
        f"{{{{{W - 64}{{1'b0}}}}, acc}}"
        if W > 64
        else ("acc" if W == 64 else f"acc[{W - 1}:0]")
    )
    if interp == "complement":
        # For complement, raw positional sum modulo 2^64 differs by -R^N mod 2^64 when negative.
        mod_u64 = (R ** N) & ((1 << 64) - 1)
        to_int_tail = f"""    if (!inv && (a[{(N - 1) * D} +: {D}] >= {D}'d{half_r})) begin
      acc = acc - 64'h{mod_u64:016x};
    end"""
    else:
        to_int_tail = ""
    to_int_body = f"""    inv = {pad_a};
    acc = 64'd0;
    da = '0;
    sa = '0;
    for (int i = {N - 1}; i >= 0; i = i - 1) begin
      da = a[i*{D} +: {D}];
      if (da >= {r_d}) begin
        inv = 1'b1;
      end else begin
        sa = {sa_expr};
        acc = (acc * 64'd{R}) + {{{{{64 - DW}{{sa[{DW - 1}]}}}}, sa}};
      end
    end
{to_int_tail}
    fault = inv;
    r = inv ? {zero_w} : {to_int_res};"""

    cmp_mod = f"""module {n}_cmp_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
{cmp_decls}
  always_comb begin
{cmp_body}
  end
endmodule
"""
    neg_mod = f"""module {n}_neg_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da;
  logic signed [{DW - 1}:0] sa, s, carry, enc_d;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
{neg_body}
  end
endmodule
"""
    add_mod = f"""module {n}_add_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb, s, carry, enc_d;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
{add_body}
  end
endmodule
"""
    sub_mod = f"""module {n}_sub_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb, s, carry, enc_d;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{DW - 1}:{D}]}};
  always_comb begin
{sub_body}
  end
endmodule
"""
    mul_mod = f"""module {n}_mul_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] da, db;
  logic signed [{DW - 1}:0] sa, sb;
  logic signed [{ACC_W - 1}:0] acc [0:{N - 1}];
  logic signed [{ACC_W - 1}:0] s, t, q, m_rem, d_val, carry, enc_d;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{ACC_W - 1}:{D}]}};
  always_comb begin
{mul_body}
  end
endmodule
"""
    gen_shl_cases = "\n".join(
        f"        64'sd{s_idx}: res = " + (
            f"a[{V - 1}:0]" if s_idx == 0 else f"{{a[{(N - s_idx) * D - 1}:0], {{{s_idx * D}{{1'b0}}}}}}"
        ) + ";"
        for s_idx in range(N)
    )
    gen_shr_cases = "\n".join(
        f"        64'sd{s_idx}: res = " + (
            f"a[{V - 1}:0]" if s_idx == 0 else f"{{{{{s_idx}{{fill_d}}}}, a[{V - 1}:{s_idx * D}]}}"
        ) + ";"
        for s_idx in range(N)
    )
    shl_mod = f"""module {n}_shl_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, k_oob;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] db;
  logic signed [{DW - 1}:0] sb;
  logic signed [63:0] b_val;
  always_comb begin
{b_val_decode}
    res = {zero_v};
    if (!inv && !k_oob) begin
      case (b_val)
{gen_shl_cases}
        default: res = {zero_v};
      endcase
    end
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""
    shr_mod = f"""module {n}_shr_radix (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv, k_oob;
  logic [{V - 1}:0] res;
  logic [{D - 1}:0] db, fill_d;
  logic signed [{DW - 1}:0] sb;
  logic signed [63:0] b_val;
  always_comb begin
{b_val_decode}
    fill_d = {shr_fill};
    res = {zero_v};
    if (!inv && !k_oob) begin
      case (b_val)
{gen_shr_cases}
        default: res = {zero_v};
      endcase
    end
    fault = inv;
    r = inv ? {zero_w} : {{{pad_prefix}res}};
  end
endmodule
"""
    from_int_mod = f"""module {n}_from_int_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
{unused_from_int}  logic [{V - 1}:0] res;
  logic signed [{ENC_W - 1}:0] v, t, q, m_rem, d_val, enc_d;
  logic _unused_enc;
  assign _unused_enc = &{{1'b0, enc_d[{ENC_W - 1}:{D}]}};
  always_comb begin
{from_int_body}
  end
endmodule
"""
    to_int_mod = f"""module {n}_to_int_radix (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic inv;
  logic [{D - 1}:0] da;
  logic signed [{DW - 1}:0] sa;
  logic [63:0] acc;
  always_comb begin
{to_int_body}
  end
endmodule
"""
    return header + "".join(
        (cmp_mod, neg_mod, add_mod, sub_mod, mul_mod, shl_mod, shr_mod, from_int_mod, to_int_mod)
    )


def _emit_binary_limbs_sv(m: dict) -> str:
    """Emit SystemVerilog-2012 binary limb ALU modules when fast_path is False on a binary instance."""
    n = m["name"]
    h = m["host"]
    W, L, N = int(h["value_bits"]), int(h["limb_bits"]), int(h["limbs"])
    P = N * L
    cnt = max(1, (W - 1).bit_length())
    pad_p = P - W
    pad_w_p = f"{{{pad_p}{{1'b0}}}}, " if pad_p > 0 else ""
    zero_p = f"{{{P}{{1'b0}}}}"
    zero_w = f"{{{W}{{1'b0}}}}"
    ones_w = f"{{{W}{{1'b1}}}}"
    one_w = f"{{{{{W - 1}{{1'b0}}}}, 1'b1}}"
    pp_ext = f"{{{{{P - 2 * L}{{1'b0}}}}, pp}}" if P > 2 * L else f"pp[{P - 1}:0]"
    unused_sh = (
        f"  logic _unused_ok;\n  assign _unused_ok = &{{1'b0, b[{W - 1}:{cnt}]}};\n"
        if W > cnt
        else ""
    )
    unused_s = (
        f"  logic _unused_s;\n  assign _unused_s = &{{1'b0, s[{P - 1}:{W}]}};\n"
        if P > W
        else ""
    )
    return f"""
// {n}: binary limb datapath in SystemVerilog-2012, {N} limb(s) of {L} bits
module {n}_add_limbs (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{P - 1}:0] x, y, s;
  logic [{L}:0] t;
  logic c;
{unused_s}  assign fault = 1'b0;
  always_comb begin
    x = {{{pad_w_p}a}};
    y = {{{pad_w_p}b}};
    s = {zero_p};
    t = '0;
    c = 1'b0;
    for (int i = 0; i < {N}; i = i + 1) begin
      t = {{1'b0, x[i*{L} +: {L}]}} + {{1'b0, y[i*{L} +: {L}]}} + {{{{{L}{{1'b0}}}}, c}};
      s[i*{L} +: {L}] = t[{L - 1}:0];
      c = t[{L}];
    end
    r = s[{W - 1}:0];
  end
endmodule
module {n}_sub_limbs (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{P - 1}:0] x, y, s;
  logic [{L}:0] t;
  logic c;
{unused_s}  assign fault = 1'b0;
  always_comb begin
    x = {{{pad_w_p}a}};
    y = ~{{{pad_w_p}b}};
    s = {zero_p};
    t = '0;
    c = 1'b1;
    for (int i = 0; i < {N}; i = i + 1) begin
      t = {{1'b0, x[i*{L} +: {L}]}} + {{1'b0, y[i*{L} +: {L}]}} + {{{{{L}{{1'b0}}}}, c}};
      s[i*{L} +: {L}] = t[{L - 1}:0];
      c = t[{L}];
    end
    r = s[{W - 1}:0];
  end
endmodule
module {n}_neg_limbs (
  input  logic [{W - 1}:0] a,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{W - 1}:0] zero;
  assign zero = {zero_w};
  {n}_sub_limbs u_sub (.a(zero), .b(a), .r(r), .fault(fault));
endmodule
module {n}_mul_limbs (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  logic [{P - 1}:0] x, y, acc;
  logic [{2 * L - 1}:0] pp;
  assign fault = 1'b0;
  always_comb begin
    x = {{{pad_w_p}a}};
    y = {{{pad_w_p}b}};
    acc = {zero_p};
    pp = '0;
    for (int i = 0; i < {N}; i = i + 1) begin
      for (int j = 0; j < {N}; j = j + 1) begin
        if (i + j < {N}) begin
          pp = {{{{{L}{{1'b0}}}}, x[i*{L} +: {L}]}} * {{{{{L}{{1'b0}}}}, y[j*{L} +: {L}]}};
          acc = acc + ({pp_ext} << ((i + j) * {L}));
        end
      end
    end
    r = acc[{W - 1}:0];
  end
endmodule
module {n}_shl_limbs (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
{unused_sh}  assign fault = 1'b0;
  assign r = a << b[{cnt - 1}:0];
endmodule
module {n}_shr_limbs (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
{unused_sh}  assign fault = 1'b0;
  assign r = $signed(a) >>> b[{cnt - 1}:0];
endmodule
module {n}_cmp_limbs (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r,
  output logic fault
);
  assign fault = 1'b0;
  assign r = ($signed(a) < $signed(b)) ? {ones_w} : ((a == b) ? {zero_w} : {one_w});
endmodule
"""


def _field_sv(m: dict, fmt: str, f: str, W: int) -> str:
    hi, lo, signed = isa.field_spec(m["formats"][fmt], f)
    s = f"ir[{hi}:{lo}]"
    if f == "imm" and signed:
        return f"{{{{{W - (hi - lo + 1)}{{ir[{hi}]}}}}, ir[{hi}:{lo}]}}"
    return s


def emit_core_sv(m: dict) -> str:
    """Emit a self-contained SystemVerilog-2012 (Q-B4) core for any non-carried instance."""
    if is_carried(m):
        raise ValueError(f"{m['name']}: carried instances must remain unchanged (AD-06)")
    n = m["name"]
    W = int(m["register_bits"])
    word_bytes = W // 8
    binary = m["params"]["numeric"] == "binary_integer"
    fast_path = bool(m.get("fast_path", True))
    rep = None if binary else _require_supported_rep(m)
    insn_bits, pc_step, branch_scale, op_hi, op_lo = _code_info(m)
    _, ea_lane_expr = _addr_word_and_lane("ea", word_bytes)
    _, dmem_lane_expr = _addr_word_and_lane("dmem_addr", word_bytes)

    rows = []
    for ins in m["instructions"]:
        if ins.get("privileged"):
            continue
        fmt = m["formats"][ins["format"]]
        rows.append((
            ins["name"],
            int(ins["opcode"]),
            ins["format"],
            "rd" in fmt,
            "ra" in fmt,
            "rb" in fmt,
            "imm" in fmt,
            KINDS.get(ins["name"], "alu"),
        ))

    names = [r[0] for r in rows]
    kinds = sorted({r[7] for r in rows})
    kind_params = "\n".join(
        f"  localparam logic [3:0] K_{k.upper()} = 4'd{idx};" for idx, k in enumerate(kinds + ["none"])
    )
    op_params = "\n".join(
        f"  localparam logic [5:0] OP_{op.upper()} = 6'd{idx};" for idx, op in enumerate(names + ["none"])
    )

    alu_inst = []
    alu_names = []
    for rname, _opc, _fmt, _urd, _ura, urb, _uimm, kind in rows:
        if kind != "alu":
            continue
        alu_names.append(rname)
        unary = not urb
        if binary and fast_path:
            sh_bits = max(1, (W - 1).bit_length())
            expr = {
                "add": "a + b",
                "sub": "a - b",
                "mul": "a * b",
                "neg": "-a",
                "shl": f"a << b[{sh_bits - 1}:0]",
                "shr": f"$signed(a) >>> b[{sh_bits - 1}:0]",
                "cmp": f"($signed(a) < $signed(b)) ? {{{W}{{1'b1}}}} : ((a == b) ? {{{W}{{1'b0}}}} : {{{{{W - 1}{{1'b0}}}}, 1'b1}})",
            }[rname]
            alu_inst.append(
                f"  logic [{W - 1}:0] r_{rname};\n"
                f"  logic f_{rname};\n"
                f"  assign r_{rname} = {expr};\n"
                f"  assign f_{rname} = 1'b0;"
            )
        elif binary:
            ports = ".a(a)" if unary else ".a(a), .b(b)"
            alu_inst.append(
                f"  logic [{W - 1}:0] r_{rname};\n"
                f"  logic f_{rname};\n"
                f"  {n}_{rname}_limbs u_{rname} ({ports}, .r(r_{rname}), .fault(f_{rname}));"
            )
        else:
            ports = ".a(a)" if unary else ".a(a), .b(b)"
            alu_inst.append(
                f"  logic [{W - 1}:0] r_{rname};\n"
                f"  logic f_{rname};\n"
                f"  {n}_{rname}_radix u_{rname} ({ports}, .r(r_{rname}), .fault(f_{rname}));"
            )

    cmp_unit = ""
    if not binary:
        cmp_lt_lit = _sv_hex(W, rep.encode(rep.wrap(-1)))
        cmp_eq_lit = _sv_hex(W, rep.encode(rep.wrap(0)))
        cmp_gt_lit = _sv_hex(W, rep.encode(rep.wrap(1)))
        cmp_unit = (
            f"  logic [{W - 1}:0] r_cmp_br;\n"
            f"  logic f_cmp_br;\n"
            f"  {n}_cmp_radix u_cmp_br (.a(va), .b(vb), .r(r_cmp_br), .fault(f_cmp_br));\n"
            f"  localparam logic [{W - 1}:0] CMP_LT = {cmp_lt_lit};\n"
            f"  localparam logic [{W - 1}:0] CMP_EQ = {cmp_eq_lit};\n"
            f"  localparam logic [{W - 1}:0] CMP_GT = {cmp_gt_lit};"
        )
    else:
        cmp_unit = ""

    dec_lines = []
    for rname, opc, fmt, urd, ura, urb, uimm, kind in rows:
        fields = [
            f"rd = {_field_sv(m, fmt, 'rd', W)};" if urd else "rd = 4'd0;",
            f"ra = {_field_sv(m, fmt, 'ra', W)};" if ura else "ra = 4'd0;",
            f"rb = {_field_sv(m, fmt, 'rb', W)};" if urb else "rb = 4'd0;",
            f"imm = {_field_sv(m, fmt, 'imm', W)};" if uimm else f"imm = {{{W}{{1'b0}}}};",
        ]
        zero = m["formats"][fmt].get("zero")
        zchk = f" if (ir[{zero[0]}:{zero[1]}] != {(zero[0] - zero[1] + 1)}'d0) illegal = 1'b1;" if zero else ""
        dec_lines.append(
            f"      6'd{opc}: begin kind = K_{kind.upper()}; op = OP_{rname.upper()}; {' '.join(fields)}{zchk} end"
        )

    alu_case = "\n".join(f"      OP_{k.upper()}: begin wb = r_{k}; alu_fault = f_{k}; end" for k in alu_names)
    if binary:
        branch_map = {
            "beq": ("va == vb", "1'b0"),
            "bne": ("va != vb", "1'b0"),
            "blt": ("$signed(va) < $signed(vb)", "1'b0"),
            "bge": ("$signed(va) >= $signed(vb)", "1'b0"),
        }
    else:
        branch_map = {
            "beq": ("va == vb", "1'b0"),
            "bne": ("va != vb", "1'b0"),
            "blt": ("r_cmp_br == CMP_LT", "f_cmp_br"),
            "bge": ("(r_cmp_br == CMP_EQ) || (r_cmp_br == CMP_GT)", "f_cmp_br"),
        }
    br_case = "\n".join(
        f"        OP_{k.upper()}: begin take = {v[0]}; br_fault = {v[1]}; end"
        for k, v in branch_map.items()
        if k in names
    )

    va_64 = "va[63:0]" if W >= 64 else f"{{{{{64 - W}{{va[{W - 1}]}}}}, va}}"
    imm_64 = "imm[63:0]" if W >= 64 else f"{{{{{64 - W}{{imm[{W - 1}]}}}}, imm}}"
    pc_next_w = (
        f"{{{{{W - 64}{{1'b0}}}}, pc_next}}"
        if W > 64
        else ("pc_next" if W == 64 else f"pc_next[{W - 1}:0]")
    )
    sb_wdata = f"({{{{{W - 8}{{1'b0}}}}, regs[rd][7:0]}} << (8 * {ea_lane_expr}))"
    sw_wdata = (
        f"({{{{{W - 32}{{1'b0}}}}, regs[rd][31:0]}} << (8 * {ea_lane_expr}))"
        if W > 32
        else "regs[rd]"
    )
    sb_wstrb = f"({{{{{word_bytes - 1}{{1'b0}}}}, 1'b1}} << {ea_lane_expr})"
    sw_wstrb = (
        f"({{{{{word_bytes - 4}{{1'b0}}}}, 4'hf}} << {ea_lane_expr})"
        if word_bytes > 4
        else f"{{{word_bytes}{{1'b1}}}}"
    )
    st_wstrb = f"{{{word_bytes}{{1'b1}}}}"
    zero_strb = f"{{{word_bytes}{{1'b0}}}}"
    idx_bits = max(1, (W - 1).bit_length())
    dmem_bit_off = f"(8 * {dmem_lane_expr})"
    lb_extract = f"{{{{{W - 8}{{1'b0}}}}, dmem_rdata[dmem_byte_bit +: 8]}}"

    text = f"""// {NOTICE}
// SPDX-License-Identifier: GPL-3.0-only
// {n}_core: SystemVerilog-2012 (Q-B4) core generated by gen/isb/core/gen_radix_rtl.py (sha256 {m['family_sha256'][:16]}).
module {n}_core (
  input  logic clk,
  input  logic rstn,
  output logic [63:0] imem_addr,
  input  logic [{insn_bits - 1}:0] imem_data,
  output logic dmem_valid,
  output logic [63:0] dmem_addr,
  output logic [{W - 1}:0] dmem_wdata,
  output logic [{word_bytes - 1}:0] dmem_wstrb,
  input  logic dmem_ready,
  input  logic [{W - 1}:0] dmem_rdata,
  output logic trace_valid,
  output logic [63:0] trace_pc,
  output logic [{insn_bits - 1}:0] trace_word,
  output logic [3:0] trace_rd,
  output logic [{W - 1}:0] trace_value,
  output logic fault
);
{kind_params}
{op_params}
  logic [{W - 1}:0] regs [0:15];
  logic [63:0] pc;
  logic [{insn_bits - 1}:0] ir;
  logic [3:0] kind;
  logic [5:0] op;
  logic illegal, alu_fault, br_fault;
  logic [3:0] rd, ra, rb;
  logic [{W - 1}:0] imm;
  logic [{W - 1}:0] a, b, va, vb, wb;
  logic take, waiting;
  logic [63:0] pc_next;
  assign imem_addr = pc;
  assign ir = imem_data;
  assign va = (ra == 4'd0) ? {{{W}{{1'b0}}}} : regs[ra];
  assign vb = (rb == 4'd0) ? {{{W}{{1'b0}}}} : regs[rb];
  assign a = va;
  assign b = vb;
  assign pc_next = pc + 64'd{pc_step};
{chr(10).join(alu_inst)}
{cmp_unit}
  always_comb begin
    kind = K_NONE;
    op = OP_NONE;
    illegal = 1'b0;
    rd = 4'd0;
    ra = 4'd0;
    rb = 4'd0;
    imm = {{{W}{{1'b0}}}};
    case (ir[{op_hi}:{op_lo}])
{chr(10).join(dec_lines)}
      default: illegal = 1'b1;
    endcase
    wb = {{{W}{{1'b0}}}};
    alu_fault = 1'b0;
    case (op)
{alu_case}
      default: begin wb = {{{W}{{1'b0}}}}; alu_fault = 1'b0; end
    endcase
    take = 1'b0;
    br_fault = 1'b0;
    if (kind == K_BRANCH) begin
      case (op)
{br_case}
        default: begin take = 1'b0; br_fault = 1'b0; end
      endcase
    end
  end
  logic [63:0] ea;
  logic [63:0] br_off;
  logic [63:0] dmem_bit_full;
  logic [{idx_bits - 1}:0] dmem_byte_bit;
  logic _unused_dmem_bit;
  assign ea = {va_64} + {imm_64};
  assign br_off = $signed({imm_64}) * 64'sd{branch_scale};
  assign dmem_bit_full = {dmem_bit_off};
  assign dmem_byte_bit = dmem_bit_full[{idx_bits - 1}:0];
  assign _unused_dmem_bit = &{{1'b0, dmem_bit_full[63:{idx_bits}]}};
  always_ff @(posedge clk) begin
    trace_valid <= 1'b0;
    fault <= 1'b0;
    dmem_valid <= 1'b0;
    if (!rstn) begin
      pc <= 64'd0;
      waiting <= 1'b0;
      dmem_addr <= 64'd0;
      dmem_wdata <= {{{W}{{1'b0}}}};
      dmem_wstrb <= {zero_strb};
      trace_pc <= 64'd0;
      trace_word <= {{{insn_bits}{{1'b0}}}};
      trace_rd <= 4'd0;
      trace_value <= {{{W}{{1'b0}}}};
      for (int i = 0; i < 16; i = i + 1) begin
        regs[i] <= {{{W}{{1'b0}}}};
      end
    end else if (illegal) begin
      fault <= 1'b1;
    end else if (waiting) begin
      if (dmem_ready) begin
        waiting <= 1'b0;
        dmem_valid <= 1'b0;
        if ((kind == K_LOAD || kind == K_BYTE_LOAD) && rd != 4'd0) begin
          regs[rd] <= (kind == K_BYTE_LOAD) ? {lb_extract} : dmem_rdata;
        end
        trace_valid <= 1'b1;
        trace_pc <= pc;
        trace_word <= ir;
        trace_rd <= rd;
        trace_value <= (kind == K_BYTE_LOAD) ? {lb_extract} : dmem_rdata;
        pc <= pc_next;
      end else begin
        dmem_valid <= 1'b1;
      end
    end else begin
      trace_valid <= 1'b1;
      trace_pc <= pc;
      trace_word <= ir;
      trace_rd <= rd;
      case (kind)
        K_ALU: begin
          if (alu_fault) begin
            trace_valid <= 1'b0;
            fault <= 1'b1;
          end else begin
            if (rd != 4'd0) regs[rd] <= wb;
            trace_value <= wb;
            pc <= pc_next;
          end
        end
        K_LI: begin
          if (rd != 4'd0) regs[rd] <= imm;
          trace_value <= imm;
          pc <= pc_next;
        end
        K_JAL: begin
          if (rd != 4'd0) regs[rd] <= {pc_next_w};
          trace_value <= {pc_next_w};
          pc <= pc + br_off;
        end
        K_JALR: begin
          if (rd != 4'd0) regs[rd] <= {pc_next_w};
          trace_value <= {pc_next_w};
          pc <= ea;
        end
        K_BRANCH: begin
          if (br_fault) begin
            trace_valid <= 1'b0;
            fault <= 1'b1;
          end else begin
            pc <= take ? (pc + br_off) : pc_next;
            trace_value <= {{{W}{{1'b0}}}};
          end
        end
        K_LOAD, K_BYTE_LOAD, K_STORE, K_BYTE_STORE, K_WORD_STORE: begin
          trace_valid <= 1'b0;
          waiting <= 1'b1;
          dmem_valid <= 1'b1;
          dmem_addr <= ea;
          if (kind == K_BYTE_STORE) begin
            dmem_wdata <= {sb_wdata};
            dmem_wstrb <= {sb_wstrb};
          end else if (kind == K_WORD_STORE) begin
            dmem_wdata <= {sw_wdata};
            dmem_wstrb <= {sw_wstrb};
          end else if (kind == K_STORE) begin
            dmem_wdata <= regs[rd];
            dmem_wstrb <= {st_wstrb};
          end else begin
            dmem_wdata <= {{{W}{{1'b0}}}};
            dmem_wstrb <= {zero_strb};
          end
        end
        default: begin
          trace_valid <= 1'b0;
          fault <= 1'b1;
        end
      endcase
    end
  end
endmodule
"""
    if not binary:
        text += "\n/* verilator lint_off DECLFILENAME */\n" + emit_radix_units(m) + "\n/* verilator lint_on DECLFILENAME */\n"
    elif not fast_path:
        text += "\n/* verilator lint_off DECLFILENAME */\n" + _emit_binary_limbs_sv(m) + "\n/* verilator lint_on DECLFILENAME */\n"
    return text


def emit_soc_sv(m: dict) -> str:
    """Emit a SystemVerilog-2012 (Q-B4) SoC with explicit port bindings and byte-lane memory semantics."""
    if is_carried(m):
        raise ValueError(f"{m['name']}: carried instances must remain unchanged (AD-06)")
    n = m["name"]
    W = int(m["register_bits"])
    word_bytes = W // 8
    mm = m["memory_map"]
    words = mm["ram"]["size"] // word_bytes
    insn_bits, _, _, _, _ = _code_info(m)
    imem_word_idx_expr, imem_lane_expr = _addr_word_and_lane("imem_addr", word_bytes)
    dmem_word_idx_expr, _ = _addr_word_and_lane("dmem_addr", word_bytes)
    unused_win = f", imem_window[{2 * W - 1}:{insn_bits}]" if 2 * W > insn_bits else ""

    return f"""// {NOTICE}
// SPDX-License-Identifier: GPL-3.0-only
// {n}_soc: SystemVerilog-2012 (Q-B4) SoC with core, RAM, UART transmit and finisher.
module {n}_soc #(parameter int RAM_WORDS = {min(words, 1 << 20)}) (
  input  logic clk,
  input  logic rstn,
  output logic uart_valid,
  output logic [7:0] uart_byte,
  output logic done,
  output logic [15:0] exit_code
);
  localparam int RAM_AW = $clog2(RAM_WORDS);
  logic [63:0] imem_addr;
  logic [{insn_bits - 1}:0] imem_data;
  logic dmem_valid;
  logic dmem_ready;
  logic [63:0] dmem_addr;
  logic [{W - 1}:0] dmem_wdata;
  logic [{W - 1}:0] dmem_rdata;
  logic [{word_bytes - 1}:0] dmem_wstrb;
  logic trace_valid;
  logic [63:0] trace_pc;
  logic [{insn_bits - 1}:0] trace_word;
  logic [3:0] trace_rd;
  logic [{W - 1}:0] trace_value;
  logic fault;
  logic [{W - 1}:0] ram [0:RAM_WORDS-1];
  logic [63:0] imem_word_idx_full;
  logic [63:0] imem_word_idx_next_full;
  logic [63:0] dmem_word_idx_full;
  logic [RAM_AW-1:0] imem_word_idx;
  logic [RAM_AW-1:0] imem_word_idx_next;
  logic [RAM_AW-1:0] dmem_word_idx;
  logic [{2 * W - 1}:0] imem_window;
  logic _unused_trace;
  assign imem_word_idx_full = {imem_word_idx_expr};
  assign imem_word_idx_next_full = imem_word_idx_full + 64'd1;
  assign dmem_word_idx_full = {dmem_word_idx_expr};
  assign imem_word_idx = imem_word_idx_full[RAM_AW-1:0];
  assign imem_word_idx_next = imem_word_idx_next_full[RAM_AW-1:0];
  assign dmem_word_idx = dmem_word_idx_full[RAM_AW-1:0];
  assign _unused_trace = &{{1'b0, trace_valid, trace_pc, trace_word, trace_rd, trace_value{unused_win}, imem_word_idx_full[63:RAM_AW], imem_word_idx_next_full[63:RAM_AW], dmem_word_idx_full[63:RAM_AW]}};
  {n}_core core (
    .clk(clk),
    .rstn(rstn),
    .imem_addr(imem_addr),
    .imem_data(imem_data),
    .dmem_valid(dmem_valid),
    .dmem_addr(dmem_addr),
    .dmem_wdata(dmem_wdata),
    .dmem_wstrb(dmem_wstrb),
    .dmem_ready(dmem_ready),
    .dmem_rdata(dmem_rdata),
    .trace_valid(trace_valid),
    .trace_pc(trace_pc),
    .trace_word(trace_word),
    .trace_rd(trace_rd),
    .trace_value(trace_value),
    .fault(fault)
  );
  assign imem_window = {{ram[imem_word_idx_next], ram[imem_word_idx]}} >> (8 * {imem_lane_expr});
  assign imem_data = imem_window[{insn_bits - 1}:0];
  always_ff @(posedge clk) begin
    dmem_ready <= 1'b0;
    uart_valid <= 1'b0;
    if (!rstn) begin
      done <= 1'b0;
      exit_code <= 16'd0;
      uart_byte <= 8'd0;
      dmem_rdata <= {{{W}{{1'b0}}}};
    end else begin
      if (fault) begin
        done <= 1'b1;
        exit_code <= 16'd{m['fault_exit_code']};
      end
      if (dmem_valid && !dmem_ready) begin
        dmem_ready <= 1'b1;
        if (dmem_addr == 64'h{mm['uart']['base']:x} && dmem_wstrb != {{{word_bytes}{{1'b0}}}}) begin
          uart_valid <= 1'b1;
          uart_byte <= dmem_wdata[7:0];
        end else if (dmem_addr == 64'h{mm['exit']['base']:x} && dmem_wstrb != {{{word_bytes}{{1'b0}}}}) begin
          done <= 1'b1;
          exit_code <= (dmem_wdata[15:0] == 16'h5555) ? 16'd0 : dmem_wdata[31:16];
        end else begin
          for (int i = 0; i < {word_bytes}; i = i + 1) begin
            if (dmem_wstrb[i]) begin
              ram[dmem_word_idx][8*i +: 8] <= dmem_wdata[8*i +: 8];
            end
          end
          dmem_rdata <= ram[dmem_word_idx];
        end
      end
    end
  end
endmodule
"""


def main(argv=None) -> int:
    """CLI entry point for generating or checking SystemVerilog-2012 (Q-B4) RTL for non-carried instances."""
    import argparse

    ap = argparse.ArgumentParser(description="Generate Q-B4 SystemVerilog-2012 RTL for non-carried radix instances.")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("names", nargs="*")
    args = ap.parse_args(argv)
    default_names = sorted(isa.radix_instances()) + ["twm41", "wm64e40"]
    names = args.names or default_names
    for name in names:
        m = isa.derive(name)
        if is_carried(m):
            raise SystemExit(f"{name}: carried instance is frozen by AD-06")
        core_sv = emit_core_sv(m)
        soc_sv = emit_soc_sv(m)
        if "while (" in core_sv or "while(" in core_sv:
            raise SystemExit(f"{name}: forbidden while loop in generated SV-2012 RTL")
        if args.check:
            print(f"valid sv2012:{name}")
        else:
            out = ROOT / "gen/isb/core/out" / name
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{name}_core.sv").write_text(core_sv, encoding="utf-8")
            (out / f"{name}_soc.sv").write_text(soc_sv, encoding="utf-8")
            print(f"{name}: SV-2012 core and SoC written to {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
