# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the emitters of the user-visible headers of include/uapi/asm/ for the Linux architecture port of a word machine (ARC-OS-LINUX).

What goes in it, and what must not: one function per generated file, each returning that file's text from the machine contract; no file is written here, and no file has a second producer (finding F-07).

Why this resolution: the port's files are grouped by the directory they live in, so a reader finds a file's producer by its path; inside a group, one function per file (rule A.2).
Architecture and design: ARC-OS-LINUX; DES-OS-LINUX-101 to DES-OS-LINUX-109.
"""
from __future__ import annotations


def emit_asm_kbuild(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0-only", "uapi headers from asm-generic.", "make") + "generic-y += ucontext.h\n"


def emit_asm_bitsperlong_h(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    n = mc["name"]
    N = n.upper()
    return _hdr("GPL-2.0 WITH Linux-syscall-note", "64-bit long.") + \
            f"#ifndef _UAPI_ASM_{N}_BITSPERLONG_H\n#define _UAPI_ASM_{N}_BITSPERLONG_H\n#define __BITS_PER_LONG 64\n#include <asm-generic/bitsperlong.h>\n#endif\n"


def emit_asm_byteorder_h(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    n = mc["name"]
    N = n.upper()
    return _hdr("GPL-2.0 WITH Linux-syscall-note", "little endian.") + \
            f"#ifndef _UAPI_ASM_{N}_BYTEORDER_H\n#define _UAPI_ASM_{N}_BYTEORDER_H\n#include <linux/byteorder/little_endian.h>\n#endif\n"


def emit_asm_ptrace_h(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    n = mc["name"]
    N = n.upper()
    r = mc["regs"]
    return _hdr("GPL-2.0 WITH Linux-syscall-note", "user_regs_struct.") + \
            f"#ifndef _UAPI_ASM_{N}_PTRACE_H\n#define _UAPI_ASM_{N}_PTRACE_H\nstruct user_regs_struct {{\n" + \
            "".join(f"\tunsigned long r{i};\n" for i in range(1, r["count"])) + "\tunsigned long pc;\n};\n#endif\n"


def emit_asm_sigcontext_h(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    n = mc["name"]
    N = n.upper()
    return _hdr("GPL-2.0 WITH Linux-syscall-note", "sigcontext.") + \
            f"#ifndef _UAPI_ASM_{N}_SIGCONTEXT_H\n#define _UAPI_ASM_{N}_SIGCONTEXT_H\n#include <asm/ptrace.h>\nstruct sigcontext {{ struct user_regs_struct sc_regs; }};\n#endif\n"


def emit_asm_signal_h(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from linux_kernel import _c
    mc["name"]
    return _c("signals: the generic layout with sa_restorer (the return path goes through rt_sigreturn).").replace(
            "GPL-2.0-only", "GPL-2.0 WITH Linux-syscall-note") + """#ifndef _UAPI_ASM_WM_SIGNAL_H
#define _UAPI_ASM_WM_SIGNAL_H
#define SA_RESTORER 0x04000000
#include <asm-generic/signal.h>
#endif
"""


def emit_asm_unistd_h(mc: dict):
    """→ one file each

    Errors and invariants: each carries its licence (GPL-2.0-only, uapi with Linux-syscall-note), the author's copyright line and the trace tags of A.3
    Why a function of its own: A.2
    Traces: MRD WMS-03, GEN-04 | Design: DES-OS-LINUX-102
    Tested by: tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    """
    from ports import _hdr
    mc["name"]
    return _hdr("GPL-2.0 WITH Linux-syscall-note", "generic system-call numbers.") + \
            "#define __ARCH_WANT_SYS_CLONE\n#define __ARCH_WANT_NEW_STAT\n#define __ARCH_WANT_SET_GET_RLIMIT\n#include <asm-generic/unistd.h>\n"


