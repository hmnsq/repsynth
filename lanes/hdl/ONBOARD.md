<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# On-board run (P5.10, MAY): procedure

A human packet: it records a run on a board at hand. Nothing here is claimed until the run is recorded.

1. Choose a board with an open flow: an iCE40 UP5K or HX8K board (the family of P5.4's reports).
2. `python3 -m repsynth hdl synth` writes the bitstream of the chosen unit with its test harness (the UART vector
   reader of the cocotb tests, synthesised); note the Yosys, nextpnr and icepack versions it records.
3. Program the board with `iceprog` from fpga-icestorm, the version recorded in the same run.
4. Stream the unit's vector file (conformance/vectors/<spec>/<op>.<digits>.vec) over the UART and compare every
   answer; the board-side reader and its host script are part of this packet and are not written yet.
5. Record the board's name and revision, the toolchain versions and the result together in a run record
   (`python3 -m repsynth.records`): state done only when every vector passes on the board.
