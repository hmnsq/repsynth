# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the Linux architecture port of a word machine (ARC-OS-LINUX): the table of producers, one per file of arch/<m>/, and the function that assembles them.

What goes in it, and what must not: the table and the assembler; the emitters live in the modules of this package. What must not: any file text.

Why this resolution: the table is the single statement of which function writes which file, so finding F-07 (files with two or three producers) cannot come back unseen.
Architecture and design: ARC-OS-LINUX; DES-OS-LINUX-101.
"""
from __future__ import annotations


import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from . import arch  # noqa: E402
from . import asm  # noqa: E402
from . import kernel  # noqa: E402
from . import mm  # noqa: E402
from . import uapi  # noqa: E402

PRODUCERS = {
    "Kconfig": arch.emit_kconfig,
    "Kconfig.debug": arch.emit_kconfig_debug,
    "Makefile": arch.emit_makefile,
    "include/asm/Kbuild": asm.emit_kbuild,
    "include/asm/atomic.h": asm.emit_atomic_h,
    "include/asm/csr.h": asm.emit_csr_h,
    "include/asm/elf.h": asm.emit_elf_h,
    "include/asm/io.h": asm.emit_io_h,
    "include/asm/irqflags.h": asm.emit_irqflags_h,
    "include/asm/mmu.h": asm.emit_mmu_h,
    "include/asm/mmu_context.h": asm.emit_mmu_context_h,
    "include/asm/page.h": asm.emit_page_h,
    "include/asm/pgalloc.h": asm.emit_pgalloc_h,
    "include/asm/pgtable.h": asm.emit_pgtable_h,
    "include/asm/processor.h": asm.emit_processor_h,
    "include/asm/ptrace.h": asm.emit_ptrace_h,
    "include/asm/switch_to.h": asm.emit_switch_to_h,
    "include/asm/syscall.h": asm.emit_syscall_h,
    "include/asm/syscalls.h": asm.emit_syscalls_h,
    "include/asm/thread_info.h": asm.emit_thread_info_h,
    "include/asm/tlbflush.h": asm.emit_tlbflush_h,
    "include/asm/uaccess.h": asm.emit_uaccess_h,
    "include/asm/unistd.h": asm.emit_unistd_h,
    "include/asm/wm_entry.h": asm.emit_wm_entry_h,
    "include/uapi/asm/Kbuild": uapi.emit_asm_kbuild,
    "include/uapi/asm/bitsperlong.h": uapi.emit_asm_bitsperlong_h,
    "include/uapi/asm/byteorder.h": uapi.emit_asm_byteorder_h,
    "include/uapi/asm/ptrace.h": uapi.emit_asm_ptrace_h,
    "include/uapi/asm/sigcontext.h": uapi.emit_asm_sigcontext_h,
    "include/uapi/asm/signal.h": uapi.emit_asm_signal_h,
    "include/uapi/asm/unistd.h": uapi.emit_asm_unistd_h,
    "kernel/Makefile": kernel.emit_makefile,
    "kernel/asm-offsets.c": kernel.emit_asm_offsets_c,
    "kernel/entry.S": kernel.emit_entry_s,
    "kernel/head.S": kernel.emit_head_s,
    "kernel/irq.c": kernel.emit_irq_c,
    "kernel/process.c": kernel.emit_process_c,
    "kernel/ptrace.c": kernel.emit_ptrace_c,
    "kernel/reset.c": kernel.emit_reset_c,
    "kernel/serial.c": kernel.emit_serial_c,
    "kernel/setup.c": kernel.emit_setup_c,
    "kernel/signal.c": kernel.emit_signal_c,
    "kernel/switch.S": kernel.emit_switch_s,
    "kernel/sys.c": kernel.emit_sys_c,
    "kernel/syscall_table.c": kernel.emit_syscall_table_c,
    "kernel/time.c": kernel.emit_time_c,
    "kernel/traps.c": kernel.emit_traps_c,
    "kernel/vmlinux.lds.S": kernel.emit_vmlinux_lds_s,
    "mm/Makefile": mm.emit_makefile,
    "mm/fault.c": mm.emit_fault_c,
    "mm/init.c": mm.emit_init_c,
    "kernel/pic.c": kernel.emit_pic_c,
    "kernel/platform.c": kernel.emit_platform_c,
    "configs/defconfig": arch.emit_defconfig,
}


def arch_files(mc: dict) -> dict:
    """the contract → every file of arch/<m>/, each from exactly one function

    Errors and invariants: refuses a path produced twice; for every file not changed below, the text equals today's last writer's text
    Why a function of its own: F-07
    Traces: MRD WMS-03 | Design: DES-OS-LINUX-101
    Tested by: tests/os/test_linux_kernel.py::test_one_producer_per_file, tests/os/test_linux_kernel.py::test_unchanged_files_identical
    """
    a = "arch/%s" % mc["name"]
    return {"%s/%s" % (a, path): fn(mc) for path, fn in PRODUCERS.items()}


def _arch_files_0_3_3(mc: dict) -> dict:
    """The carried composition (gen/os/ports.py linux_arch, which writes some files two or three times),
    kept as the reference for the byte-identical check of phase 6."""
    import ports
    return ports.linux_arch(mc)

