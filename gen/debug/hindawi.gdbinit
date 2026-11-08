# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
# GDB session for a JTAG target through OpenOCD (WP-B2): load the Hindawi name layer, then attach to OpenOCD.
# Run: ROMENAGRI=<romenagri build> gdb-multiarch -x gen/debug/hindawi.gdbinit <program.elf>
source gen/debug/gdb_hindawi.py
set architecture riscv:rv32
target extended-remote localhost:3333
