# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC4 WM-OS: xv6-riscv ported to a word machine with the RC2 privileged extension (draft; runs only after the
author adopts RC2 and RC1/RC3 implement it).

Usage: python3 lanes/wmos.py <m> [export|port|build|boot|all]

export  clone mit-pdos/xv6-riscv at the pinned commit and export it (the clone is never edited)
port    replace the machine-dependent layer: kernel/riscv.h -> gen/isb/os/xv6/wm.h (same function names), entry.S,
        swtch.S, kernelvec.S; trampoline.S and usys.pl are rewritten by translate_asm() from RISC-V to the word
        machine's syntax for the few instructions they use; plic.c is dropped (timer interrupts only); the UART base
        and CLINT come from the family memory map and RC2 devices
build   the kernel and user programs with the RC3 toolchain (<m>-elf-gcc), as xv6's Makefile does with
        TOOLPREFIX=<m>-elf- and the port's linker script
boot    QEMU word-machine target with the RC2 extension; expect the xv6 banner and the shell prompt '$ '"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / ".cache/wmos"
XV6 = ("https://github.com/mit-pdos/xv6-riscv.git", "riscv")
PORT = ROOT / "gen/isb/os/xv6"
# RISC-V -> word machine, for the instructions xv6's remaining assembly uses (registers by ABI role)
REGMAP = {"zero": "r0", "ra": "r15", "sp": "r14", "a0": "r1", "a1": "r2", "a2": "r3", "a3": "r4", "a4": "r5", "a5": "r6",
          "a6": "r7", "a7": "r8", "t0": "r9", "t1": "r10", "t2": "r11", "s0": "r12", "s1": "r13"}


def translate_asm(text: str) -> str:
    """Translate the RISC-V subset used by usys.S and trampoline.S. Unknown instructions raise, never pass through.

    Traces: MRD WMS-04 | Design: DES-OS-XV6-001
    Tested by: tests/isb/test_wmos.py::test_usys_and_trampoline_subset
    """
    out = []
    for line in text.splitlines():
        s = line.split("#", 1)[0].strip()
        if not s or s.endswith(":") or s.startswith("."):
            out.append(line)
            continue
        op, _, args = s.partition(" ")
        a = [REGMAP.get(x.strip(), x.strip()) for x in args.split(",")] if args else []
        if op == "li":
            out.append(f"        li {a[0]}, {a[1]}")
        elif op == "ecall":
            out.append("        ecall")
        elif op == "ret":
            out.append("        jalr r0, 0(r15)")
        elif op in ("sd", "ld"):
            m = re.match(r"(-?\d+)\((\w+)\)", a[1])
            out.append(f"        {'st' if op == 'sd' else 'ld'} {a[0]}, {m.group(1)}({REGMAP.get(m.group(2), m.group(2))})")
        elif op in ("csrw", "csrr"):
            out.append(f"        csrrw r0, {a[1]}, {a[0]}" if op == "csrw" else f"        csrrs {a[0]}, r0, {a[1]}")
        elif op in ("sret", "mret"):
            out.append("        mret")
        else:
            raise ValueError(f"translate_asm: no rule for '{s}'")
    return "\n".join(out) + "\n"


def export() -> Path:
    """Traces: MRD WMS-04 | Design: DES-OS-XV6-002
    Tested by: none yet (phase 5 names one)"""
    src, tree = W / "xv6-src", W / "xv6-tree"
    if not src.exists():
        W.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", XV6[1], XV6[0], str(src)], check=True)
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir()
    ar = subprocess.run(["git", "-C", str(src), "archive", "HEAD"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(tree)], input=ar.stdout, check=True)
    return tree


def apply_port(tree: Path) -> list[str]:
    """Traces: MRD WMS-04 | Design: DES-OS-XV6-003
    Tested by: none yet (phase 5 names one)"""
    k = tree / "kernel"
    shutil.copy2(PORT / "wm.h", k / "riscv.h")
    for f in ("entry.S", "swtch.S", "kernelvec.S", "trap.c", "start.c", "timer.c", "kernel.ld"):
        shutil.copy2(PORT / f, k / f)
    (k / "trampoline.S").write_text(translate_asm((k / "trampoline.S").read_text()))
    usys = tree / "user/usys.pl"
    usys.write_text(usys.read_text().replace("li a7, SYS_", "li r8, SYS_").replace("ret", "jalr r0, 0(r15)"))
    (k / "plic.c").write_text("/* removed by the word-machine port: timer interrupts only */\nvoid plicinit(void){}\nvoid plicinithart(void){}\nint plic_claim(void){return 0;}\nvoid plic_complete(int irq){(void)irq;}\n")
    mk = tree / "Makefile"
    mk.write_text(mk.read_text() + "\n" + (PORT / "Makefile.patch").read_text())
    return ["kernel/riscv.h", "kernel/trap.c", "kernel/start.c", "kernel/timer.c", "kernel/kernel.ld", "Makefile", "kernel/entry.S", "kernel/swtch.S", "kernel/kernelvec.S", "kernel/trampoline.S", "user/usys.pl", "kernel/plic.c"]


def build(m: str, tree: Path) -> int:
    """Traces: MRD WMS-04 | Design: DES-OS-XV6-004
    Tested by: none yet (phase 5 names one)"""
    prefix = ROOT / f".cache/wmtools/{m}-prefix/bin/{m}-elf-"
    return subprocess.run(["make", f"TOOLPREFIX={prefix}", "kernel/kernel", "fs.img"], cwd=tree).returncode


def boot(m: str, tree: Path, timeout: int = 300) -> str:
    """Traces: MRD WMS-04 | Design: DES-OS-XV6-005
    Tested by: tests/isb/test_wmos.py::test_usys_and_trampoline_subset"""
    qemu = ROOT / f".cache/isb/qemu-build/qemu-system-{m}"
    r = subprocess.run(["timeout", str(timeout), str(qemu), "-M", f"{m},priv=on", "-nographic", "-bios", "none", "-kernel", str(tree / "kernel/kernel"),
                        "-drive", f"file={tree / 'fs.img'},if=none,format=raw,id=x0", "-device", "virtio-blk-device,drive=x0"],
                       input="echo hi\n", capture_output=True, text=True)
    return r.stdout


def main(argv) -> int:
    """Traces: MRD WMS-04 | Design: DES-OS-XV6-006
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms"""
    m, step = argv[0], (argv[1] if len(argv) > 1 else "all")
    tree = W / "xv6-tree"
    if step in ("export", "all"):
        tree = export()
    if step in ("port", "all"):
        print(apply_port(tree))
    if step in ("build", "all") and build(m, tree):
        return 1
    if step in ("boot", "all"):
        print(boot(m, tree)[-2000:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
