# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC1 WM-CORE: synthesizable, cycle-accurate core for any word-machine instance (ARCHITECTURE_SPINE.md, RC1).

  python3 gen/isb/core/gen_wmcore.py [NAME ...]        writes gen/isb/core/out/<m>/{<m>_core.sv,<m>_soc.sv,tb.cpp}

Micro-architecture: single issue, two stages (fetch, execute); 16 x register_bits register file, r0 reads zero and
ignores writes; loads and stores take one extra cycle on the data port; branch and jal offsets are in words
(pc + 4 * imm, as the family specification states); an illegal word or a non-zero zero field writes
0x3333 + (fault_exit_code << 16) to the finisher. Binary instances bind ALU operations to SystemVerilog operators;
other numeric instances bind to the generated units gen/hdl/units/<numeric>/sv/<prefix>_<op><digits>.sv.
Memory map (from the instance): RAM at ram.base, UART transmit byte at uart.base, finisher at exit.base."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402

N = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
KINDS = {"li": "li", "ld": "load", "st": "store", "lb": "byte_load", "sb": "byte_store", "sw": "word_store",
         "beq": "branch", "bne": "branch", "blt": "branch", "bge": "branch", "jal": "jal", "jalr": "jalr"}


@dataclass
class DecodeRow:
    """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-001
    Tested by: none yet (phase 5 names one)"""
    name: str
    opcode: int
    fmt: str
    uses_rd: bool
    uses_ra: bool
    uses_rb: bool
    uses_imm: bool
    kind: str


@dataclass
class AluBinding:
    """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-002
    Tested by: none yet (phase 5 names one)"""
    module: str | None          # None: a SystemVerilog operator
    expr: str                   # operator expression for binary instances
    unary: bool = False
    ports: dict = field(default_factory=dict)


class CoreGen:
    """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-003
    Tested by: tests/isb/test_atomics_and_priv_tools.py::test_cas_in_spec_and_allocated, tests/isb/test_priv_rtl.py::test_csr_unit_has_every_number, tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
    def datapath_limbs(self, lay) -> str:
        """→ the datapath for instances whose word is wider than the RTL's native width, as limbs with carries

        Errors and invariants: only for the instances of D18 that are taken to RTL; the bwm and twm cores unchanged
        Why a function of its own: the same layout drives emulator and RTL
        Traces: MRD REP-02, HDL-09 | Design: DES-WM-RTL-103
        Tested by: tests/isb/test_wmcore.py::test_limb_datapath_vectors
        """
        # One module per operation of binary_integer, each written over limbs of the host layout with explicit carries, so
        # the RTL and the emulator (wm_word.c) follow one layout. The words are W bits; the limbs cover N x L bits and the
        # result is cut back to W bits, which is the wrap at the value bits. Single cycle: the limbs are structure, not time.
        if lay.radix != 2:
            raise ValueError(f"{self.n}: the RTL datapath of a ternary instance wider than one host word is not designed "
                             "(twm41 runs in the emulator, Part G)")
        W, L, N = lay.value_bits, lay.limb_bits, lay.limbs
        P = N * L
        cnt = max(1, (W - 1).bit_length())
        n = self.n
        head = f"\n// {n}: the limb datapath, {N} limb(s) of {L} bits (DES-WM-RTL-103, gen/isb/core/gen_wmcore.py)\n"
        add = f"""module {n}_add_limbs (input logic [{W - 1}:0] a, input logic [{W - 1}:0] b, output logic [{W - 1}:0] r);
  always_comb begin : limbs
    logic [{P - 1}:0] x, y, s;
    logic [{L}:0] t;
    logic c;
    x = {P}'(a); y = {P}'(b); s = '0; c = 1'b0;
    for (int i = 0; i < {N}; i++) begin
      t = {{1'b0, x[i*{L} +: {L}]}} + {{1'b0, y[i*{L} +: {L}]}} + {L + 1}'(c);
      s[i*{L} +: {L}] = t[{L - 1}:0];
      c = t[{L}];
    end
    r = s[{W - 1}:0];
  end
endmodule
"""
        sub = f"""module {n}_sub_limbs (input logic [{W - 1}:0] a, input logic [{W - 1}:0] b, output logic [{W - 1}:0] r);
  always_comb begin : limbs
    logic [{P - 1}:0] x, y, s;
    logic [{L}:0] t;
    logic c;
    x = {P}'(a); y = ~{P}'(b); s = '0; c = 1'b1;   // a + not b + 1
    for (int i = 0; i < {N}; i++) begin
      t = {{1'b0, x[i*{L} +: {L}]}} + {{1'b0, y[i*{L} +: {L}]}} + {L + 1}'(c);
      s[i*{L} +: {L}] = t[{L - 1}:0];
      c = t[{L}];
    end
    r = s[{W - 1}:0];
  end
endmodule
"""
        neg = f"""module {n}_neg_limbs (input logic [{W - 1}:0] a, output logic [{W - 1}:0] r);
  logic [{W - 1}:0] zero;
  assign zero = '0;
  {n}_sub_limbs u_sub (.a(zero), .b(a), .r(r));
endmodule
"""
        mul = f"""module {n}_mul_limbs (input logic [{W - 1}:0] a, input logic [{W - 1}:0] b, output logic [{W - 1}:0] r);
  always_comb begin : limbs   // the low W bits: the products of limbs i and j with i + j < N, added at their places
    logic [{P - 1}:0] x, y, acc;
    logic [{2 * L - 1}:0] pp;
    x = {P}'(a); y = {P}'(b); acc = '0;
    for (int i = 0; i < {N}; i++) begin
      for (int j = 0; j < {N}; j++) begin
        if (i + j < {N}) begin
          pp = {2 * L}'(x[i*{L} +: {L}]) * {2 * L}'(y[j*{L} +: {L}]);
          acc = acc + ({P}'(pp) << ((i + j) * {L}));
        end
      end
    end
    r = acc[{W - 1}:0];
  end
endmodule
"""
        shl = f"""module {n}_shl_limbs (input logic [{W - 1}:0] a, input logic [{W - 1}:0] b, output logic [{W - 1}:0] r);
  assign r = a << b[{cnt - 1}:0];   // b modulo w
endmodule
"""
        shr = f"""module {n}_shr_limbs (input logic [{W - 1}:0] a, input logic [{W - 1}:0] b, output logic [{W - 1}:0] r);
  assign r = $signed(a) >>> b[{cnt - 1}:0];   // arithmetic, b modulo w
endmodule
"""
        cmp = f"""module {n}_cmp_limbs (input logic [{W - 1}:0] a, input logic [{W - 1}:0] b, output logic [{W - 1}:0] r);
  assign r = ($signed(a) < $signed(b)) ? '1 : ((a == b) ? '0 : {W}'(1));   // -1, 0 or +1 as words
endmodule
"""
        mods = {"add": add, "sub": sub, "neg": neg, "mul": mul, "shl": shl, "shr": shr, "cmp": cmp}
        names = [r.name for r in self.decode_table() if r.kind == "alu"]
        missing = [x for x in names if x not in mods]
        if missing:
            raise ValueError(f"{self.n}: no limb module for {missing}")
        need = set(names) | ({"sub"} if "neg" in names else set())
        return head + "".join(mods[x] for x in ("add", "sub", "neg", "mul", "shl", "shr", "cmp") if x in need)

    def __init__(self, m: dict):
        """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-004
        Tested by: none yet (phase 5 names one)"""
        self.m = m
        self.n = m["name"]
        self.code = m.get("code", {}).get("decoded", m.get("code", {"insn_bits": 32, "pc_step": 4, "branch_scale": 4}))
        self.W = m["register_bits"]
        self.binary = m["params"]["numeric"] == "binary_integer"

    def decode_table(self) -> list[DecodeRow]:
        """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-005
        Tested by: tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
        rows = []
        for ins in self.m["instructions"]:
            fmt = self.m["formats"][ins["format"]]
            rows.append(DecodeRow(ins["name"], ins["opcode"], ins["format"], "rd" in fmt, "ra" in fmt, "rb" in fmt, "imm" in fmt,
                                  KINDS.get(ins["name"], "alu")))
        return rows

    def alu_ops(self) -> dict[str, AluBinding]:
        """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-006
        Tested by: none yet (phase 5 names one)"""
        ops = {}
        for r in self.decode_table():
            if r.kind != "alu":
                continue
            unary = not r.uses_rb
            if self.binary and not self.m.get("fast_path", True):   # phase 5, DES-WM-RTL-103: the limb datapath
                ops[r.name] = AluBinding(f"{self.n}_{r.name}_limbs", "", unary, {"a": "a", **({} if unary else {"b": "b"})})
                continue
            if self.binary:
                expr = {"add": "a + b", "sub": "a - b", "mul": "a * b", "neg": "-a", "shl": "a << b[5:0]", "shr": "$signed(a) >>> b[5:0]",
                        "cmp": "($signed(a) < $signed(b)) ? -64'sd1 : (a == b ? 64'd0 : 64'd1)"}.get(r.name)
                if expr is None:
                    raise ValueError(f"{self.n}: no binary binding for {r.name}")
                ops[r.name] = AluBinding(None, expr, unary)
            else:
                mod = f"{self.m['numeric_prefix']}_{r.name}{self.m['digits']}"
                ops[r.name] = AluBinding(mod, "", unary, {"a": "a", **({} if unary else {"b": "b"})})
        return ops

    def _field(self, fmt: str, f: str) -> str:
        """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-007
        Tested by: none yet (phase 5 names one)"""
        hi, lo, signed = isa.field_spec(self.m["formats"][fmt], f)
        s = f"ir[{hi}:{lo}]"
        if f == "imm" and signed:
            return f"{{{{{self.W - (hi - lo + 1)}{{ir[{hi}]}}}}, ir[{hi}:{lo}]}}"
        return s

    def emit_core(self) -> str:
        """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-008
        Tested by: tests/isb/test_priv_rtl.py::test_csr_unit_has_every_number, tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
        W, n = self.W, self.n
        rows, ops = self.decode_table(), self.alu_ops()
        inst = []
        for name, b in ops.items():
            if b.module:
                ports = ", ".join(f".{p}({v})" for p, v in b.ports.items())
                inst.append(f"  logic [{W - 1}:0] r_{name};\n  {b.module} u_{name} ({ports}, .r(r_{name}));")
            else:
                inst.append(f"  logic [{W - 1}:0] r_{name};\n  assign r_{name} = {b.expr};")
        dec = []
        for r in rows:
            fields = [f"rd = {self._field(r.fmt, 'rd')};" if r.uses_rd else "rd = 0;",
                      f"ra = {self._field(r.fmt, 'ra')};" if r.uses_ra else "ra = 0;",
                      f"rb = {self._field(r.fmt, 'rb')};" if r.uses_rb else "rb = 0;",
                      f"imm = {self._field(r.fmt, 'imm')};" if r.uses_imm else "imm = 0;"]
            zero = self.m["formats"][r.fmt].get("zero")
            zchk = f" if (ir[{zero[0]}:{zero[1]}] != 0) illegal = 1;" if zero else ""
            dec.append(f"      6'd{r.opcode}: begin kind = K_{r.kind.upper()}; op = OP_{r.name.upper()}; {' '.join(fields)}{zchk} end")
        names = [r.name for r in rows]
        kinds = sorted({r.kind for r in rows})
        alu_case = "\n".join(f"        OP_{k.upper()}: wb = r_{k};" for k in ops)
        branch = {"beq": "va == vb", "bne": "va != vb", "blt": "$signed(va) < $signed(vb)", "bge": "$signed(va) >= $signed(vb)"}
        if not self.binary:   # branches compare words through the instance's cmp unit (-1, 0, +1 as words)
            branch = {"beq": "va == vb", "bne": "va != vb", "blt": "r_cmp_br == CMP_LT", "bge": "r_cmp_br != CMP_LT"}
        br_case = "\n".join(f"          OP_{k.upper()}: take = {v};" for k, v in branch.items() if k in names)
        if self.binary or not self.m.get("fast_path", True):
            conv_units = (
                f"  logic [{W - 1}:0] va_int, rd_val_int, imm_word, link_word, byte_load_word;\n"
                f"  assign va_int = va;\n"
                f"  assign rd_val_int = rd == 0 ? '0 : regs[rd];\n"
                f"  assign imm_word = imm;\n"
                f"  assign link_word = {W}'(pc + 4);\n"
                f"  assign byte_load_word = {{{{{W - 8}{{1'b0}}}}, dmem_rdata[7:0]}};"
            )
            cmp_unit = conv_units if self.binary else (
                f"  logic [{W - 1}:0] r_cmp_br;\n  {self.m['numeric_prefix']}_cmp{self.m['digits']} u_cmp_br (.a(va), .b(vb), .r(r_cmp_br));\n"
                f"  localparam logic [{W - 1}:0] CMP_LT = {{{W}{{1'b1}}}};\n" + conv_units
            )
        else:
            px, dg = self.m['numeric_prefix'], self.m['digits']
            cmp_unit = (
                f"  logic [{W - 1}:0] r_cmp_br, va_int, rd_val_int, imm_word, link_word, byte_load_word;\n"
                f"  {px}_cmp{dg} u_cmp_br (.a(va), .b(vb), .r(r_cmp_br));\n"
                f"  localparam logic [{W - 1}:0] CMP_LT = {{{W}{{1'b1}}}};\n"
                f"  assign va_int = r_to_int;\n"
                f"  {px}_to_int{dg} u_rd_val (.a(rd == 0 ? '0 : regs[rd]), .r(rd_val_int));\n"
                f"  {px}_from_int{dg} u_imm_word (.a(imm), .r(imm_word));\n"
                f"  {px}_from_int{dg} u_link_word (.a({W}'(pc + 4)), .r(link_word));\n"
                f"  {px}_from_int{dg} u_byte_load_word (.a({{{{{W - 8}{{1'b0}}}}, dmem_rdata[7:0]}}), .r(byte_load_word));"
            )
        text = f"""// {N}
// SPDX-License-Identifier: GPL-3.0-only
// {n}_core: generated by gen/isb/core/gen_wmcore.py from the family specification (sha256 {self.m['family_sha256'][:16]}). Do not edit.
module {n}_core (
  input  logic clk, rstn,
  output logic [63:0] imem_addr, input logic [31:0] imem_data,
  output logic dmem_valid, output logic [63:0] dmem_addr, output logic [{W - 1}:0] dmem_wdata, output logic [7:0] dmem_wstrb,
  input  logic dmem_ready, input logic [{W - 1}:0] dmem_rdata,
  output logic trace_valid, output logic [63:0] trace_pc, output logic [31:0] trace_word, output logic [3:0] trace_rd,
  output logic [{W - 1}:0] trace_value, output logic fault
);
  typedef enum logic [3:0] {{ {", ".join(f"K_{k.upper()}" for k in kinds)}, K_NONE }} kind_t;
  typedef enum logic [5:0] {{ {", ".join(f"OP_{x.upper()}" for x in names)}, OP_NONE }} op_t;
  logic [{W - 1}:0] regs [0:15];
  logic [63:0] pc;
  logic [31:0] ir;
  kind_t kind; op_t op; logic illegal; logic [3:0] rd, ra, rb; logic [{W - 1}:0] imm;
  logic [{W - 1}:0] a, b, va, vb, wb;
  logic take, waiting;
  assign imem_addr = pc;
  assign ir = imem_data;
  assign va = ra == 0 ? '0 : regs[ra];
  assign vb = rb == 0 ? '0 : regs[rb];
  assign a = va;
  assign b = vb;
{chr(10).join(inst)}
{cmp_unit}
  always_comb begin
    kind = K_NONE; op = OP_NONE; illegal = 0; rd = 0; ra = 0; rb = 0; imm = 0;
    case (ir[31:26])
{chr(10).join(dec)}
      default: illegal = 1;
    endcase
    wb = '0;
    case (op)
{alu_case}
      default: wb = '0;
    endcase
    take = 0;
    if (kind == K_BRANCH)
      case (op)
{br_case}
        default: take = 0;
      endcase
  end
  logic [63:0] ea;
  assign ea = 64'(va_int) + 64'($signed(imm));
  always_ff @(posedge clk) begin
    trace_valid <= 0; fault <= 0; dmem_valid <= 0;
    if (!rstn) begin pc <= 0; waiting <= 0; for (int i = 0; i < 16; i++) regs[i] <= '0; end
    else if (illegal) begin fault <= 1; end
    else if (waiting) begin
      if (dmem_ready) begin
        waiting <= 0; dmem_valid <= 0;
        if ((kind == K_LOAD || kind == K_BYTE_LOAD) && rd != 0) regs[rd] <= kind == K_BYTE_LOAD ? byte_load_word : dmem_rdata;
        trace_valid <= 1; trace_pc <= pc; trace_word <= ir; trace_rd <= rd; trace_value <= ((kind == K_LOAD || kind == K_BYTE_LOAD) && rd != 0) ? (kind == K_BYTE_LOAD ? byte_load_word : dmem_rdata) : '0;
        pc <= pc + 4;
      end else dmem_valid <= 1;
    end else begin
      trace_valid <= 1; trace_pc <= pc; trace_word <= ir; trace_rd <= rd;
      case (kind)
        K_ALU: begin if (rd != 0) regs[rd] <= wb; trace_value <= rd != 0 ? wb : '0; pc <= pc + 4; end
        K_LI: begin if (rd != 0) regs[rd] <= imm_word; trace_value <= rd != 0 ? imm_word : '0; pc <= pc + 4; end
        K_JAL: begin if (rd != 0) regs[rd] <= link_word; trace_value <= rd != 0 ? link_word : '0; pc <= pc + 64'($signed(imm) * 4); end
        K_JALR: begin if (rd != 0) regs[rd] <= link_word; trace_value <= rd != 0 ? link_word : '0; pc <= ea; end
        K_BRANCH: begin pc <= take ? pc + 64'($signed(imm) * 4) : pc + 4; trace_value <= '0; end
        K_LOAD, K_BYTE_LOAD, K_STORE, K_BYTE_STORE, K_WORD_STORE: begin
          trace_valid <= 0; waiting <= 1; dmem_valid <= 1; dmem_addr <= ea;
          dmem_wdata <= (kind == K_STORE ? regs[rd] : rd_val_int) << (8 * ea[2:0]);    // byte lanes: a sub-word store lands at its address
          dmem_wstrb <= kind == K_STORE ? 8'hff : kind == K_BYTE_STORE ? 8'h01 << ea[2:0] : kind == K_WORD_STORE ? 8'h0f << ea[2:0] : 8'h00;
        end
        default: fault <= 1;
      endcase
    end
  end
endmodule
"""
        if not self.m.get("fast_path", True):   # phase 5: the limb modules the ALU bindings name (DES-WM-RTL-103)
            import hostlayout
            text += self.datapath_limbs(hostlayout.HostLayout(**self.m["host"]))
        return text

    def _minus_one_word(self) -> str:
        """The instance's word for -1 (what cmp returns for less-than): trit 0 holds the active encoding's code for -1,
        every other trit the code for 0 (read from the numeric specification, never assumed).

        Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-009
        Tested by: none yet (phase 5 names one)
        """
        if self.m["params"]["numeric"] != "balanced_ternary":
            raise ValueError("no -1 word rule for this numeric instance")
        enc = isa.numeric(self.m["params"]["numeric"])["encoding"]
        codes = enc["encodings"][enc["active"]]["codes"]
        minus, zero = int(codes["-1"], 2), int(codes["0"], 2)
        w = minus
        for t in range(1, self.m["digits"]):
            w |= zero << (2 * t)
        return f"{w:0{self.W // 4}x}"

    def emit_core_priv(self) -> str:
        """G2: the base core with the RC2 CSR unit and MMU integrated (gen/isb/priv_rtl.py), followed by the two modules,
        as one SystemVerilog text. The SoC must drive the added irq_timer input (CLINT mtime >= mtimecmp) and irq_ext (DES-WM-RTL-101).

        Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-010
        Tested by: tests/isb/test_atomics_and_priv_tools.py::test_cas_in_spec_and_allocated, tests/isb/test_priv_rtl.py::test_csr_unit_has_every_number
        """
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import priv as _priv
        import priv_rtl
        p = _priv.derive_priv(self.n)
        return "\n".join([priv_rtl.integrate_core(self.emit_core(), p), priv_rtl.emit_csr_unit(p, self.m), priv_rtl.emit_mmu(p, self.m)])

    def emit_soc(self) -> str:
        """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-011
        Tested by: tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
        n, W, mm = self.n, self.W, self.m["memory_map"]
        words = mm["ram"]["size"] // (W // 8)
        return f"""// {N}
// SPDX-License-Identifier: GPL-3.0-only
// {n}_soc: core, RAM, UART transmit and finisher at the family memory map. Generated; do not edit.
module {n}_soc #(parameter int RAM_WORDS = {min(words, 1 << 20)}) (input logic clk, rstn, output logic uart_valid,
  output logic [7:0] uart_byte, output logic done, output logic [15:0] exit_code);
  logic [63:0] imem_addr; logic [31:0] imem_data;
  logic dmem_valid, dmem_ready; logic [63:0] dmem_addr; logic [{W - 1}:0] dmem_wdata, dmem_rdata; logic [7:0] dmem_wstrb;
  logic trace_valid; logic [63:0] trace_pc; logic [31:0] trace_word; logic [3:0] trace_rd; logic [{W - 1}:0] trace_value; logic fault;
  logic [{W - 1}:0] ram [0:RAM_WORDS-1];
  {n}_core core (.*);
  assign imem_data = imem_addr[2] ? ram[imem_addr >> 3][63:32] : ram[imem_addr >> 3][31:0];
  always_ff @(posedge clk) begin
    dmem_ready <= 0; uart_valid <= 0;
    if (fault) begin done <= 1; exit_code <= 16'd{self.m['fault_exit_code']}; end
    if (dmem_valid && !dmem_ready) begin
      dmem_ready <= 1;
      if (dmem_addr == 64'h{mm['uart']['base']:x} && dmem_wstrb != 0) begin uart_valid <= 1; uart_byte <= dmem_wdata[7:0]; end
      else if (dmem_addr == 64'h{mm['exit']['base']:x} && dmem_wstrb != 0) begin
        done <= 1; exit_code <= dmem_wdata[15:0] == 16'h5555 ? 16'd0 : dmem_wdata[31:16];
      end else begin
        for (int i = 0; i < 8; i++) if (dmem_wstrb[i]) ram[dmem_addr >> 3][8*i +: 8] <= dmem_wdata[8*i +: 8];
        dmem_rdata <= {W}'(ram[dmem_addr >> 3] >> (8 * dmem_addr[2:0]));   // a load reads from its address's lane
      end
    end
  end
endmodule
"""

    def emit_soc_priv(self) -> str:
        """Gap 2: the SoC of emit_soc for the privileged core (emit_core_priv), as module <m>_soc_priv, with a CLINT
        at the RC2 address: mtime counts clock cycles, mtimecmp is written by the core, irq_timer = mtime >= mtimecmp.
        Both registers are 64-bit, read and written as whole words. Raises ValueError if an anchor of emit_soc moved.
        Changed in phase 5 (DES-WM-RTL-101): the core has two interrupt inputs; this SoC has no interrupt controller,
        so irq_ext is held low (the emulator's board has one, DES-WM-QEMU-107).

        Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-012
        Tested by: tests/isb/test_priv_rtl.py::test_csr_unit_has_every_number
        """
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import priv as _priv
        cl = _priv.derive_priv(self.n)["priv"]["devices"]["clint"]
        cmp_a, time_a = cl["base"] + cl["mtimecmp"], cl["base"] + cl["mtime"]
        W = self.W
        s = self.emit_soc()

        def sub(old, new):
            """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-013
            Tested by: tests/test_site.py::test_site_works_from_disk"""
            nonlocal s
            if old not in s:
                raise ValueError(f"emit_soc_priv: anchor not found: {old!r}")
            s = s.replace(old, new, 1)
        sub(f"module {self.n}_soc ", f"module {self.n}_soc_priv ")
        sub(f"  {self.n}_core core (.*);", f"""  logic irq_timer, irq_ext; logic [63:0] mtime, mtimecmp;
  assign irq_timer = mtime >= mtimecmp;
  assign irq_ext = 1'b0;   // no interrupt controller in the RTL SoC
  {self.n}_core core (.*);""")
        sub("    dmem_ready <= 0; uart_valid <= 0;",
            "    dmem_ready <= 0; uart_valid <= 0;\n    if (!rstn) begin mtime <= 0; mtimecmp <= '1; end else mtime <= mtime + 1;")
        sub("      if (dmem_addr == 64'h", f"""      if (dmem_addr == 64'h{cmp_a:x}) begin
        if (dmem_wstrb != 0) mtimecmp <= 64'(dmem_wdata); dmem_rdata <= {W}'(mtimecmp);
      end else if (dmem_addr == 64'h{time_a:x}) begin
        dmem_rdata <= {W}'(mtime);
      end else if (dmem_addr == 64'h""")
        return s.replace("// SPDX-License-Identifier: GPL-3.0-only\n", "// SPDX-License-Identifier: GPL-3.0-only\n// RC2 privileged SoC with CLINT (gen_wmcore.emit_soc_priv).\n", 1)

    def emit_tb(self) -> str:
        """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-014
        Tested by: tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
        n = self.n
        return f"""// {N}
// SPDX-License-Identifier: GPL-3.0-only
// Verilator testbench for {n}_soc: loads a flat binary at 0, runs to the finisher, prints UART bytes to stdout and
// the trace to stderr (pc word rd value per retired instruction). Exit status: the finisher's code.
#include "V{n}_soc.h"
#include "V{n}_soc___024root.h"
#include "verilated.h"
#include <cstdio>
#include <cstdint>
int main(int argc, char **argv) {{
  Verilated::commandArgs(argc, argv);
  V{n}_soc t;
  FILE *f = fopen(argv[1], "rb");
  if (!f) {{ perror(argv[1]); return 2; }}
  uint64_t w; size_t i = 0;
  while (fread(&w, 8, 1, f) == 1) t.rootp->{n}_soc__DOT__ram[i++] = w;
  fclose(f);
  t.rstn = 0;
  for (uint64_t cyc = 0; cyc < 200000000ULL && !t.done; cyc++) {{
    if (cyc > 4) t.rstn = 1;
    t.clk = 0; t.eval(); t.clk = 1; t.eval();
    if (t.uart_valid) putchar(t.uart_byte);
    if (t.rootp->{n}_soc__DOT__trace_valid)
      fprintf(stderr, "%016llx %08x %u %016llx\\n", (unsigned long long) t.rootp->{n}_soc__DOT__trace_pc,
              (unsigned) t.rootp->{n}_soc__DOT__trace_word, (unsigned) t.rootp->{n}_soc__DOT__trace_rd,
              (unsigned long long) t.rootp->{n}_soc__DOT__trace_value);
  }}
  return t.done ? t.exit_code : 124;
}}
"""


def main(argv=None):
    """Traces: MRD HDL-09, WMS-01 | Design: DES-WM-RTL-015
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms"""
    import argparse, codec
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("names", nargs="*")
    a = ap.parse_args(argv)
    all_names = sorted(isa.instances()) + [x for x in sorted(isa.param_instances()) if x not in isa.instances()]
    default_names = sorted(isa.instances()) + (["wm64e40"] if "wm64e40" in all_names else [])
    names = a.names or default_names
    if a.check:
        for n in names:
            m = isa.derive(n)
            codec.require(m, "gen/isb/core/gen_wmcore.py", "WI-RTL-01", insn_bits=(32, 40))
            g = CoreGen(m)
            assert g.emit_core() and g.emit_core_priv() and g.emit_soc_priv()
            print(f"equal gen_wmcore:{n}")
        return 0
    for n in names:
        g = CoreGen(isa.derive(n))
        out = ROOT / "gen/isb/core/out" / n
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{n}_core.sv").write_text(g.emit_core())
        (out / f"{n}_soc.sv").write_text(g.emit_soc())
        (out / "tb.cpp").write_text(g.emit_tb())
        print(f"{n}: core, soc and testbench in {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
