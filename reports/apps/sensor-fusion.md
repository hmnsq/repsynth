<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Application sensor-fusion: Low-latency sensor fusion (P8.1)

Specification `apps/sensor-fusion.yaml` (sha256 78b49cbbeb6f5c01). 256 units of work, seeded; every program reproduced the outputs computed with Python integers before its count was kept. dynamic instructions per unit of work in QEMU user mode (instruction-count plugin); emulator counts, not hardware speed.

Latency budget: 200 dynamic instructions per unit on RV32IMAC. Operations used: add, cmp, mul.

| Profile | Representation | Mode | Covers values | Verified | Instructions per unit | Beside binary | Within budget | Instructions |
|---|---|---|---|---|---:|---:|---|---|
| RV32IMAC | binary_integer | binary | yes | yes | 9.77 | 1.0 | yes | base ISA |
| RV32IMAC | balanced_ternary | base | yes | yes | 28649.45 | 2932.39 | no | base ISA |
| RV32IMAC | balanced_ternary | ext | yes | yes | 22.03 | 2.25 | yes | xayebt_add, xayebt_cmp, xayebt_from_int, xayebt_mul, xayebt_to_int |
| RV64GC | binary_integer | binary | yes | yes | 8.77 | 1.0 | n/a | base ISA |
| RV64GC | balanced_ternary | base | yes | yes | 16470.23 | 1878.02 | n/a | base ISA |
| RV64GC | balanced_ternary | ext | yes | yes | 21.03 | 2.4 | n/a | xayebt_add, xayebt_cmp, xayebt_from_int, xayebt_mul, xayebt_to_int |

Proposals follow the rule of NUM-06: every figure is shown beside the binary baseline of the same kernel on the same profile. A representation is proposed when it covers the values and meets the budget; the custom instructions it uses are the Tier A candidates, promoted only by the measured benefit of P4.4.
