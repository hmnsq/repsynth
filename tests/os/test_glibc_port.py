# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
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
        for p in ("sysdeps/unix/sysv/linux/bwm/clone.S", "sysdeps/unix/sysv/linux/bwm/vfork.S", "sysdeps/bwm/nptl/pthreaddef.h",
                  "sysdeps/bwm/nptl/tcb-offsets.sym", "sysdeps/bwm/bits/link.h", "sysdeps/bwm/ldsodefs.h", "sysdeps/bwm/sfp-machine.h",
                  "sysdeps/unix/sysv/linux/bwm/c++-types.data"):
            self.assertIn(p, f)
        self.assertIn("li r8, SYS_ify (clone)", f["sysdeps/unix/sysv/linux/bwm/clone.S"])

    def test_lane_generates_arch_syscall(self):
        src = (ROOT / "lanes/wmlinux.py").read_text()
        self.assertIn("arch-syscall.h", src)
        self.assertIn('"-include", "asm/unistd.h"', src)


if __name__ == "__main__":
    unittest.main()
