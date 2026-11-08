# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: MIT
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
