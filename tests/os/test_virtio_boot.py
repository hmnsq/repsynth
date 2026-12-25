# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of DES-LANE-LINUX, DES-OS-LINUX, DES-WM-QEMU, written in phase 4 as skeletons that refuse, filled in phase 5, and run by the testers, never by the implementer (BUILD_PROTOCOL.md section 5).

Why this resolution: one test file per component module, as the design names it.
"""


def test_root_on_virtio():
    """Verifies: emit_board_memory | Design: DES-WM-QEMU-107 | MRD SELF-05, D17

    Behaviour checked: C-BOARD → the parts of hw/<m>/board.c: the UART's interrupt goes to PIC line 0 (serial_mm_init (…, qdev_get_gpio_in (pic, 0), …)); the CLINT drives CPU line 0; the PIC (qdev_new (TYPE_GOLDFISH_PIC), sysbus_mmio_map, sysbus_connect_irq (pic, 0, qdev_get_gpio_in (DEVICE (cpu), 1))); eight virtio-mmio slots (qdev_new (TYPE_VIRTIO_MMIO), force-legacy false, PIC lines 1 to 8)
    Command: python3 -m pytest tests/os/test_virtio_boot.py::test_root_on_virtio
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    raise NotImplementedError("DES-WM-QEMU-107: phase 4 test skeleton")


def test_uart_interrupt_counted():
    """Verifies: emit_pic_c | Design: DES-OS-LINUX-103 | MRD SELF-05, WMS-03

    Behaviour checked: → the goldfish PIC driver: wm_pic_init() makes a linear IRQ domain of 32 lines (irq_domain_add_linear), an irq_chip whose mask and unmask write the DISABLE and ENABLE registers (writel, little-endian), handle_level_irq; wm_pic_dispatch() reads IRQ_PENDING and calls generic_handle_domain_irq for each set bit, lowest first
    Command: python3 -m pytest tests/os/test_virtio_boot.py::test_uart_interrupt_counted
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    raise NotImplementedError("DES-OS-LINUX-103: phase 4 test skeleton")


def test_external_cause_dispatched():
    """Verifies: emit_traps_c | Design: DES-OS-LINUX-104 | MRD SELF-05

    Behaviour checked: cause 11 → wm_pic_dispatch() between irq_enter and irq_exit, as cause 7 calls the timer
    Command: python3 -m pytest tests/os/test_virtio_boot.py::test_external_cause_dispatched
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import copy
    import linux
    import pytest
    mc = contract.machine_contract("bwm")
    t = linux.kernel.emit_traps_c(mc)
    ext = mc["devices"]["pic"]["cause"]
    assert "#define WM_CAUSE_EXTERNAL %d\n" % ext in t
    i, j = t.index("irq_enter();"), t.index("irq_exit();")
    assert "wm_pic_dispatch();" in t[i:j] and "wm_timer_interrupt();" in t[i:j]
    assert t.index("set_irq_regs(regs)") < i and t.index("set_irq_regs(old_regs)") > j        # finding F-19
    assert "regs->epc += %d;" % mc["code"]["pc_step"] in t                                    # DES-OS-LINUX-110
    # the step follows the contract (a point of the width axis other than 4), and a coded stream is refused (F-23)
    five = copy.deepcopy(mc)
    five["code"]["pc_step"] = 5
    assert "regs->epc += 5;" in linux.kernel.emit_traps_c(five) and "regs->epc += 4;" not in linux.kernel.emit_traps_c(five)
    coded = copy.deepcopy(mc)
    coded["code"]["pc_step"] = None
    with pytest.raises(ValueError, match="F-23"):
        linux.kernel.emit_traps_c(coded)
    irq = linux.kernel.emit_irq_c(mc)
    assert "wm_pic_init();" in irq and "#define WM_IE_MEIE (1UL << %d)" % ext in irq
    pic = linux.kernel.emit_pic_c(mc)
    assert "#define WM_PIC_BASE   0x%XUL" % mc["devices"]["pic"]["base"] in pic and "generic_handle_domain_irq" in pic
    other = copy.deepcopy(mc)
    other["devices"]["pic"]["model"] = "another_pic"
    with pytest.raises(ValueError):
        linux.kernel.emit_pic_c(other)


def test_ping_gateway():
    """Verifies: emit_platform_c | Design: DES-OS-LINUX-106 | MRD SELF-05, D17

    Behaviour checked: → for each virtio slot, platform_device_register_simple ("virtio-mmio", k, res, 2) with a memory resource (base + k × stride, 0x200) and an IRQ resource (irq_create_mapping of its PIC line), as arch/m68k/virt/platform.c does
    Command: python3 -m pytest tests/os/test_virtio_boot.py::test_ping_gateway
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    raise NotImplementedError("DES-OS-LINUX-106: phase 4 test skeleton")


def test_kconfig_allows_virtio_mmio():
    """Verifies: emit_kconfig | Design: DES-OS-LINUX-108 | MRD SELF-05

    Behaviour checked: selects IRQ_DOMAIN; never NO_DMA or NO_IOMEM (F-02)
    Command: python3 -m pytest tests/os/test_virtio_boot.py::test_kconfig_allows_virtio_mmio
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import linux
    k = linux.arch.emit_kconfig(contract.machine_contract("bwm"))
    assert "\tselect IRQ_DOMAIN\n" in k and "NO_DMA" not in k and "NO_IOMEM" not in k


def test_defconfig_has_virtio():
    """Verifies: emit_defconfig | Design: DES-OS-LINUX-109 | MRD SELF-05

    Behaviour checked: today's options, plus NET, INET, PACKET, UNIX, NETDEVICES, VIRTIO_MMIO, VIRTIO_BLK, VIRTIO_NET, BLK_DEV, EXT4_FS
    Command: python3 -m pytest tests/os/test_virtio_boot.py::test_defconfig_has_virtio
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import linux
    mc = contract.machine_contract("bwm")
    d = linux.arch.emit_defconfig(mc).splitlines()
    for opt in ("NET", "INET", "PACKET", "UNIX", "NETDEVICES", "VIRTIO_MMIO", "VIRTIO_BLK", "VIRTIO_NET", "BLK_DEV", "EXT4_FS",
                "BLK_DEV_INITRD", "SERIAL_8250_CONSOLE"):
        assert "CONFIG_%s=y" % opt in d, opt
    assert "# CONFIG_NET is not set" not in d
    p = linux.kernel.emit_platform_c(mc)
    vt = mc["devices"]["virtio"]
    assert "#define WM_VIRTIO_COUNT  %d" % vt["count"] in p and "{ %s }" % ", ".join(map(str, vt["lines"])) in p
    assert "pic.o platform.o" in linux.kernel.emit_makefile(mc)
