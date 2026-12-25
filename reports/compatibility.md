<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Compatibility matrix (P4.8)

Generated from run records by `repsynth compat`; every cell names its record or reads not established.

| Extension | qemu-user | illegal | binutils | xv6 | linux | hindawi | hardware |
|---|---|---|---|---|---|---|---|
| xayebt | executed ([record](records/20261106T032843Z_P4.3_user.json)) | executed ([record](records/20261106T032843Z_P4.3_user.json)) | executed ([record](records/20261106T032949Z_P4.5_binutils.json)) | not established | executed ([record](records/20261106T035355Z_P4.7_linux.json)) | not established | executed ([record](records/20261104T233642Z_P5.3_sim.json)) |
| xayepd | executed ([record](records/20261106T032843Z_P4.3_user.json)) | executed ([record](records/20261106T032843Z_P4.3_user.json)) | executed ([record](records/20261106T032949Z_P4.5_binutils.json)) | not established | executed ([record](records/20261106T035355Z_P4.7_linux.json)) | not established | executed ([record](records/20261104T233642Z_P5.3_sim.json)) |

- **qemu-user** (P4.3): QEMU user mode, RV64 and RV32, property on
- **illegal** (P4.3): property off raises SIGILL
- **binutils** (P4.5): gas and objdump of the pinned binutils
- **xv6** (P4.6): xv6-riscv under the patched qemu-system-riscv64
- **linux** (P4.7): Linux 6.12 with a static initramfs
- **hindawi** (P4.9): a Hindawi-language program through Hindawi's front end
- **hardware** (P5.3): generated units on Verilator and GHDL
