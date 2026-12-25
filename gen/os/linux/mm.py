# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the emitters of the sources of mm/ for the Linux architecture port of a word machine (ARC-OS-LINUX).

What goes in it, and what must not: one function per generated file, each returning that file's text from the machine contract; no file is written here, and no file has a second producer (finding F-07).

Why this resolution: the port's files are grouped by the directory they live in, so a reader finds a file's producer by its path; inside a group, one function per file (rule A.2).
Architecture and design: ARC-OS-LINUX; DES-OS-LINUX-101 to DES-OS-LINUX-109.
"""
from __future__ import annotations


def emit_makefile(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0-only", "", "make") + "obj-y := init.o fault.o\n"


def emit_fault_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0-only", "do_page_fault.") + """#include <linux/mm.h>
#include <linux/sched/signal.h>
#include <asm/ptrace.h>
#include <asm/wm_entry.h>
void do_page_fault(struct pt_regs *regs, unsigned long addr, int write, int exec)
{
	struct mm_struct *mm = current->mm;
	struct vm_area_struct *vma;
	unsigned int flags = FAULT_FLAG_DEFAULT | (write ? FAULT_FLAG_WRITE : 0) | FAULT_FLAG_USER;
	vm_fault_t fault;
	vma = lock_mm_and_find_vma(mm, addr, regs);
	if (!vma) {
		force_sig_fault(SIGSEGV, SEGV_MAPERR, (void __user *) addr);
		return;
	}
	if ((write && !(vma->vm_flags & VM_WRITE)) || (exec && !(vma->vm_flags & VM_EXEC))) {
		mmap_read_unlock(mm);
		force_sig_fault(SIGSEGV, SEGV_ACCERR, (void __user *) addr);
		return;
	}
	fault = handle_mm_fault(vma, addr, flags, regs);
	if (!(fault & VM_FAULT_COMPLETED) && !(fault & VM_FAULT_RETRY))
		mmap_read_unlock(mm);
	if (fault & VM_FAULT_ERROR)
		force_sig_fault(SIGBUS, BUS_ADRERR, (void __user *) addr);
}
"""


def emit_init_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import _c
    mc["name"]
    return _c("paging_init and mem_init: the linear map from early_pg_dir in swapper_pg_dir.") + """#include <linux/mm.h>
#include <linux/memblock.h>
#include <linux/initrd.h>
#include <asm/pgtable.h>
#include <asm/csr.h>
pgd_t swapper_pg_dir[PTRS_PER_PGD] __page_aligned_bss;
unsigned long empty_zero_page[PAGE_SIZE / sizeof(unsigned long)] __page_aligned_bss;
EXPORT_SYMBOL(empty_zero_page);
void __init paging_init(void)
{
	unsigned long max_zone_pfns[MAX_NR_ZONES] = { 0 };
	int i;
	/* the kernel half: the 1 GiB leaves head.S made; the user half stays empty */
	for (i = PTRS_PER_PGD / 2; i < PTRS_PER_PGD; i++)
		swapper_pg_dir[i] = early_pg_dir[i];
	wm_csr_write_satp(satp_from_pgd(swapper_pg_dir));
	__asm__ volatile ("sfence" ::: "memory");
	max_zone_pfns[ZONE_NORMAL] = PFN_DOWN(memblock_end_of_DRAM());
	free_area_init(max_zone_pfns);
}
void __init mem_init(void)
{
	memblock_free_all();
}
"""


