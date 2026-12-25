# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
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


def test_one_producer_per_file():
    """Verifies: (the element) | Design: DES-OS-LINUX-101 | MRD WMS-03

    Behaviour checked: the contract → every file of arch/<m>/, each from exactly one function
    Command: python3 -m pytest tests/os/test_linux_kernel.py::test_one_producer_per_file
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import linux
    import ports
    for m in ("bwm", "twm"):
        mc = contract.machine_contract(m)
        new = linux.arch_files(mc)
        assert len(new) == len(linux.PRODUCERS) and all(isinstance(v, str) and v for v in new.values())
        # every file the carried composition wrote has a producer, and the three new files are the only additions
        carried = {k[len("arch/%s/" % m):] for k in ports.linux_arch(mc)}
        assert set(linux.PRODUCERS) - carried == {"kernel/pic.c", "kernel/platform.c", "configs/defconfig"}
        assert carried <= set(linux.PRODUCERS)
    assert len({fn for fn in linux.PRODUCERS.values()}) == len(linux.PRODUCERS)   # no function writes two files


def test_unchanged_files_identical():
    """Verifies: (the element) | Design: DES-OS-LINUX-101 | MRD WMS-03

    Behaviour checked: the contract → every file of arch/<m>/, each from exactly one function
    Command: python3 -m pytest tests/os/test_linux_kernel.py::test_unchanged_files_identical
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import linux
    import ports
    changed = {"kernel/traps.c", "kernel/irq.c", "kernel/serial.c", "kernel/Makefile", "Kconfig", "kernel/pic.c",
               "kernel/platform.c", "configs/defconfig"}   # DES-OS-LINUX-103 to 110
    for m in ("bwm", "twm"):
        mc = contract.machine_contract(m)
        old, new, a = ports.linux_arch(mc), linux.arch_files(mc), "arch/%s/" % m
        assert {k[len(a):] for k in new if old.get(k) != new[k]} == changed


def test_each_emitter_has_tags():
    """Verifies: (the element) | Design: DES-OS-LINUX-102 | MRD WMS-03, GEN-04

    Behaviour checked: → one file each
    Command: python3 -m pytest tests/os/test_linux_kernel.py::test_each_emitter_has_tags
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import linux
    for path, fn in linux.PRODUCERS.items():
        doc = fn.__doc__ or ""
        assert "Traces: MRD" in doc and "Design: DES-OS-LINUX-" in doc and "Tested by:" in doc, path
    mc = contract.machine_contract("bwm")
    for path, text in linux.arch_files(mc).items():
        assert "Abhishek Choudhary" in text.split("\n", 4)[0] + text.split("\n", 4)[1], path
        assert "SPDX-License-Identifier: GPL-2.0" in text[:400], path
        if "/include/uapi/" in path and path.endswith(".h"):
            assert "Linux-syscall-note" in text[:400], path
