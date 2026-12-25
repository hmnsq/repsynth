# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: MIT
# Traces: MRD WMS-04 | Design: DES-OS-XV6-008
# Tested by: tests/isb/test_wmos.py (boot, by the testers)
# RC4: trap entry while in the kernel: save r1..r15 on the kernel stack, call kerneltrap(), restore, mret.
        .text
        .global kernelvec
        .p2align 2
kernelvec:
        li r0, 0
        st r1, -8(r14)
        st r2, -16(r14)
        st r3, -24(r14)
        st r4, -32(r14)
        st r5, -40(r14)
        st r6, -48(r14)
        st r7, -56(r14)
        st r8, -64(r14)
        st r9, -72(r14)
        st r10, -80(r14)
        st r11, -88(r14)
        st r12, -96(r14)
        st r13, -104(r14)
        st r15, -112(r14)
        li r11, -128
        add r14, r14, r11
        jal r15, kerneltrap
        li r11, 128
        add r14, r14, r11
        ld r1, -8(r14)
        ld r2, -16(r14)
        ld r3, -24(r14)
        ld r4, -32(r14)
        ld r5, -40(r14)
        ld r6, -48(r14)
        ld r7, -56(r14)
        ld r8, -64(r14)
        ld r9, -72(r14)
        ld r10, -80(r14)
        ld r11, -88(r14)
        ld r12, -96(r14)
        ld r13, -104(r14)
        ld r15, -112(r14)
        mret
