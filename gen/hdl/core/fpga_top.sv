// © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
// SPDX-License-Identifier: GPL-3.0-or-later
// FPGA top for the bring-up rig (WP-D2): PicoRV32 with the xayebt PCPI unit, 16 KiB of block RAM loaded with the
// vector test firmware (fw.hex), the output port at 0x10000000 driving 8 LEDs (low byte) and a 115200-baud UART
// transmitter (each 32-bit result sent as 8 hexadecimal digits and a newline). Clock and pins come from the UCF.
module fpga_top #(parameter int CLK_HZ = 50_000_000, parameter int BAUD = 115_200) (
  input  logic clk, input logic btn_reset,
  output logic [7:0] led, output logic uart_tx
);
  logic resetn = 0;
  logic [7:0] rst_cnt = 0;
  always_ff @(posedge clk) begin
    if (btn_reset) begin rst_cnt <= 0; resetn <= 0; end
    else if (!(&rst_cnt)) rst_cnt <= rst_cnt + 1;
    else resetn <= 1;
  end
  logic mem_valid, mem_instr, mem_ready, trap;
  logic [31:0] mem_addr, mem_wdata, mem_rdata;
  logic [3:0] mem_wstrb;
  top core (.clk, .resetn, .trap, .mem_valid, .mem_instr, .mem_ready, .mem_addr, .mem_wdata, .mem_wstrb, .mem_rdata);
  logic [31:0] ram [0:4095];
  initial $readmemh("fw.hex", ram);
  // UART: a word FIFO of depth 1 is enough because the firmware waits on the busy flag through the ready signal
  logic [31:0] tx_word; logic [3:0] tx_nib; logic tx_busy = 0; logic [9:0] tx_shift; logic [3:0] tx_bits;
  logic [$clog2(CLK_HZ/BAUD)-1:0] tx_div;
  wire io = mem_addr == 32'h1000_0000;
  always_ff @(posedge clk) begin
    mem_ready <= 0;
    if (mem_valid && !mem_ready) begin
      if (io) begin
        if (!tx_busy) begin led <= mem_wdata[7:0]; tx_word <= mem_wdata; tx_nib <= 0; tx_busy <= 1; tx_bits <= 0; mem_ready <= 1; end
      end else begin
        for (int i = 0; i < 4; i++) if (mem_wstrb[i]) ram[mem_addr[13:2]][8*i +: 8] <= mem_wdata[8*i +: 8];
        mem_rdata <= ram[mem_addr[13:2]];
        mem_ready <= 1;
      end
    end
    if (tx_busy) begin
      if (tx_bits == 0) begin
        logic [3:0] n; n = tx_word[31 - 4*tx_nib -: 4];
        tx_shift <= {1'b1, (tx_nib == 8) ? 8'h0a : (n < 10 ? 8'h30 + n : 8'h57 + n), 1'b0};
        tx_bits <= 10; tx_div <= 0;
      end else if (tx_div == CLK_HZ/BAUD - 1) begin
        tx_div <= 0; tx_shift <= {1'b1, tx_shift[9:1]}; tx_bits <= tx_bits - 1;
        if (tx_bits == 1) begin if (tx_nib == 8) tx_busy <= 0; else tx_nib <= tx_nib + 1; end
      end else tx_div <= tx_div + 1;
    end
  end
  assign uart_tx = tx_busy && tx_bits != 0 ? tx_shift[0] : 1'b1;
endmodule
