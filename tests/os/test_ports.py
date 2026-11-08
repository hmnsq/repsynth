# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""G5 paired tests (written, not run): text checks per generated file; builds of each kernel are round-4 tasks.
Run: python3 -m unittest tests/os/test_ports.py -v"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/os"))
import contract  # noqa: E402
import ports  # noqa: E402

MACHINES = ("bwm", "twm")
GENS = {"xv6": ports.xv6_port, "linux": ports.linux_arch, "netbsd": lambda mc: ports.bsd_md(mc, "netbsd"),
        "zephyr": ports.zephyr_arch, "freertos": ports.freertos_port, "boot": ports.boot_stage}


class Ports(unittest.TestCase):
    def setUp(self):
        self.mcs = {n: contract.machine_contract(n) for n in MACHINES}

    def test_every_file_has_notice_and_spdx(self):
        for n, mc in self.mcs.items():
            for k, g in GENS.items():
                for path, text in g(mc).items():
                    self.assertIn("© 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.", text, f"{k} {path}")
                    self.assertIn("SPDX-License-Identifier:", text, f"{k} {path}")
                    self.assertNotIn("—", text, f"{k} {path}")   # no em dashes

    def test_context_switch_saves_callee_frame(self):
        mc = self.mcs["bwm"]
        t = ports.asm_context_switch(mc, "sw")
        for k, r in enumerate(ports.callee_frame(mc)):
            self.assertIn(f"st r{r}, {8 * k}(r1)", t)
            self.assertIn(f"ld r{r}, {8 * k}(r2)", t)
        self.assertTrue(t.rstrip().endswith("jalr r0, 0(r15)"))

    def test_trap_entry_saves_all_but_sp_and_mrets(self):
        t = ports.asm_trap_entry(self.mcs["bwm"], "v", "h")
        stores = re.findall(r"st r(\d+), -\d+\(r14\)", t)
        self.assertEqual(sorted(map(int, stores)), [i for i in range(1, 16) if i != 14])
        self.assertTrue(t.rstrip().endswith("mret"))

    def test_xv6_files(self):
        f = ports.xv6_port(self.mcs["twm"])
        self.assertEqual(set(f), {"kernel/riscv.h", "kernel/entry.S", "kernel/swtch.S", "kernel/kernelvec.S", "kernel/trampoline.S"})
        self.assertIn("MAKE_SATP", f["kernel/riscv.h"])
        tr = f["kernel/trampoline.S"]
        self.assertLess(tr.index("csrrw r0, r11, 0x340"), tr.index("ld r11, 120(r1)"))   # a0 parked in scratch before r11 is restored

    def test_linux_files_named_in_design(self):
        f = ports.linux_arch(self.mcs["bwm"])
        for p in ("Kconfig", "Makefile", "kernel/head.S", "kernel/entry.S", "kernel/traps.c", "kernel/time.c",
                  "kernel/setup.c", "kernel/process.c", "kernel/signal.c", "kernel/syscall_table.c", "mm/init.c",
                  "mm/fault.c", "include/asm/ptrace.h", "include/asm/processor.h", "include/asm/pgtable.h",
                  "include/asm/csr.h", "include/asm/unistd.h", "include/asm/thread_info.h", "include/asm/switch_to.h"):
            self.assertIn(f"arch/bwm/{p}", f)
        self.assertIn("regs->r8", f["arch/bwm/kernel/traps.c"])
        self.assertIn("bne r14, r0, 1f", f["arch/bwm/kernel/entry.S"])

    def test_bsd_unknown_flavour(self):
        with self.assertRaises(ValueError):
            ports.bsd_md(self.mcs["bwm"], "freebsd")

    def test_rtos_entry_points(self):
        z = ports.zephyr_arch(self.mcs["bwm"])
        self.assertIn("void arch_new_thread(", z["arch/bwm/core/thread.c"])
        fr = ports.freertos_port(self.mcs["bwm"])
        for s in ("pxPortInitialiseStack", "xPortStartScheduler", "vPortEndScheduler"):
            self.assertIn(s, fr["portable/GCC/bwm/port.c"])

    def test_boot_stage_addresses(self):
        mc = self.mcs["bwm"]
        f = ports.boot_stage(mc)
        self.assertIn(f"0x{mc['devices']['uart']:08X}UL", f["firmware/fw.h"])
        self.assertIn("fw_load_and_run", f["firmware/loader.c"])


class LinuxArchExtra(unittest.TestCase):
    """Gap 3 (written, not run): files a kernel build requires beyond the design list."""
    def test_required_files(self):
        f = ports.linux_arch(contract.machine_contract("bwm"))
        for p in ("kernel/vmlinux.lds.S", "kernel/asm-offsets.c", "include/asm/page.h", "include/asm/elf.h",
                  "include/asm/irqflags.h", "include/asm/uaccess.h", "include/asm/Kbuild", "include/uapi/asm/unistd.h",
                  "include/uapi/asm/byteorder.h", "include/uapi/asm/bitsperlong.h"):
            self.assertIn(f"arch/bwm/{p}", f)
        self.assertIn("extra-y := vmlinux.lds", f["arch/bwm/kernel/Makefile"])
        self.assertIn("#define PAGE_SHIFT 12", f["arch/bwm/include/asm/page.h"])
        setup = f["arch/bwm/kernel/setup.c"]
        self.assertIn("__va(0xFFF000UL)", setup)
        self.assertIn("initrd_start = (unsigned long) __va(bi->initrd_start);", setup)


if __name__ == "__main__":
    unittest.main()
