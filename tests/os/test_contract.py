# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""G0 paired tests (written, not run). Run: python3 -m unittest tests/os/test_contract.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/os"))
import contract  # noqa: E402
import isa  # noqa: E402


class Contract(unittest.TestCase):
    def test_complete_for_both(self):
        for n in ("bwm", "twm"):
            mc = contract.machine_contract(n)
            self.assertEqual(contract.validate_contract(mc), [], n)
            self.assertEqual(mc["page"]["bytes"], 4096)
            self.assertEqual(mc["csrs"]["epc"], 0x341)

    def test_planted_missing_csr(self):
        mc = contract.machine_contract("bwm")
        del mc["csrs"]["tvec"]
        self.assertIn("csrs: missing tvec", contract.validate_contract(mc))

    def test_dialect(self):
        d = contract.asm_dialect(contract.machine_contract("twm"))
        self.assertEqual(d["load"].format(rd=1, off=8, base=14), "ld r1, 8(r14)")
        self.assertEqual(d["ret"], "jalr r0, 0(r15)")


class ElfMachine(unittest.TestCase):
    """The ELF machine number agrees across binutils, Linux and glibc (found by configuring glibc 2.41)."""
    def test_same_number_everywhere(self):
        sys.path.insert(0, str(ROOT / "gen/isb/binutils"))
        import gen_binutils
        for n in ("bwm", "twm"):
            mc = contract.machine_contract(n)
            self.assertEqual(mc["elf_machine"], gen_binutils.EM_BASE + sorted(isa.instances()).index(n))
            sys.path.insert(0, str(ROOT / "gen/os"))
            import ports
            self.assertIn(f"#define EM_{n.upper()} 0x{mc['elf_machine']:04X}", ports.linux_arch(mc)[f"arch/{n}/include/asm/elf.h"])


if __name__ == "__main__":
    unittest.main(verbosity=2)


def test_devices_from_board_map():
    """Verifies: machine_contract | Design: DES-OS-CONTRACT-101 | MRD WMS-04, SELF-05

    Behaviour checked: adds devices.pic (base, inputs, the CPU line) and devices.virtio (base, stride, size, count, PIC lines), taken from priv.board_map (DES-WM-SPEC-102)
    Command: python3 -m pytest tests/os/test_contract.py::test_devices_from_board_map
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import priv
    for m in ("bwm", "twm"):
        mc, b = contract.machine_contract(m), priv.board_map(m)
        dv = mc["devices"]
        assert (dv["pic"]["base"], dv["pic"]["inputs"], dv["pic"]["cpu_line"]) == (b["pic"]["base"], b["pic"]["inputs"], b["pic"]["cpu_line"])
        assert dv["pic"]["cause"] == mc["interrupts"]["external"] and dv["uart_line"] == b["uart"]["line"]
        assert [dv["virtio"]["base"] + i * dv["virtio"]["stride"] for i in range(dv["virtio"]["count"])] == [s["base"] for s in b["virtio"]]
        assert dv["virtio"]["lines"] == [s["line"] for s in b["virtio"]]
        assert (mc["boot"]["ram_low_max"], mc["boot"]["ram_high_base"]) == (b["ram"]["low_max"], b["ram"]["high_base"])
        assert (mc["code"]["insn_bytes"], mc["code"]["pc_step"], mc["code"]["pc_unit"]) == (4, 4, "byte")   # DES-OS-CONTRACT-104
        assert contract.validate_contract(mc) == []


def test_validate_refuses_missing_pic():
    """Verifies: validate_contract | Design: DES-OS-CONTRACT-102 | MRD WMS-04

    Behaviour checked: also checks that the device entries exist and agree with C-BOARD
    Command: python3 -m pytest tests/os/test_contract.py::test_validate_refuses_missing_pic
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    import copy
    mc = contract.machine_contract("bwm")
    gone = copy.deepcopy(mc)
    del gone["devices"]["pic"]
    assert "devices: missing pic" in contract.validate_contract(gone)
    moved = copy.deepcopy(mc)
    moved["devices"]["pic"]["base"] += 0x1000
    assert "devices: pic differs from C-BOARD" in contract.validate_contract(moved)
    twice = copy.deepcopy(mc)
    twice["devices"]["virtio"]["lines"][0] = twice["devices"]["uart_line"]
    assert any("virtio differs" in p or "used twice" in p for p in contract.validate_contract(twice))


def test_contract_unchanged_for_carried_instances():
    """Verifies: machine_contract | Design: DES-DATA-204 | MRD WMS-04

    Behaviour checked: with regs and syscall taken from C-DATA, the contracts of bwm and twm equal today's key for key (the keys added by DES-OS-CONTRACT-101 and 104 included)
    """
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "os"), str(root / "gen" / "isb")]
    import contract
    for n in ("bwm", "twm"):
        mc = contract.machine_contract(n)
        # the two entries that C-DATA now supplies equal the constants the contract held before
        assert mc["regs"] == contract.ABI
        assert mc["syscall"] == {"instruction": "ecall", "number_reg": 8, "arg_regs": [1, 2, 3, 4, 5, 6], "ret_reg": 1}
        assert (mc["data"]["word_bytes"], mc["data"]["memory_word_bits"], mc["data"]["abi"]) == (8, 64, "wm16")
        # every key the contract had before is still there, and the additions are exactly the designed ones
        assert set(mc) == set(contract.REQUIRED) | {"instructions", "elf_machine", "code", "data"}
        assert contract.validate_contract(mc) == []
