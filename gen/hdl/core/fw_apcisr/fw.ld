/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: GPL-3.0-only */
ENTRY(_start)
MEMORY {
  ram (rwx) : ORIGIN = 0x00000000, LENGTH = 0x10000
}
SECTIONS {
  .text : {
    KEEP(*(.text.start))
    *(.text .text.*)
    *(.rodata .rodata.* .srodata .srodata.*)
  } >ram
  .data : {
    *(.data .data.* .sdata .sdata.*)
  } >ram
  .bss (NOLOAD) : {
    *(.bss .bss.* .sbss .sbss.* COMMON)
  } >ram
  /DISCARD/ : {
    *(.note .note.* .eh_frame .eh_frame.* .comment)
  }
}
