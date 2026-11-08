# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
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

N = "© 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI."
KINDS = {"li": "li", "ld": "load", "st": "store", "lb": "byte_load", "sb": "byte_store", "sw": "word_store",
         "beq": "branch", "bne": "branch", "blt": "branch", "bge": "branch", "jal": "jal", "jalr": "jalr"}


@dataclass
class DecodeRow:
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
    module: str | None          # None: a SystemVerilog operator
    expr: str                   # operator expression for binary instances
    unary: bool = False
    ports: dict = field(default_factory=dict)


class CoreGen:
    def __init__(self, m: dict):
        self.m = m
        self.n = m["name"]
        self.W = m["register_bits"]
        self.binary = m["params"]["numeric"] == "binary_integer"

    def decode_table(self) -> list[DecodeRow]:
        rows = []
        for ins in self.m["instructions"]:
            fmt = self.m["formats"][ins["format"]]
            rows.append(DecodeRow(ins["name"], ins["opcode"], ins["format"], "rd" in fmt, "ra" in fmt, "rb" in fmt, "imm" in fmt,
                                  KINDS.get(ins["name"], "alu")))
        return rows

    def alu_ops(self) -> dict[str, AluBinding]:
        ops = {}
        for r in self.decode_table():
            if r.kind != "alu":
                continue
            unary = not r.uses_rb
            if self.binary:
                expr = {"add": "a + b", "sub": "a - b", "mul": "a * b", "neg": "-a", "shl": "a << b[5:0]", "shr": "a >> b[5:0]",
                        "cmp": "($signed(a) < $signed(b)) ? -64'sd1 : (a == b ? 64'd0 : 64'd1)"}.get(r.name)
                if expr is None:
                    raise ValueError(f"{self.n}: no binary binding for {r.name}")
                ops[r.name] = AluBinding(None, expr, unary)
            else:
                mod = f"{self.m['numeric_prefix']}_{r.name}{self.m['digits']}"
                ops[r.name] = AluBinding(mod, "", unary, {"a": "a", **({} if unary else {"b": "b"})})
        return ops

    def _field(self, fmt: str, f: str) -> str:
        hi, lo, signed = isa.field_spec(self.m["formats"][fmt], f)
        s = f"ir[{hi}:{lo}]"
        if f == "imm" and signed:
            return f"{{{{{self.W - (hi - lo + 1)}{{ir[{hi}]}}}}, ir[{hi}:{lo}]}}"
        return s

    def emit_core(self) -> str:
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
        cmp_unit = "" if self.binary else (f"  logic [{W - 1}:0] r_cmp_br;\n  {self.m['numeric_prefix']}_cmp{self.m['digits']} u_cmp_br (.a(va), .b(vb), .r(r_cmp_br));\n"
                                          f"  localparam logic [{W - 1}:0] CMP_LT = {W}'h{self._minus_one_word()};")
        return f"""// {N}
// SPDX-License-Identifier: GPL-3.0-or-later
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
  assign ea = 64'(va) + 64'($signed(imm));
  always_ff @(posedge clk) begin
    trace_valid <= 0; fault <= 0; dmem_valid <= 0;
    if (!rstn) begin pc <= 0; waiting <= 0; for (int i = 0; i < 16; i++) regs[i] <= '0; end
    else if (illegal) begin fault <= 1; end
    else if (waiting) begin
      if (dmem_ready) begin
        waiting <= 0; dmem_valid <= 0;
        if ((kind == K_LOAD || kind == K_BYTE_LOAD) && rd != 0) regs[rd] <= kind == K_BYTE_LOAD ? {{{{{W - 8}{{1'b0}}}}, dmem_rdata[7:0]}} : dmem_rdata;
        trace_valid <= 1; trace_pc <= pc; trace_word <= ir; trace_rd <= rd; trace_value <= dmem_rdata;
        pc <= pc + 4;
      end else dmem_valid <= 1;
    end else begin
      trace_valid <= 1; trace_pc <= pc; trace_word <= ir; trace_rd <= rd;
      case (kind)
        K_ALU: begin if (rd != 0) regs[rd] <= wb; trace_value <= wb; pc <= pc + 4; end
        K_LI: begin if (rd != 0) regs[rd] <= imm; trace_value <= imm; pc <= pc + 4; end
        K_JAL: begin if (rd != 0) regs[rd] <= {W}'(pc + 4); trace_value <= {W}'(pc + 4); pc <= pc + 64'($signed(imm) * 4); end
        K_JALR: begin if (rd != 0) regs[rd] <= {W}'(pc + 4); trace_value <= {W}'(pc + 4); pc <= ea; end
        K_BRANCH: begin pc <= take ? pc + 64'($signed(imm) * 4) : pc + 4; trace_value <= '0; end
        K_LOAD, K_BYTE_LOAD, K_STORE, K_BYTE_STORE: begin
          trace_valid <= 0; waiting <= 1; dmem_valid <= 1; dmem_addr <= ea;
          dmem_wdata <= regs[rd];
          dmem_wstrb <= kind == K_STORE ? 8'hff : kind == K_BYTE_STORE ? 8'h01 : 8'h00;
        end
        default: fault <= 1;
      endcase
    end
  end
endmodule
"""

    def _minus_one_word(self) -> str:
        """The instance's word for -1 (what cmp returns for less-than): trit 0 holds the active encoding's code for -1,
        every other trit the code for 0 (read from the numeric specification, never assumed)."""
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
        as one SystemVerilog text. The SoC must drive the added timer_irq input (CLINT mtime >= mtimecmp)."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import priv as _priv
        import priv_rtl
        p = _priv.derive_priv(self.n)
        return "\n".join([priv_rtl.integrate_core(self.emit_core(), p), priv_rtl.emit_csr_unit(p, self.m), priv_rtl.emit_mmu(p, self.m)])

    def emit_soc(self) -> str:
        n, W, mm = self.n, self.W, self.m["memory_map"]
        words = mm["ram"]["size"] // (W // 8)
        return f"""// {N}
// SPDX-License-Identifier: GPL-3.0-or-later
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
        dmem_rdata <= dmem_wstrb == 8'h01 ? {W}'(ram[dmem_addr >> 3] >> (8 * dmem_addr[2:0])) : ram[dmem_addr >> 3];
      end
    end
  end
endmodule
"""

    def emit_soc_priv(self) -> str:
        """Gap 2: the SoC of emit_soc for the privileged core (emit_core_priv), as module <m>_soc_priv, with a CLINT
        at the RC2 address: mtime counts clock cycles, mtimecmp is written by the core, timer_irq = mtime >= mtimecmp.
        Both registers are 64-bit, read and written as whole words. Raises ValueError if an anchor of emit_soc moved."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import priv as _priv
        cl = _priv.derive_priv(self.n)["priv"]["devices"]["clint"]
        cmp_a, time_a = cl["base"] + cl["mtimecmp"], cl["base"] + cl["mtime"]
        W = self.W
        s = self.emit_soc()

        def sub(old, new):
            nonlocal s
            if old not in s:
                raise ValueError(f"emit_soc_priv: anchor not found: {old!r}")
            s = s.replace(old, new, 1)
        sub(f"module {self.n}_soc ", f"module {self.n}_soc_priv ")
        sub(f"  {self.n}_core core (.*);", f"""  logic timer_irq; logic [63:0] mtime, mtimecmp;
  assign timer_irq = mtime >= mtimecmp;
  {self.n}_core core (.*);""")
        sub("    dmem_ready <= 0; uart_valid <= 0;",
            "    dmem_ready <= 0; uart_valid <= 0;\n    if (!rstn) begin mtime <= 0; mtimecmp <= '1; end else mtime <= mtime + 1;")
        sub("      if (dmem_addr == 64'h", f"""      if (dmem_addr == 64'h{cmp_a:x}) begin
        if (dmem_wstrb != 0) mtimecmp <= 64'(dmem_wdata); dmem_rdata <= {W}'(mtimecmp);
      end else if (dmem_addr == 64'h{time_a:x}) begin
        dmem_rdata <= {W}'(mtime);
      end else if (dmem_addr == 64'h""")
        return s.replace("// SPDX-License-Identifier: GPL-3.0-or-later\n", "// SPDX-License-Identifier: GPL-3.0-or-later\n// RC2 privileged SoC with CLINT (gen_wmcore.emit_soc_priv).\n", 1)

    def emit_tb(self) -> str:
        n = self.n
        return f"""// {N}
// SPDX-License-Identifier: GPL-3.0-or-later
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


def main(argv):
    for n in argv or sorted(isa.instances()):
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
