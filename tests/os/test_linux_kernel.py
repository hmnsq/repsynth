# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Linux arch part 2 (gen/os/linux_kernel.py), written, not run. The build is the laptop step
`python3 lanes/wmlinux.py bwm --step kernel`. Run: python3 -m unittest tests/os/test_linux_kernel.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/os"))
import contract  # noqa: E402
import ports  # noqa: E402
import linux_kernel  # noqa: E402


class LinuxKernel(unittest.TestCase):
    def setUp(self):
        self.mc = contract.machine_contract("bwm")
        self.f = ports.linux_arch(self.mc)

    def test_page_offset(self):
        self.assertEqual(linux_kernel.page_offset(self.mc), 0xffffffc000000000)
        self.assertIn("default 0xffffffc000000000", self.f["arch/bwm/Kconfig"])

    def test_head_maps_and_jumps_high(self):
        h = self.f["arch/bwm/kernel/head.S"]
        for s in ("la r10, 0x4000000000", "csrrw r0, r6, 0x180", "la r12, 2f", "jal r15, start_kernel", "early_pg_dir:"):
            self.assertIn(s, h)

    def test_required_files_present(self):
        for p in ("kernel/switch.S", "kernel/irq.c", "kernel/reset.c", "kernel/ptrace.c", "kernel/serial.c", "include/asm/io.h",
                  "include/asm/mmu_context.h", "include/asm/pgtable.h", "mm/init.c"):
            self.assertIn(f"arch/bwm/{p}", self.f)
        mk = self.f["arch/bwm/kernel/Makefile"]
        for o in ("switch.o", "irq.o", "reset.o", "ptrace.o", "serial.o"):
            self.assertIn(o, mk)

    def test_entry_has_no_duplicate_symbols(self):
        e = self.f["arch/bwm/kernel/entry.S"]
        self.assertNotIn("ret_from_fork:", e)
        self.assertNotIn("__switch_to:", e)
        self.assertIn("ret_from_fork:", self.f["arch/bwm/kernel/switch.S"])

    def test_pgtable_helpers(self):
        p = self.f["arch/bwm/include/asm/pgtable.h"]
        for s in ("pte_present", "pte_mkwrite_novma", "pmd_page_vaddr", "pud_pgtable", "update_mmu_cache_range", "__swp_entry"):
            self.assertIn(s, p)

    def test_exit_to_user_and_kernel_threads(self):
        t = self.f["arch/bwm/kernel/traps.c"]
        self.assertIn("void wm_exit_to_user(struct pt_regs *regs)", t)
        self.assertIn("irq_enter();", t)
        self.assertIn("p->thread.r12 = (unsigned long) args->fn;", self.f["arch/bwm/kernel/process.c"])


if __name__ == "__main__":
    unittest.main()
