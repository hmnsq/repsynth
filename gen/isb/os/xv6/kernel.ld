/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: MIT
   G4: xv6 kernel layout for a word machine: reset at 0 (family), symbols as xv6's kernel.ld names them. */
/* Traces: MRD WMS-04 | Design: DES-OS-XV6-014
   Tested by: tests/isb/test_wmos.py (boot, by the testers) */
OUTPUT_ARCH( "bwm" )
ENTRY( _entry )
SECTIONS
{
  . = 0x0;
  .text : { kernel/entry.o(.text) *(.text .text.*) . = ALIGN(0x1000); _trampoline = .; *(trampsec) . = ALIGN(0x1000); PROVIDE(etext = .); }
  .rodata : { . = ALIGN(16); *(.srodata .srodata.*) *(.rodata .rodata.*) }
  .data : { . = ALIGN(16); *(.sdata .sdata.*) *(.data .data.*) }
  .bss : { . = ALIGN(16); *(.sbss .sbss.*) *(.bss .bss.*) }
  PROVIDE(end = .);
}
