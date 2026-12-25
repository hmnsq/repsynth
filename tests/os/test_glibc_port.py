# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Gap 4 paired tests (written, not run): text checks; the real test is a static hello on qemu-system-<m> with the
Linux of gen/os/ports.py (docs/release-0.3.3/CODEX_TASKS.md C5). Run: python3 -m unittest tests/os/test_glibc_port.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/os"))
import contract  # noqa: E402
import glibc_port  # noqa: E402


class GlibcPort(unittest.TestCase):
    def setUp(self):
        self.f = {n: glibc_port.glibc_port(contract.machine_contract(n)) for n in ("bwm", "twm")}

    def test_directories(self):
        for n, f in self.f.items():
            for p in (f"sysdeps/{n}/start.S", f"sysdeps/{n}/setjmp.S", f"sysdeps/{n}/__longjmp.S", f"sysdeps/{n}/tls.h",
                      f"sysdeps/{n}/bits/endianness.h", f"sysdeps/unix/sysv/linux/{n}/sysdep.h", f"sysdeps/unix/sysv/linux/{n}/syscall.S"):
                self.assertIn(p, f)

    def test_syscall_convention(self):
        h = self.f["bwm"]["sysdeps/unix/sysv/linux/bwm/sysdep.h"]
        self.assertIn('register long r8 asm ("r8") = nr;', h)
        self.assertIn('__asm__ volatile ("ecall"', h)
        self.assertIn("bge r1, r0, 1f", h)

    def test_jmpbuf_matches_callee_frame(self):
        f = self.f["bwm"]
        self.assertIn("typedef long int __jmp_buf[4];", f["sysdeps/bwm/bits/setjmp.h"])
        for k, r in enumerate((15, 14, 12, 13)):
            self.assertIn(f"st r{r}, {8 * k}(r1)", f["sysdeps/bwm/setjmp.S"])

    def test_notices(self):
        for f in self.f.values():
            for p, t in f.items():
                if p.endswith((".h", ".S", ".c")) or p.endswith("configure"):
                    self.assertIn("SPDX-License-Identifier", t, p)


class GlibcMore(unittest.TestCase):
    def test_more_files(self):
        f = glibc_port.glibc_port(contract.machine_contract("bwm"))
        for p in ("sysdeps/unix/sysv/linux/bwm/clone.S", "sysdeps/unix/sysv/linux/bwm/vfork.S", "sysdeps/bwm/pthreaddef.h",
                  "sysdeps/bwm/tcb-offsets.sym", "sysdeps/bwm/bits/link.h", "sysdeps/bwm/ldsodefs.h", "sysdeps/bwm/sfp-machine.h",
                  "sysdeps/unix/sysv/linux/bwm/c++-types.data"):
            self.assertIn(p, f)
        self.assertIn("li r8, SYS_ify (clone)", f["sysdeps/unix/sysv/linux/bwm/clone.S"])

    def test_lane_generates_arch_syscall(self):
        src = (ROOT / "lanes/wmlinux.py").read_text()
        self.assertIn("arch-syscall.h", src)
        self.assertIn('"-include", "asm/unistd.h"', src)


if __name__ == "__main__":
    unittest.main()


def test_split_is_byte_identical():
    """Verifies: (the element) | Design: DES-OS-GLIBC-101 | MRD WMS-02

    Behaviour checked: → the same files
    Command: python3 -m pytest tests/os/test_glibc_port.py::test_split_is_byte_identical
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import glibc_port
    for m in ("bwm", "twm"):
        mc = contract.machine_contract(m)
        new, old = glibc_port.glibc_port(mc), glibc_port._glibc_port_0_3_3(mc)
        assert list(sorted(new)) == list(sorted(old)) and len(new) == 41
        assert [k for k in new if new[k] != old[k]] == []


def test_atomic_machine_uses_cas():
    """Verifies: emit_atomic_machine_h | Design: DES-OS-GLIBC-102 | MRD WMS-02

    Behaviour checked: the atomic-machine.h built on cas agrees with the GCC port's atomics (DES-WM-GCC-103)
    Command: python3 -m pytest tests/os/test_glibc_port.py::test_atomic_machine_uses_cas
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for p in (root / "gen/os", root / "gen/isb", root / "gen/isb/gcc"):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    import contract
    import glibc_port
    import gen_gcc_port
    import isa

    for m in ("bwm", "twm"):
        mc = contract.machine_contract(m)
        hdr = glibc_port.emit_atomic_machine_h(mc)
        port_files = glibc_port.glibc_port(mc)
        assert port_files[f"sysdeps/{m}/atomic-machine.h"] == hdr

        assert "SPDX-License-Identifier: LGPL-2.1-or-later" in hdr
        assert "#define __HAVE_64B_ATOMICS 1" in hdr
        assert "#define USE_ATOMIC_COMPILER_BUILTINS 1" in hdr
        assert "#define ATOMIC_EXCHANGE_USES_CAS 1" in hdr

        # Cross-check agreement with the GCC port's CAS-based atomic expanders (DES-WM-GCC-103).
        md = gen_gcc_port.md_atomics(isa.derive(m))
        assert '(define_insn "cas_internal"' in md
        assert '"cas\t%0, %1, %2"' in md
        assert '(define_expand "atomic_compare_and_swapdi"' in md
        assert "(define_mode_iterator SUBW [QI HI SI])" in md
        assert '(define_expand "atomic_compare_and_swap<mode>"' in md
        assert '(define_expand "mem_thread_fence"' in md
