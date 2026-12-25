# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the emitters of the sources of kernel/ for the Linux architecture port of a word machine (ARC-OS-LINUX).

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
    from linux_kernel import NOTICE
    # The carried generator wrote this file and then added serial.o to it in a second statement; one producer now.
    text = f"# {NOTICE}\n# SPDX-License-Identifier: GPL-2.0-only\nextra-y := vmlinux.lds\nobj-y := head.o entry.o switch.o traps.o time.o setup.o process.o signal.o syscall_table.o irq.o reset.o ptrace.o serial.o sys.o\n"
    # the two new files of DES-OS-LINUX-103 and 106
    return _swap(text, "serial.o sys.o\n", "serial.o sys.o pic.o platform.o\n", "kernel/Makefile objects")


def emit_asm_offsets_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0-only", "offsets for the assembly files.") + """#define ASM_OFFSETS_C
#include <linux/kbuild.h>
#include <asm/wm_entry.h>
#include <linux/sched.h>
#include <asm/ptrace.h>
void asm_offsets(void)
{
	DEFINE(PT_SIZE_ON_STACK, sizeof(struct pt_regs));
	OFFSET(PT_EPC, pt_regs, epc);
	OFFSET(PT_CAUSE, pt_regs, cause);
	OFFSET(PT_STATUS, pt_regs, status);
	OFFSET(TASK_THREAD, task_struct, thread);
}
"""


def emit_entry_s(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    n = mc["name"]
    r = mc["regs"]
    sp, ra, a0 = r["sp"], r["ra"], r["args"][0]
    gp = [i for i in range(1, r["count"])]
    save = "\n".join(f"        st r{i}, {8 * (i - 1)}(r{sp})" for i in gp if i != sp)
    rest = "\n".join(f"        ld r{i}, {8 * (i - 1)}(r{sp})" for i in gp if i != sp)
    frame = 8 * (len(gp) + 3)
    sc_ = mc["csrs"]["scratch"]
    st_ = mc["csrs"]["status"]
    return _hdr("GPL-2.0-only", f"Linux exception entry for {n}: pt_regs is r1..r15, epc, cause, status. scratch holds the kernel stack top while in U and 0 while in the kernel.", "asm") + f"""#define PT_SIZE {frame}
        .text
        .global handle_exception
        .global ret_from_exception
        .p2align 2
handle_exception:
        csrrw r{sp}, r{sp}, 0x{sc_:03X}
        bne r{sp}, r0, 1f
        csrrs r{sp}, r0, 0x{sc_:03X}
1:
        li r11, -PT_SIZE
        add r{sp}, r{sp}, r11
{save}
        csrrs r11, r0, 0x{sc_:03X}
        st r11, {8 * (sp - 1)}(r{sp})
        csrrw r0, r0, 0x{sc_:03X}
        csrrs r11, r0, 0x{mc['csrs']['epc']:03X}
        st r11, {8 * len(gp)}(r{sp})
        csrrs r11, r0, 0x{mc['csrs']['cause']:03X}
        st r11, {8 * (len(gp) + 1)}(r{sp})
        csrrs r11, r0, 0x{st_:03X}
        st r11, {8 * (len(gp) + 2)}(r{sp})
        add r{a0}, r{sp}, r0
        jal r{ra}, do_trap
ret_from_exception:
        ld r11, {8 * len(gp)}(r{sp})
        csrrw r0, r11, 0x{mc['csrs']['epc']:03X}
        ld r11, {8 * (len(gp) + 2)}(r{sp})
        csrrw r0, r11, 0x{st_:03X}
        li r12, 51
        shl r11, r11, r12
        li r12, 62
        shr r11, r11, r12
        bne r11, r0, 2f
        li r12, PT_SIZE
        add r12, r{sp}, r12
        csrrw r0, r12, 0x{sc_:03X}
2:
{rest}
        ld r{sp}, {8 * (sp - 1)}(r{sp})
        mret
"""


def emit_head_s(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import NOTICE, _t, page_offset
    n = mc["name"]
    r = mc["regs"]
    kw = {"N": n, "NU": n.upper(), "SP": r["sp"], "RA": r["ra"], "A0": r["args"][0], "A1": r["args"][1],
              "PO": f"0x{page_offset(mc):x}", "PHYS": f"0x{(1 << 64) - page_offset(mc):x}",
              "SATP": f"{mc['csrs']['satp']:x}", "TVEC": f"{mc['csrs']['tvec']:x}", "MODE": mc["page"]["satp_mode"],
              "VA": mc["page"]["va_bits"], "UART": f"0x{mc['devices']['uart']:x}", "RET": mc["syscall"]["ret_reg"],
              "NR": mc["syscall"]["number_reg"], "PTE_V": mc["page"]["pte"]["V"]}
    return _t(f"""# {NOTICE}
# SPDX-License-Identifier: GPL-2.0-only
# Linux _start for @N@ (gen/os/linux_kernel.py): runs at physical 0 with paging off; maps 4 GiB at 0 and at
# PAGE_OFFSET with 1 GiB leaves in early_pg_dir, turns paging on, jumps to the high address, then start_kernel.
#include <asm/thread_info.h>
        .section .head.text, "ax"
        .global _start
_start:
        la r10, @PHYS@                    # physical = virtual + 2^(va_bits-1) (mod 2^64)
        la r2, early_pg_dir
        add r2, r2, r10                 # r2: physical address of early_pg_dir
        li r3, 0                          # gigapage index
        li r4, 4
1:
        li r5, 28
        shl r6, r3, r5                    # PPN of gigapage i, already shifted to the PTE field (i << 30 >> 12 << 10)
        li r7, 0xCF                       # V R W X A D
        add r6, r6, r7
        li r5, 3
        shl r7, r3, r5
        add r8, r2, r7
        st r6, 0(r8)                      # identity entry i
        li r9, 0x800                      # entry 0x100 (PAGE_OFFSET) * 8
        add r8, r8, r9
        st r6, 0(r8)                      # high entry 0x100 + i
        li r5, 1
        add r3, r3, r5
        blt r3, r4, 1b
        li r5, 12
        shr r6, r2, r5                    # PPN of early_pg_dir
        li r7, @MODE@
        li r5, 60
        shl r7, r7, r5
        add r6, r6, r7
        csrrw r0, r6, 0x@SATP@
        sfence
        la r12, 2f                        # the high address of the next instruction
        jalr r0, 0(r12)
2:
        la r@SP@, init_thread_union
        li r11, THREAD_SIZE
        add r@SP@, r@SP@, r11
        la r12, handle_exception
        csrrw r0, r12, 0x@TVEC@
        csrrw r0, r0, 0x340               # scratch = 0: in the kernel
        jal r@RA@, start_kernel
3:
        jal r0, 3b
        .section .bss..page_aligned, "aw"
        .p2align 12
        .global early_pg_dir
early_pg_dir:
        .zero 4096
""", kw)


def emit_irq_c(mc: dict):
    """init_IRQ() calls wm_pic_init() and sets ie.MEIE

    Errors and invariants: none beyond the types.
    Why a function of its own: it is one element of the design.
    Traces: MRD SELF-05 | Design: DES-OS-LINUX-105
    Tested by: none named in the design
    """
    from linux_kernel import _c
    mc["name"]
    text = _c("interrupts: the timer only (RC2 draft has no external interrupt controller).") + \
            "#include <linux/init.h>\n#include <linux/irq.h>\nvoid __init init_IRQ(void) { }\n"
    # DES-OS-LINUX-105: init_IRQ() brings up the controller and enables the external interrupt (ie bit = its cause).
    ext = mc["devices"]["pic"]["cause"]
    text = _swap(text, "interrupts: the timer only (RC2 draft has no external interrupt controller).",
                 "interrupts: the timer, and the external interrupt through the board's controller (kernel/pic.c).", "irq.c heading")
    text = _swap(text, "#include <linux/irq.h>\nvoid __init init_IRQ(void) { }\n",
                 "#include <linux/irq.h>\n#include <asm/csr.h>\n#include <asm/wm_entry.h>\n#define WM_IE_MEIE (1UL << %d)\n"
                 "extern void wm_pic_init(void);\nvoid __init init_IRQ(void)\n{\n\twm_pic_init();\n"
                 "\twm_csr_write_ie(wm_csr_read_ie() | WM_IE_MEIE);\n}\n" % ext, "irq.c init_IRQ")
    return text


def emit_process_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import _c, _t, page_offset
    n = mc["name"]
    r = mc["regs"]
    kw = {"N": n, "NU": n.upper(), "SP": r["sp"], "RA": r["ra"], "A0": r["args"][0], "A1": r["args"][1],
              "PO": f"0x{page_offset(mc):x}", "PHYS": f"0x{(1 << 64) - page_offset(mc):x}",
              "SATP": mc["csrs"]["satp"], "TVEC": mc["csrs"]["tvec"], "MODE": mc["page"]["satp_mode"],
              "VA": mc["page"]["va_bits"], "UART": f"0x{mc['devices']['uart']:x}", "RET": mc["syscall"]["ret_reg"],
              "NR": mc["syscall"]["number_reg"], "PTE_V": mc["page"]["pte"]["V"]}
    return _t(_c("threads: copy_thread, start_thread, idle, wchan.") + """#include <linux/sched.h>
#include <linux/sched/task.h>
#include <linux/sched/task_stack.h>
#include <linux/sched/debug.h>
#include <linux/cpu.h>
#include <asm/ptrace.h>
#include <asm/csr.h>
#include <asm/wm_entry.h>
extern void ret_from_fork(void);
int copy_thread(struct task_struct *p, const struct kernel_clone_args *args)
{
	struct pt_regs *childregs = task_pt_regs(p);
	memset(&p->thread, 0, sizeof(p->thread));
	if (args->fn) {
		memset(childregs, 0, sizeof(*childregs));
		childregs->status = WM_STATUS_MPP | WM_STATUS_MPIE;   /* kernel thread: back to M */
		p->thread.r12 = (unsigned long) args->fn;
		p->thread.r13 = (unsigned long) args->fn_arg;
	} else {
		*childregs = *current_pt_regs();
		childregs->r@RET@ = 0;
		if (args->stack)
			childregs->r@SP@ = args->stack;
		if (args->flags & CLONE_SETTLS)
			childregs->r10 = args->tls;                   /* r10: the thread pointer of the glibc port */
		p->thread.r12 = 0;
	}
	p->thread.r@RA@ = (unsigned long) ret_from_fork;
	p->thread.r@SP@ = (unsigned long) childregs;
	return 0;
}
void start_thread(struct pt_regs *regs, unsigned long pc, unsigned long sp)
{
	regs->epc = pc;
	regs->r@SP@ = sp;
	regs->status = (wm_csr_read_status() & ~WM_STATUS_MPP) | WM_STATUS_MPIE;   /* mret to U */
}
void flush_thread(void) { }
void arch_cpu_idle(void)
{
	__asm__ volatile ("wfi");
	raw_local_irq_enable();
}
unsigned long __get_wchan(struct task_struct *p)
{
	return p->thread.r@RA@;
}
""", kw)


def emit_ptrace_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import _c, _t, page_offset
    n = mc["name"]
    r = mc["regs"]
    kw = {"N": n, "NU": n.upper(), "SP": r["sp"], "RA": r["ra"], "A0": r["args"][0], "A1": r["args"][1],
              "PO": f"0x{page_offset(mc):x}", "PHYS": f"0x{(1 << 64) - page_offset(mc):x}",
              "SATP": mc["csrs"]["satp"], "TVEC": mc["csrs"]["tvec"], "MODE": mc["page"]["satp_mode"],
              "VA": mc["page"]["va_bits"], "UART": f"0x{mc['devices']['uart']:x}", "RET": mc["syscall"]["ret_reg"],
              "NR": mc["syscall"]["number_reg"], "PTE_V": mc["page"]["pte"]["V"]}
    return _t(_c("ptrace: the general registers as one regset.") + """#include <linux/ptrace.h>
#include <linux/regset.h>
#include <linux/elf.h>
#include <linux/sched/task_stack.h>
static int wm_gpr_get(struct task_struct *t, const struct user_regset *rs, struct membuf to)
{
	return membuf_write(&to, task_pt_regs(t), sizeof(struct pt_regs));
}
static int wm_gpr_set(struct task_struct *t, const struct user_regset *rs, unsigned int pos, unsigned int count,
		      const void *kbuf, const void __user *ubuf)
{
	struct pt_regs regs = *task_pt_regs(t);
	int ret = user_regset_copyin(&pos, &count, &kbuf, &ubuf, &regs, 0, sizeof(regs));
	if (!ret) {
		regs.status = task_pt_regs(t)->status;   /* never from user */
		*task_pt_regs(t) = regs;
	}
	return ret;
}
static const struct user_regset wm_regsets[] = {
	{ .core_note_type = NT_PRSTATUS, .n = sizeof(struct pt_regs) / sizeof(long), .size = sizeof(long),
	  .align = sizeof(long), .regset_get = wm_gpr_get, .set = wm_gpr_set },
};
static const struct user_regset_view wm_view = { .name = "@N@", .e_machine = EM_@NU@, .regsets = wm_regsets, .n = 1 };
const struct user_regset_view *task_user_regset_view(struct task_struct *task) { return &wm_view; }
void ptrace_disable(struct task_struct *child) { }
long arch_ptrace(struct task_struct *child, long request, unsigned long addr, unsigned long data)
{
	return ptrace_request(child, request, addr, data);
}
""", kw)


def emit_reset_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import _c
    mc["name"]
    return _c("restart, halt and power-off through the finisher.") + """#include <linux/reboot.h>
#include <linux/pm.h>
#include <asm/csr.h>
void (*pm_power_off)(void);
EXPORT_SYMBOL(pm_power_off);
void machine_restart(char *cmd) { wm_finish(0x7777); for (;;) ; }
void machine_halt(void) { wm_finish(0x5555); for (;;) ; }
void machine_power_off(void) { wm_finish(0x5555); for (;;) ; }
"""


def emit_serial_c(mc: dict):
    """the 8250 port takes its IRQ from PIC line 0 instead of polling

    Errors and invariants: none beyond the types.
    Why a function of its own: it is one element of the design.
    Traces: MRD WMS-03 | Design: DES-OS-LINUX-107
    Tested by: none named in the design
    """
    from linux_kernel import _c, _t, page_offset
    n = mc["name"]
    r = mc["regs"]
    kw = {"N": n, "NU": n.upper(), "SP": r["sp"], "RA": r["ra"], "A0": r["args"][0], "A1": r["args"][1],
              "PO": f"0x{page_offset(mc):x}", "PHYS": f"0x{(1 << 64) - page_offset(mc):x}",
              "SATP": mc["csrs"]["satp"], "TVEC": mc["csrs"]["tvec"], "MODE": mc["page"]["satp_mode"],
              "VA": mc["page"]["va_bits"], "UART": f"0x{mc['devices']['uart']:x}", "RET": mc["syscall"]["ret_reg"],
              "NR": mc["syscall"]["number_reg"], "PTE_V": mc["page"]["pte"]["V"]}
    text = _t(_c("the UART as an 8250 platform device (polled: irq 0) for the console tty ttyS0.") + """#include <linux/init.h>
#include <linux/platform_device.h>
#include <linux/serial_8250.h>
static struct plat_serial8250_port wm_uart[] = {
	{ .mapbase = @UART@, .irq = 0, .uartclk = 115200 * 16, .iotype = UPIO_MEM, .regshift = 0,
	  .flags = UPF_BOOT_AUTOCONF | UPF_IOREMAP | UPF_SKIP_TEST },
	{ },
};
static struct platform_device wm_uart_device = {
	.name = "serial8250", .id = PLAT8250_DEV_PLATFORM, .dev = { .platform_data = wm_uart },
};
static int __init wm_serial_init(void)
{
	return platform_device_register(&wm_uart_device);
}
arch_initcall(wm_serial_init);
""", kw)
    # DES-OS-LINUX-107: the UART interrupts through its controller line instead of being polled. The line is mapped
    # at initialisation, since a Linux interrupt number exists only once the controller's domain does.
    line = mc["devices"]["uart_line"]
    text = _swap(text, "(polled: irq 0)", "(interrupt: controller line %d)" % line, "serial.c heading")
    text = _swap(text, "static int __init wm_serial_init(void)\n{\n",
                 "extern unsigned int wm_pic_irq(unsigned int line);\nstatic int __init wm_serial_init(void)\n{\n"
                 "\twm_uart[0].irq = wm_pic_irq(%d);\n\tif (!wm_uart[0].irq)\n\t\treturn -ENXIO;\n" % line, "serial.c init")
    return text


def emit_setup_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0-only", "setup_arch, the boot information block and the early console.") + f"""#include <linux/init.h>
#include <linux/memblock.h>
#include <linux/console.h>
#include <linux/initrd.h>
#include <linux/string.h>
#include <asm/setup.h>
#include <asm/sections.h>
#include <asm/csr.h>
struct wm_bootinfo {{ u64 magic, ram_size, initrd_start, initrd_size; char cmdline[256]; }};
static void wm_early_write(struct console *con, const char *s, unsigned n)
{{
\twhile (n--)
\t\twm_uart_putc(*s++);
}}
static struct console wm_early = {{ .name = "wmearly", .write = wm_early_write, .flags = CON_PRINTBUFFER | CON_BOOT, .index = -1 }};
extern void paging_init(void);
void __init setup_arch(char **cmdline_p)
{{
\tconst struct wm_bootinfo *bi = __va(0x{mc['boot']['bootinfo']:X}UL);
\tu64 ram = 0x{mc['boot']['ram_size']:X}UL;
\tregister_console(&wm_early);
\tif (bi->magic == 0x{mc['boot']['bootinfo_magic']:X}ULL) {{
\t\tram = bi->ram_size;
\t\tif (bi->cmdline[0])
\t\t\tstrscpy(boot_command_line, bi->cmdline, COMMAND_LINE_SIZE);
#ifdef CONFIG_BLK_DEV_INITRD
\t\tif (bi->initrd_size) {{
\t\t\tinitrd_start = (unsigned long) __va(bi->initrd_start);
\t\t\tinitrd_end = initrd_start + bi->initrd_size;
\t\t\tmemblock_reserve(bi->initrd_start, bi->initrd_size);
\t\t}}
#endif
\t}}
\tmemblock_add(0x{mc['boot']['ram_base']:X}, ram);
\tmemblock_reserve(__pa(_text), _end - _text);
\tmemblock_reserve(0x{mc['boot']['bootinfo']:X}UL, sizeof(*bi));
\tpaging_init();
\t*cmdline_p = boot_command_line;
}}
"""


def emit_signal_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    r = mc["regs"]
    sp, ra, _a0 = r["sp"], r["ra"], r["args"][0]
    return _hdr("GPL-2.0-only", "signal delivery and rt_sigreturn.") + f"""#include <linux/signal.h>
#include <linux/syscalls.h>
#include <linux/sched/signal.h>
#include <linux/resume_user_mode.h>
#include <asm/ucontext.h>
#include <asm/syscalls.h>
#include <asm/wm_entry.h>
#include <asm/ptrace.h>
struct rt_sigframe {{ struct siginfo info; struct ucontext uc; struct pt_regs regs; }};
static void setup_rt_frame(struct ksignal *ksig, sigset_t *set, struct pt_regs *regs)
{{
\tstruct rt_sigframe __user *frame = (void __user *) ((regs->r{sp} - sizeof(*frame)) & ~15UL);
\tif (copy_siginfo_to_user(&frame->info, &ksig->info) || copy_to_user(&frame->regs, regs, sizeof(*regs)) ||
\t    __save_altstack(&frame->uc.uc_stack, regs->r{sp}) || copy_to_user(&frame->uc.uc_sigmask, set, sizeof(*set))) {{
\t\tforce_sigsegv(ksig->sig);
\t\treturn;
\t}}
\tregs->r{sp} = (unsigned long) frame;
\tregs->r{mc['regs']['args'][0]} = ksig->sig;
\tregs->r{mc['regs']['args'][1]} = (unsigned long) &frame->info;
\tregs->r{mc['regs']['args'][2]} = (unsigned long) &frame->uc;
\tregs->r{ra} = (unsigned long) ksig->ka.sa.sa_restorer;
\tregs->epc = (unsigned long) ksig->ka.sa.sa_handler;
}}
SYSCALL_DEFINE0(rt_sigreturn)
{{
\tstruct pt_regs *regs = current_pt_regs();
\tstruct rt_sigframe __user *frame = (void __user *) regs->r{sp};
\tunsigned long status = regs->status;
\tsigset_t set;
\tcurrent->restart_block.fn = do_no_restart_syscall;
\tif (copy_from_user(&set, &frame->uc.uc_sigmask, sizeof(set)) || copy_from_user(regs, &frame->regs, sizeof(*regs)))
\t\tgoto badframe;
\tregs->status = status;   /* never from user memory */
\tset_current_blocked(&set);
\tif (restore_altstack(&frame->uc.uc_stack))
\t\tgoto badframe;
\treturn regs->r{mc['syscall']['ret_reg']};
badframe:
\tforce_sig(SIGSEGV);
\treturn 0;
}}
void arch_do_signal_or_restart(struct pt_regs *regs)
{{
\tstruct ksignal ksig;
\tif (get_signal(&ksig)) {{
\t\tsetup_rt_frame(&ksig, sigmask_to_save(), regs);
\t\tsignal_setup_done(0, &ksig, 0);
\t}}
}}
"""


def emit_switch_s(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import NOTICE, _t, page_offset
    n = mc["name"]
    r = mc["regs"]
    kw = {"N": n, "NU": n.upper(), "SP": r["sp"], "RA": r["ra"], "A0": r["args"][0], "A1": r["args"][1],
              "PO": f"0x{page_offset(mc):x}", "PHYS": f"0x{(1 << 64) - page_offset(mc):x}",
              "SATP": mc["csrs"]["satp"], "TVEC": mc["csrs"]["tvec"], "MODE": mc["page"]["satp_mode"],
              "VA": mc["page"]["va_bits"], "UART": f"0x{mc['devices']['uart']:x}", "RET": mc["syscall"]["ret_reg"],
              "NR": mc["syscall"]["number_reg"], "PTE_V": mc["page"]["pte"]["V"]}
    regs = [r["ra"], r["sp"]] + list(r["callee_saved"])
    st = "\n".join(f"        st r{x}, {8 * k}(r1)" for k, x in enumerate(regs))
    ld = "\n".join(f"        ld r{x}, {8 * k}(r2)" for k, x in enumerate(regs))
    return _t(f"""# {NOTICE}
# SPDX-License-Identifier: GPL-2.0-only
# __switch_to(prev, next) over task_struct.thread (offset TASK_THREAD from asm-offsets); returns prev in r1.
# ret_from_fork: schedule_tail(prev); a kernel thread calls fn(arg) from r12 and r13; then back to user.
#include <generated/asm-offsets.h>
        .text
        .global __switch_to
        .global ret_from_fork
        .p2align 2
__switch_to:
        li r11, TASK_THREAD
        add r1, r1, r11
        add r2, r2, r11
{st}
{ld}
        sub r1, r1, r11                   # r1 = prev again (the return value)
        jalr r0, 0(r@RA@)
ret_from_fork:
        jal r@RA@, schedule_tail
        beq r12, r0, 1f
        add r1, r13, r0
        jalr r@RA@, 0(r12)                # kernel thread: fn(arg); returns only after kernel_execve
1:
        add r1, r@SP@, r0
        jal r@RA@, wm_exit_to_user
        jal r0, ret_from_exception
""", kw)


def emit_sys_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import _c
    mc["name"]
    return _c("architecture system calls: mmap with a byte offset.") + """#include <linux/syscalls.h>
#include <linux/mm.h>
SYSCALL_DEFINE6(mmap, unsigned long, addr, unsigned long, len, unsigned long, prot, unsigned long, flags,
		unsigned long, fd, unsigned long, off)
{
	if (off & ~PAGE_MASK)
		return -EINVAL;
	return ksys_mmap_pgoff(addr, len, prot, flags, fd, off >> PAGE_SHIFT);
}
"""


def emit_syscall_table_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0-only", "sys_call_table from the generic list.") + """#include <linux/syscalls.h>
#include <asm/syscalls.h>
#include <asm/unistd.h>
#undef __SYSCALL
#define __SYSCALL(nr, call) [nr] = (call),
void *sys_call_table[__NR_syscalls] = {
	[0 ... __NR_syscalls - 1] = sys_ni_syscall,
#include <asm/unistd.h>
};
"""


def emit_time_c(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0-only", "CLINT clocksource and clockevent.") + """#include <linux/clocksource.h>
#include <linux/clockchips.h>
#include <linux/init.h>
#include <asm/csr.h>
#include <asm/wm_entry.h>
#define WM_TIMEBASE_HZ 10000000

static u64 wm_read(struct clocksource *cs) { return wm_time_now(); }
static struct clocksource wm_clocksource = {
	.name = "wm-clint", .rating = 300, .read = wm_read, .mask = CLOCKSOURCE_MASK(64),
	.flags = CLOCK_SOURCE_IS_CONTINUOUS,
};
static int wm_next_event(unsigned long delta, struct clock_event_device *ce)
{
	wm_timer_set(wm_time_now() + delta);
	return 0;
}
static struct clock_event_device wm_clockevent = {
	.name = "wm-clint", .features = CLOCK_EVT_FEAT_ONESHOT, .rating = 300, .set_next_event = wm_next_event,
};
void wm_timer_interrupt(void)
{
	wm_timer_set(~0UL);
	wm_clockevent.event_handler(&wm_clockevent);
}
void __init time_init(void)
{
	clocksource_register_hz(&wm_clocksource, WM_TIMEBASE_HZ);
	wm_clockevent.cpumask = cpumask_of(0);
	clockevents_config_and_register(&wm_clockevent, WM_TIMEBASE_HZ, 100, 0x7fffffff);
	wm_csr_write_ie(wm_csr_read_ie() | WM_IE_MTIE);
}
"""


def emit_traps_c(mc: dict):
    """cause 11 → wm_pic_dispatch() between irq_enter and irq_exit, as cause 7 calls the timer

    Errors and invariants: none beyond the types.
    Why a function of its own: the trap entry is where causes are told apart
    Traces: MRD SELF-05 | Design: DES-OS-LINUX-104
    Tested by: tests/os/test_virtio_boot.py::test_external_cause_dispatched
    """
    from linux_kernel import _c, _t, page_offset
    n = mc["name"]
    r = mc["regs"]
    kw = {"N": n, "NU": n.upper(), "SP": r["sp"], "RA": r["ra"], "A0": r["args"][0], "A1": r["args"][1],
              "PO": f"0x{page_offset(mc):x}", "PHYS": f"0x{(1 << 64) - page_offset(mc):x}",
              "SATP": mc["csrs"]["satp"], "TVEC": mc["csrs"]["tvec"], "MODE": mc["page"]["satp_mode"],
              "VA": mc["page"]["va_bits"], "UART": f"0x{mc['devices']['uart']:x}", "RET": mc["syscall"]["ret_reg"],
              "NR": mc["syscall"]["number_reg"], "PTE_V": mc["page"]["pte"]["V"]}
    text = _t(_c("do_trap: interrupts through irq_enter/irq_exit, system calls, page faults, exit work to user.") + """#include <linux/sched.h>
#include <linux/sched/signal.h>
#include <linux/sched/debug.h>
#include <linux/hardirq.h>
#include <asm/wm_entry.h>
#include <linux/irq.h>
#include <linux/resume_user_mode.h>
#include <linux/kernel.h>
#include <linux/syscalls.h>
#include <asm/csr.h>
#include <asm/ptrace.h>
typedef long (*syscall_t)(unsigned long, unsigned long, unsigned long, unsigned long, unsigned long, unsigned long);
extern void *sys_call_table[];
extern void wm_timer_interrupt(void);
extern void do_page_fault(struct pt_regs *regs, unsigned long addr, int write, int exec);
extern void arch_do_signal_or_restart(struct pt_regs *regs);

void wm_exit_to_user(struct pt_regs *regs)
{
	unsigned long ti;
	if (!user_mode(regs))
		return;
	while ((ti = read_thread_flags()) & (_TIF_NEED_RESCHED | _TIF_SIGPENDING | _TIF_NOTIFY_RESUME | _TIF_NOTIFY_SIGNAL)) {
		local_irq_enable();
		if (ti & _TIF_NEED_RESCHED)
			schedule();
		if (ti & (_TIF_SIGPENDING | _TIF_NOTIFY_SIGNAL))
			arch_do_signal_or_restart(regs);
		if (ti & _TIF_NOTIFY_RESUME)
			resume_user_mode_work(regs);
		local_irq_disable();
	}
}

void do_trap(struct pt_regs *regs)
{
	unsigned long cause = regs->cause, tval = wm_csr_read_tval();
	if (cause & WM_CAUSE_INTR) {
		irq_enter();
		if ((cause & 0xff) == WM_CAUSE_TIMER)
			wm_timer_interrupt();
		irq_exit();
	} else if (cause == WM_CAUSE_ECALL_U) {
		unsigned long nr = regs->r@NR@;
		regs->epc += 4;
		local_irq_enable();
		regs->r@RET@ = nr < __NR_syscalls ? ((syscall_t) sys_call_table[nr])(regs->r1, regs->r2, regs->r3, regs->r4, regs->r5, regs->r6) : -ENOSYS;
		local_irq_disable();
	} else if (cause == 12 || cause == 13 || cause == 15) {
		local_irq_enable();
		do_page_fault(regs, tval, cause == 15, cause == 12);
		local_irq_disable();
	} else if (cause == 3 && user_mode(regs)) {
		force_sig(SIGTRAP);
	} else if (user_mode(regs)) {
		force_sig(SIGILL);
	} else {
		show_regs(regs);
		panic("unexpected kernel trap: cause %lx epc %lx tval %lx", cause, regs->epc, tval);
	}
	wm_exit_to_user(regs);
}

void show_regs(struct pt_regs *regs)
{
	int i;
	show_regs_print_info(KERN_DEFAULT);
	pr_cont("epc %016lx cause %016lx status %016lx\\n", regs->epc, regs->cause, regs->status);
	for (i = 0; i < 15; i++)
		pr_cont("r%-2d %016lx%s", i + 1, ((unsigned long *) regs)[i], (i % 4) == 3 ? "\\n" : "  ");
	pr_cont("\\n");
}

void show_stack(struct task_struct *task, unsigned long *sp, const char *loglvl)
{
	printk("%sstack pointer %px\\n", loglvl, sp ? sp : (unsigned long *) current_stack_pointer);
}

void __init trap_init(void) { }
""", kw)
    # DES-OS-LINUX-104: the external interrupt goes to the controller's dispatcher, as the timer's goes to the timer.
    # Finding F-19: the handlers reached from here (the tick, the serial driver) read the interrupted registers
    # through get_irq_regs(), so the trap entry must publish them with set_irq_regs() around the dispatch.
    # AD-15: the system call returns to the instruction after the ecall, so the program counter advances by the
    # encoding's step, read from the contract. A coded stream has no constant step (the ecall's length is the
    # code table's), and no designed element gives the kernel that length yet: refused, not guessed (finding F-23).
    step = mc["code"]["pc_step"]
    if step is None:
        raise ValueError("%s: the trap entry needs the length of ecall; a coded stream gives no constant step (F-23)" % mc["name"])
    text = _swap(text, "regs->epc += 4;", "regs->epc += %d;" % step, "traps.c system-call return")
    ext = mc["devices"]["pic"]["cause"]
    text = _swap(text, "extern void wm_timer_interrupt(void);\n",
                 "extern void wm_timer_interrupt(void);\nextern void wm_pic_dispatch(void);\n#define WM_CAUSE_EXTERNAL %d\n" % ext,
                 "traps.c declarations")
    text = _swap(text, "#include <asm/ptrace.h>\n", "#include <asm/ptrace.h>\n#include <asm/irq_regs.h>\n", "traps.c includes")
    text = _swap(text, """		irq_enter();
		if ((cause & 0xff) == WM_CAUSE_TIMER)
			wm_timer_interrupt();
		irq_exit();
""", """		struct pt_regs *old_regs = set_irq_regs(regs);

		irq_enter();
		if ((cause & 0xff) == WM_CAUSE_TIMER)
			wm_timer_interrupt();
		else if ((cause & 0xff) == WM_CAUSE_EXTERNAL)
			wm_pic_dispatch();
		irq_exit();
		set_irq_regs(old_regs);
""", "traps.c interrupt branch")
    return text


def emit_vmlinux_lds_s(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    n = mc["name"]
    return _hdr("GPL-2.0-only", "kernel linker script from the generic macros.", "asm").replace("#", "/*", 1).replace("\n#", "\n *").rstrip("\n") + " */\n" + f"""#include <asm-generic/vmlinux.lds.h>
#include <asm/page.h>
#include <asm/thread_info.h>
OUTPUT_ARCH({n})
ENTRY(_start)
SECTIONS
{{
\t. = PAGE_OFFSET;
\t_text = .;
\t.head.text : {{ KEEP(*(.head.text)) }}
\t.text : {{ _stext = .; TEXT_TEXT SCHED_TEXT LOCK_TEXT KPROBES_TEXT ENTRY_TEXT IRQENTRY_TEXT SOFTIRQENTRY_TEXT _etext = .; }}
\tRO_DATA(PAGE_SIZE)
\tEXCEPTION_TABLE(16)
\t. = ALIGN(PAGE_SIZE);
\t__init_begin = .;
\tINIT_TEXT_SECTION(PAGE_SIZE)
\tINIT_DATA_SECTION(16)
\t__init_end = .;
\t_sdata = .;
\tRW_DATA(64, PAGE_SIZE, THREAD_SIZE)
\t_edata = .;
\tBSS_SECTION(PAGE_SIZE, PAGE_SIZE, 0)
\t_end = .;
\tSTABS_DEBUG
\tDWARF_DEBUG
\tDISCARDS
}}
"""


def emit_pic_c(mc: dict):
    """→ the goldfish PIC driver: wm_pic_init() makes a linear IRQ domain of 32 lines (irq_domain_add_linear), an irq_chip whose mask and unmask write the DISABLE and ENABLE registers (writel, little-endian), handle_level_irq; wm_pic_dispatch() reads IRQ_PENDING and calls generic_handle_domain_irq for each set bit, lowest first

    Errors and invariants: registers and lines only from the contract; modelled on arch/m68k/virt/ints.c (same device, big-endian there)
    Why a function of its own: a driver of its own because Linux's is MIPS-only (F-01)
    Traces: MRD SELF-05, WMS-03 | Design: DES-OS-LINUX-103
    Tested by: tests/os/test_virtio_boot.py::test_uart_interrupt_counted
    """
    from linux_kernel import _t
    CR = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."

    pic = mc["devices"]["pic"]
    if pic["model"] != "goldfish_pic":
        raise ValueError("%s: no Linux driver is generated for the interrupt controller model %r" % (mc["name"], pic["model"]))
    # Register offsets of the goldfish PIC (QEMU hw/intc/goldfish_pic.c, Linux arch/m68k/virt/ints.c). They belong to
    # the device model named by the contract, not to the machine, so they are stated here beside the model's name.
    kw = {"BASE": "0x%X" % pic["base"], "SIZE": "0x%X" % pic["size"], "INPUTS": pic["inputs"], "N": mc["name"]}
    return _t("""// SPDX-License-Identifier: GPL-2.0-only
/* """ + CR + """
 * The interrupt controller of the @N@ board: the goldfish PIC, @INPUTS@ level-sensitive inputs, one output on the
 * CPU's external interrupt. Modelled on arch/m68k/virt/ints.c (the same device, big-endian there, little-endian
 * here). Generated by gen/os/linux/kernel.py (emit_pic_c) from the machine contract. Do not edit.
 * Traces: MRD SELF-05, WMS-03 | Design: DES-OS-LINUX-103 */
#include <linux/bitops.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/irq.h>
#include <linux/irqdesc.h>
#include <linux/irqdomain.h>
#include <linux/kernel.h>

#define WM_PIC_BASE   @BASE@UL
#define WM_PIC_SIZE   @SIZE@UL
#define WM_PIC_INPUTS @INPUTS@U
#define WM_PIC_REG_IRQ_PENDING     0x04
#define WM_PIC_REG_IRQ_DISABLE_ALL 0x08
#define WM_PIC_REG_IRQ_DISABLE     0x0c
#define WM_PIC_REG_IRQ_ENABLE      0x10

static void __iomem *wm_pic_regs;
static struct irq_domain *wm_pic_domain;

static void wm_pic_mask(struct irq_data *d)
{
	writel(BIT(irqd_to_hwirq(d)), wm_pic_regs + WM_PIC_REG_IRQ_DISABLE);
}

static void wm_pic_unmask(struct irq_data *d)
{
	writel(BIT(irqd_to_hwirq(d)), wm_pic_regs + WM_PIC_REG_IRQ_ENABLE);
}

static struct irq_chip wm_pic_chip = {
	.name       = "wm-pic",
	.irq_mask   = wm_pic_mask,
	.irq_unmask = wm_pic_unmask,
};

static int wm_pic_map(struct irq_domain *d, unsigned int irq, irq_hw_number_t hw)
{
	irq_set_chip_and_handler(irq, &wm_pic_chip, handle_level_irq);
	return 0;
}

static const struct irq_domain_ops wm_pic_ops = {
	.map = wm_pic_map,
};

/* the Linux interrupt number of a controller input; 0 when the line does not exist or cannot be mapped */
unsigned int wm_pic_irq(unsigned int line)
{
	if (!wm_pic_domain || line >= WM_PIC_INPUTS)
		return 0;
	return irq_create_mapping(wm_pic_domain, line);
}

/* called from do_trap for the external interrupt, between irq_enter and irq_exit: every pending input, lowest first */
void wm_pic_dispatch(void)
{
	u32 pending = readl(wm_pic_regs + WM_PIC_REG_IRQ_PENDING);

	while (pending) {
		unsigned int line = __ffs(pending);

		pending &= pending - 1;
		generic_handle_domain_irq(wm_pic_domain, line);
	}
}

void __init wm_pic_init(void)
{
	wm_pic_regs = ioremap(WM_PIC_BASE, WM_PIC_SIZE);
	writel(0, wm_pic_regs + WM_PIC_REG_IRQ_DISABLE_ALL);
	wm_pic_domain = irq_domain_create_linear(NULL, WM_PIC_INPUTS, &wm_pic_ops, NULL);
	if (!wm_pic_domain)
		panic("wm-pic: no interrupt domain");
}
""", kw)


def emit_platform_c(mc: dict):
    """→ for each virtio slot, platform_device_register_simple ("virtio-mmio", k, res, 2) with a memory resource (base + k × stride, 0x200) and an IRQ resource (irq_create_mapping of its PIC line), as arch/m68k/virt/platform.c does

    Errors and invariants: none beyond the types.
    Why a function of its own: Linux's virtio-mmio driver is reused unchanged (AD-03)
    Traces: MRD SELF-05, D17 | Design: DES-OS-LINUX-106
    Tested by: tests/os/test_virtio_boot.py::test_root_on_virtio, tests/os/test_virtio_boot.py::test_ping_gateway
    """
    from linux_kernel import _t
    CR = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."

    vt = mc["devices"]["virtio"]
    kw = {"BASE": "0x%X" % vt["base"], "STRIDE": "0x%X" % vt["stride"], "SIZE": "0x%X" % vt["size"],
          "COUNT": vt["count"], "LINES": ", ".join(str(n) for n in vt["lines"]), "N": mc["name"]}
    return _t("""// SPDX-License-Identifier: GPL-2.0-only
/* """ + CR + """
 * The virtio-mmio slots of the @N@ board as platform devices, so that Linux's own virtio-mmio driver binds to them
 * unchanged. Modelled on arch/m68k/virt/platform.c. Generated by gen/os/linux/kernel.py (emit_platform_c) from the
 * machine contract. Do not edit.
 * Traces: MRD SELF-05, D17 | Design: DES-OS-LINUX-106 */
#include <linux/err.h>
#include <linux/init.h>
#include <linux/ioport.h>
#include <linux/kernel.h>
#include <linux/platform_device.h>

#define WM_VIRTIO_BASE   @BASE@UL
#define WM_VIRTIO_STRIDE @STRIDE@UL
#define WM_VIRTIO_SIZE   @SIZE@UL
#define WM_VIRTIO_COUNT  @COUNT@

extern unsigned int wm_pic_irq(unsigned int line);

/* the interrupt-controller input of each slot, in slot order */
static const unsigned int wm_virtio_line[WM_VIRTIO_COUNT] __initconst = { @LINES@ };

static int __init wm_platform_init(void)
{
	unsigned int k;

	for (k = 0; k < WM_VIRTIO_COUNT; k++) {
		unsigned int irq = wm_pic_irq(wm_virtio_line[k]);
		struct resource res[2] = {
			DEFINE_RES_MEM(WM_VIRTIO_BASE + k * WM_VIRTIO_STRIDE, WM_VIRTIO_SIZE),
			DEFINE_RES_IRQ(irq),
		};
		struct platform_device *pdev;

		if (!irq) {
			pr_err("wm: virtio slot %u: controller line %u has no interrupt\\n", k, wm_virtio_line[k]);
			return -ENXIO;
		}
		pdev = platform_device_register_simple("virtio-mmio", k, res, ARRAY_SIZE(res));
		if (IS_ERR(pdev))
			return PTR_ERR(pdev);
	}
	return 0;
}
arch_initcall(wm_platform_init);
""", kw)


def _swap(text: str, old: str, new: str, what: str) -> str:
    """Replace the one occurrence of `old` in a carried file text by `new`; refuse when the anchor is missing or
    repeated, so that a change of the carried text upstream of here cannot be lost silently.

    Traces: MRD WMS-03 | Design: DES-OS-LINUX-104, DES-OS-LINUX-105, DES-OS-LINUX-107, DES-OS-LINUX-108
    Tested by: tests/os/test_virtio_boot.py::test_external_cause_dispatched
    """
    if text.count(old) != 1:
        raise ValueError("%s: the anchor occurs %d times, expected once: %r" % (what, text.count(old), old[:60]))
    return text.replace(old, new)
