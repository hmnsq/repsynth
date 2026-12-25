<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# SHAKTI study: how a SHAKTI core can take an instruction extension (P5.6, HDL-06)

Source read: the C-class core, https://gitlab.com/shaktiproject/cores/c-class at commit `f52775317b0e6c16272f5c42d3dd7d52282f0e65` (shallow clone in
`.cache/shakti/c-class`, read only). The SHAKTI SDK is ingested by paras as hmnsq/shakti-sdk (upstream
https://gitlab.com/shaktiproject/software/shakti-sdk at `578a286aaf3f0e62b78da6835cdc08e442b6321f`, per its README line 3);
it carries software only. Nothing below is assumed: every statement cites the lines it rests on, and what the lines do
not settle is written as not established.

| Finding | Evidence |
|---|---|
| The decoder selects the major opcode class on `inst[6:2]` with `case ... matches` | src/decoder.bsv lines 220, 235, 255, 279 |
| The opcode classes are macros; none names the custom opcode spaces (custom-0 `00010`, custom-1 `01010`, custom-2 `10110`, custom-3 `11110` in bits 6:2) | src/decoder.defines lines 299 to 317 |
| `LOAD_op` is the wildcard `'b000??`, which also matches `00010`: a custom-0 instruction falls into the load class's patterns unless a later check rejects it; how it is rejected is not established from these lines | src/decoder.defines line 314; src/decoder.bsv line 260 |
| No coprocessor interface: no RoCC, CV-X-IF or other coprocessor port outside `src/obsolete` | `grep -rliE 'rocc|coprocessor|cv_x_if|cvxif' src --include=*.bsv` with obsolete excluded: 0 files |

## What this means for the build

- There is no extension mechanism to plug the generated units into at this commit. Taking a Tier A extension into the
  C-class core means changing its BSV sources: an opcode class macro for the chosen custom space in
  src/decoder.defines, its decode cases in src/decoder.bsv, and an execution unit beside `base_alu.bsv` in stage 3.
  Those are changes to a derived build of the core, never to the core's own tree (GOV-04).
- The open-core route of P5.5 (a CV-X-IF wrapper on a core that has the interface) stays the way to co-simulate the
  generated units now; SHAKTI is targeted once a derived build with the decoder change exists (HDL-06).
- Not established: the E-class core (https://gitlab.com/shaktiproject/cores/e-class, HEAD `56d8980d`) was not read; whether
  later C-class releases add an interface; how the load path rejects `00010`.
