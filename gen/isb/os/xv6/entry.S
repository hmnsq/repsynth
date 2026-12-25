# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: MIT
# Traces: MRD WMS-04 | Design: DES-OS-XV6-007
# Tested by: tests/isb/test_wmos.py (boot, by the testers)
# RC4: the kernel starts at 0 in M mode (family reset). Set the stack to stack0 + 4096 and call start().
        .text
        .global _entry
_entry:
        la r14, stack0
        li r11, 4096
        add r14, r14, r11
        jal r15, start
spin:
        jal r0, spin
