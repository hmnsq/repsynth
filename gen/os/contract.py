# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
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
    """MC for a word machine: regs, csrs, traps, interrupts, page, devices, boot, syscall."""
    m = priv.derive_priv(name)
    p = m["priv"]
    mm = m["memory_map"]
    return {
        "name": name,
        "word_bits": m["register_bits"],
        "regs": dict(ABI),
        "csrs": {c["name"]: c["number"] for c in p["csrs"]},
        "trap_causes": dict(p["traps"]["exceptions"]),
        "interrupts": dict(p["traps"]["interrupts"]),
        "page": {"bytes": p["paging"]["page_bytes"], "levels": p["paging"]["levels"], "va_bits": p["paging"]["va_bits"],
                 "pte": dict(p["paging"]["pte"]), "satp_mode": p["paging"]["mode_value"]},
        "devices": {"uart": mm["uart"]["base"], "finisher": mm["exit"]["base"], "clint": p["devices"]["clint"]["base"],
                    "mtimecmp": p["devices"]["clint"]["base"] + p["devices"]["clint"]["mtimecmp"],
                    "mtime": p["devices"]["clint"]["base"] + p["devices"]["clint"]["mtime"]},
        "boot": {"reset_pc": 0, "ram_base": mm["ram"]["base"], "ram_size": mm["ram"]["size"],
                 "bootinfo": mm["ram"]["base"] + BOOTINFO_OFFSET, "bootinfo_magic": BOOTINFO_MAGIC},
        "syscall": {"instruction": "ecall", "number_reg": 8, "arg_regs": [1, 2, 3, 4, 5, 6], "ret_reg": 1},
        "instructions": {i["name"]: i["syntax"] for i in m["instructions"]},
        # ELF e_machine: the number gen/isb/binutils/gen_binutils.py writes (EM_BASE + index among the sorted instances);
        # Linux (elf_check_arch) and glibc (elf.h) use the same value
        "elf_machine": ELF_EM_BASE + sorted(isa.instances()).index(name),
    }


def validate_contract(mc: dict) -> list:
    """Missing or inconsistent fields, as messages; empty when the contract is complete."""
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
    return out


def asm_dialect(mc: dict) -> dict:
    """Mnemonic templates for the machine, filled with str.format(**fields)."""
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
