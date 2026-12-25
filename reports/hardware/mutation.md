<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->

# Hardware mutation self-test (P5.8, T-24)

Planted 14, caught 14. Each mutant is a copy of a generated unit with one defect, run through the same cocotb test and vector file as the clean unit.

| Mutant | Caught | Evidence |
|---|---|---|
| flip-add-cell [flipped bit] bt_add16 sv on verilator | yes | results.xml records a failure; 3219 of 4321 vectors disagree; first: inputs ['1', '1'] expected 6 got 2 |
| flip-add-cell [flipped bit] bt_add16 vhdl on ghdl | yes | results.xml records a failure; 3219 of 4321 vectors disagree; first: inputs ['1', '1'] expected 6 got 2 |
| flip-cmp-cell [flipped bit] bt_cmp16 sv on verilator | yes | results.xml records a failure; 403 of 4321 vectors disagree; first: inputs ['1', '2'] expected 1 got 0 |
| flip-cmp-cell [flipped bit] bt_cmp16 vhdl on ghdl | yes | results.xml records a failure; 403 of 4321 vectors disagree; first: inputs ['1', '2'] expected 1 got 0 |
| flip-mul-result [flipped bit] bt_mul32 sv on verilator | yes | results.xml records a failure; 4240 of 4321 vectors disagree; first: inputs ['0', '0'] expected 0 got 20000 |
| flip-mul-result [flipped bit] bt_mul32 vhdl on ghdl | yes | results.xml records a failure; 4240 of 4321 vectors disagree; first: inputs ['0', '0'] expected 0 got 20000 |
| flip-bin-add-result [flipped bit] bin_add32 sv on verilator | yes | results.xml records a failure; 4196 of 4196 vectors disagree; first: inputs ['0', '0'] expected 0 got 10000 |
| flip-bin-add-result [flipped bit] bin_add32 vhdl on ghdl | yes | results.xml records a failure; 4196 of 4196 vectors disagree; first: inputs ['0', '0'] expected 0 got 10000 |
| swap-sub-operands [swapped ports] bt_sub16 sv on verilator | yes | results.xml records a failure; 4264 of 4321 vectors disagree; first: inputs ['0', '1'] expected 2 got 0 |
| swap-sub-operands [swapped ports] bt_sub16 vhdl on ghdl | yes | results.xml records a failure; 4264 of 4321 vectors disagree; first: inputs ['0', '1'] expected 2 got 0 |
| swap-cmp-operands [swapped ports] bt_cmp32 sv on verilator | yes | results.xml records a failure; 4264 of 4321 vectors disagree; first: inputs ['0', '1'] expected ffffffffffffffff got 0 |
| swap-cmp-operands [swapped ports] bt_cmp32 vhdl on ghdl | yes | results.xml records a failure; 4264 of 4321 vectors disagree; first: inputs ['0', '1'] expected ffffffffffffffff got 0 |
| swap-neg-code-bits [swapped ports] bt_neg16 sv on verilator | yes | results.xml records a failure; 4107 of 4111 vectors disagree; first: inputs ['1'] expected 2 got 1 |
| swap-neg-code-bits [swapped ports] bt_neg16 vhdl on ghdl | yes | results.xml records a failure; 4107 of 4111 vectors disagree; first: inputs ['1'] expected 2 got 1 |

Equivalent mutants, not planted because no test can tell them apart from the clean unit:

- swap-add-operands: bt_add16, bt_add32, bin_add32, bin_add64: a + b = b + a
- swap-mul-operands: bt_mul16, bt_mul32, bin_mul32, bin_mul64: a * b = b * a
