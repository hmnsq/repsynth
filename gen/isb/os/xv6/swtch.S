# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: MIT
# Traces: MRD WMS-04 | Design: DES-OS-XV6-009
# Tested by: tests/isb/test_wmos.py (boot, by the testers)
# RC4: void swtch(struct context *old, struct context *new) for the word machines.
# struct context (kernel/proc.h, port version): ra (r15), sp (r14), r12, r13 at offsets 0, 8, 16, 24.
# Arguments in r1 (old) and r2 (new), per the ABI of gen/isb/gcc/gen_gcc_port.py.
        .text
        .global swtch
swtch:
        st r15, 0(r1)
        st r14, 8(r1)
        st r12, 16(r1)
        st r13, 24(r1)
        ld r15, 0(r2)
        ld r14, 8(r2)
        ld r12, 16(r2)
        ld r13, 24(r2)
        jalr r0, 0(r15)
