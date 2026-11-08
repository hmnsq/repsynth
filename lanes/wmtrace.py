# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Trace contract (ARCHITECTURE_SPINE.md A.2): one line 'pc word rd value' per retired instruction, from the word
machine's QEMU target. QEMU logs each executed instruction (-d in_asm,cpu, -singlestep) to a file; this module reads
the pc and the instruction word from the in_asm lines and the destination register's new value from the following
cpu dump, decoding the word with gen/isb/isa.py to know which register was written."""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402

QEMU_DIR = ROOT / ".cache/isb/qemu-build"   # the ISB lane's build of the word-machine targets


def qemu_trace(n: str, image: Path, timeout: int = 600) -> tuple[list[str], int]:
    m = isa.derive(n)
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "q.log"
        r = subprocess.run([str(QEMU_DIR / f"qemu-system-{n}"), "-M", n, "-nographic", "-bios", "none", "-kernel", str(image),
                            "-d", "in_asm,cpu", "-one-insn-per-tb", "-D", str(log)], capture_output=True, text=True, timeout=timeout)
        lines, pend = [], None
        for line in log.read_text(errors="replace").splitlines():
            mi = re.match(r"^0x([0-9a-f]+):\s+([0-9a-f]{8})", line)
            if mi:
                pend = (int(mi.group(1), 16), int(mi.group(2), 16))
                continue
            mr = re.findall(r"r(\d+)=([0-9a-f]+)", line)
            if pend and mr:
                pc, word = pend
                dec = isa.decode(m, word)
                rd = dec[1].get("rd", 0) if dec else 0
                regs = {int(k): int(v, 16) for k, v in mr}
                lines.append(f"{pc:016x} {word:08x} {rd} {regs.get(rd, 0):016x}")
                pend = None
        return lines, r.returncode
