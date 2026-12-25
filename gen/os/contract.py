# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""G0 machine contract (docs/DESIGNS_OPEN_ITEMS.md): one dict per word machine, from the family specification and the
RC2 privileged extension, read by every OS port generator (gen/os/ports.py). Nothing here is guessed: every value is
read from gen/isb/isa.py (family and instance) or gen/isb/priv.py (RC2 draft); the ABI is the one fixed in
gen/isb/gcc/gen_gcc_port.py.

Paired tests: tests/os/test_contract.py (written, not run in this round)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402
import priv  # noqa: E402

REQUIRED = ("name", "word_bits", "regs", "csrs", "trap_causes", "interrupts", "page", "devices", "boot", "syscall")
# Boot information block written by the board (gen/isb/priv_qemu_target.py) and read by the kernel (ports.linux_arch):
# magic, RAM size, initrd start, initrd size, command line (256 bytes). It sits 4 KiB below 16 MiB, inside the
# family's minimum RAM, so a kernel image must stay below that address.
ELF_EM_BASE = 0x5700   # equal to gen_binutils.EM_BASE (tests/os/test_contract.py)
BOOTINFO_OFFSET = 0xFFF000
BOOTINFO_MAGIC = 0x31304F4F42574D57   # "WMBOOT01" read little endian
ABI = {"count": 16, "zero": 0, "sp": 14, "ra": 15, "args": [1, 2, 3, 4, 5, 6], "ret": 1, "callee_saved": [12, 13]}


def machine_contract(name: str) -> dict:
    """MC for a word machine: regs, csrs, traps, interrupts, page, devices, boot, syscall.

    Traces: MRD WMS-04, SELF-05 | Design: DES-OS-CONTRACT-001, DES-OS-CONTRACT-101
    Tested by: tests/isb/test_d006.py::test_li_never_reloc32, tests/isb/test_dynlink.py::test_backend_hooks_in_elf64_only, tests/isb/test_xv6_kernel_c.py::test_timer_addresses_equal_contract
    """
    m = priv.derive_priv(name)
    p = m["priv"]
    mm = m["memory_map"]
    # DES-OS-CONTRACT-101: the interrupt controller, the virtio slots and the RAM banks come from C-BOARD
    # (priv.board_map), the one producer of device addresses; nothing is copied by hand.
    b = priv.board_map(name)
    vt = b["virtio"]
    strides = {y["base"] - x["base"] for x, y in zip(vt, vt[1:])}
    if len(strides) > 1 or len({s["size"] for s in vt}) > 1:
        raise priv.PrivError(f"{name}: the virtio slots are not evenly spaced or not of one size")
    return {
        "name": name,
        "word_bits": m["register_bits"],
        # C-DATA (AD-19, DES-DATA-204): the roles and the system call are the declared convention's, the widths the
        # data model's; ABI above is kept only as the carried reference that the paired test compares with
        "regs": dict(m["data"]["registers"]),
        "data": {k: m["data"][k] for k in ("register_bits", "memory_word_bits", "word_bytes", "byte_order", "address_bits",
                                           "addressable_bits", "accesses", "abi")},
        "csrs": {c["name"]: c["number"] for c in p["csrs"]},
        "trap_causes": dict(p["traps"]["exceptions"]),
        "interrupts": dict(p["traps"]["interrupts"]),
        "page": {"bytes": p["paging"]["page_bytes"], "levels": p["paging"]["levels"], "va_bits": p["paging"]["va_bits"],
                 "pte": dict(p["paging"]["pte"]), "satp_mode": p["paging"]["mode_value"]},
        "devices": {"uart": mm["uart"]["base"], "finisher": mm["exit"]["base"], "clint": p["devices"]["clint"]["base"],
                    "mtimecmp": p["devices"]["clint"]["base"] + p["devices"]["clint"]["mtimecmp"],
                    "mtime": p["devices"]["clint"]["base"] + p["devices"]["clint"]["mtime"],
                    "uart_line": b["uart"]["line"],
                    "pic": {"model": b["pic"]["model"], "base": b["pic"]["base"], "size": b["pic"]["size"],
                            "inputs": b["pic"]["inputs"], "cpu_line": b["pic"]["cpu_line"],
                            "cause": p["traps"]["interrupts"]["external"]},
                    "virtio": {"base": vt[0]["base"] if vt else 0, "stride": strides.pop() if strides else 0,
                               "size": vt[0]["size"] if vt else 0, "count": len(vt),
                               "lines": [s["line"] for s in vt]}},
        "boot": {"reset_pc": 0, "ram_base": mm["ram"]["base"], "ram_size": mm["ram"]["size"],
                 "ram_low_max": b["ram"]["low_max"], "ram_high_base": b["ram"]["high_base"],
                 "bootinfo": mm["ram"]["base"] + BOOTINFO_OFFSET, "bootinfo_magic": BOOTINFO_MAGIC},
        "syscall": dict(m["data"]["syscall"]),
        "instructions": {i["name"]: i["syntax"] for i in m["instructions"]},
        # C-ENCODING (AD-15): what an operating system needs of the instruction encoding, derived, never written here
        "code": {k: m["code"][k] for k in ("class", "id", "insn_bits", "insn_bytes", "byte_order", "pc_unit", "pc_step",
                                           "insn_align", "branch_scale")},
        # ELF e_machine: the number gen/isb/binutils/gen_binutils.py writes (EM_BASE + index among the sorted instances);
        # Linux (elf_check_arch) and glibc (elf.h) use the same value
        "elf_machine": ELF_EM_BASE + (sorted(isa.instances()) + [x for x in sorted(isa.param_instances()) if x not in isa.instances()]).index(name),
    }


def validate_contract(mc: dict) -> list:
    """Missing or inconsistent fields, as messages; empty when the contract is complete.

    Traces: MRD WMS-04, SELF-05 | Design: DES-OS-CONTRACT-002, DES-OS-CONTRACT-102
    Tested by: tests/os/test_contract.py::test_complete_for_both
    """
    out = [f"missing {k}" for k in REQUIRED if k not in mc]
    if out:
        return out
    for k in ("status", "tvec", "epc", "cause", "satp"):
        if k not in mc["csrs"]:
            out.append(f"csrs: missing {k}")
    if len(set(mc["csrs"].values())) != len(mc["csrs"]):
        out.append("csrs: duplicate numbers")
    r = mc["regs"]
    if r["sp"] in r["args"] or r["ra"] in r["args"] or r["zero"] in r["args"]:
        out.append("regs: sp, ra or zero overlaps an argument register")
    if mc["page"]["bytes"] & (mc["page"]["bytes"] - 1):
        out.append("page: size not a power of two")
    for ins in ("ld", "st", "jal", "jalr", "csrrw", "csrrs", "ecall", "mret"):
        if ins not in mc["instructions"]:
            out.append(f"instructions: missing {ins}")
    # DES-OS-CONTRACT-102: the device entries exist and agree with C-BOARD
    dv = mc["devices"]
    for k in ("pic", "virtio", "uart_line"):
        if k not in dv:
            out.append(f"devices: missing {k}")
    if out:
        return out
    b = priv.board_map(mc["name"])
    if (dv["pic"]["base"], dv["pic"]["inputs"], dv["pic"]["cpu_line"]) != (b["pic"]["base"], b["pic"]["inputs"], b["pic"]["cpu_line"]):
        out.append("devices: pic differs from C-BOARD")
    if dv["pic"].get("cause") != mc["interrupts"].get("external"):
        out.append("devices: pic cause is not the external interrupt's")
    if dv["uart_line"] != b["uart"]["line"]:
        out.append("devices: uart_line differs from C-BOARD")
    slots = [(dv["virtio"]["base"] + i * dv["virtio"]["stride"], dv["virtio"]["size"], line)
             for i, line in enumerate(dv["virtio"]["lines"])]
    if dv["virtio"]["count"] != len(slots) or slots != [(s["base"], s["size"], s["line"]) for s in b["virtio"]]:
        out.append("devices: virtio differs from C-BOARD")
    lines = [dv["uart_line"], *dv["virtio"]["lines"]]
    if len(set(lines)) != len(lines) or any(not 0 <= n < dv["pic"]["inputs"] for n in lines):
        out.append("devices: a PIC line is used twice or lies outside the controller's inputs")
    return out


def asm_dialect(mc: dict) -> dict:
    """Mnemonic templates for the machine, filled with str.format(**fields).

    Traces: MRD WMS-04, SELF-05 | Design: DES-OS-CONTRACT-003
    Tested by: tests/os/test_contract.py::test_complete_for_both
    """
    return {
        "load": "ld r{rd}, {off}(r{base})",
        "store": "st r{rs}, {off}(r{base})",
        "move": "add r{rd}, r{rs}, r0",
        "li": "li r{rd}, {imm}",
        "call": f"jal r{mc['regs']['ra']}, {{target}}",
        "ret": f"jalr r0, 0(r{mc['regs']['ra']})",
        "csr_read": "csrrs r{rd}, r0, {csr}",
        "csr_write": "csrrw r0, r{rs}, {csr}",
        "trap_return": "mret",
        "syscall": "ecall",
    }
