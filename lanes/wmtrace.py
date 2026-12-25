# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Trace contract (ARCHITECTURE_SPINE.md A.2): one line 'pc word rd value' per retired instruction, from the word
machine's QEMU target. QEMU logs each executed instruction (-d cpu,nochain with -accel tcg,one-insn-per-tb=on) to a
file; this module reads each pre-instruction PC and register dump, fetches the instruction word from the binary image,
decodes the word with gen/isb/isa.py to know which register was written, and reads that register's post-instruction
value from the following cpu dump."""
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
_RE_PC = re.compile(r"^pc\s+([0-9a-fA-F]+)$")
_RE_REG = re.compile(r"\br(\d+)\s+([0-9a-fA-F]+)")


def qemu_trace(n: str, image: Path, timeout: int = 600) -> tuple[list[str], int]:
    """Traces: MRD INT-02, ISB-01, REP-02, REP-03, WMS-01, SELF-05 | Design: DES-WM-QEMU-025
    Tested by: tests/isb/test_wmcore.py::test_decode_table_equals_reference"""
    m = isa.derive(n)
    writes_rd = {ins["name"] for ins in m["instructions"] if ins.get("semantics", "").startswith("rd =")}
    is_store = {ins["name"] for ins in m["instructions"] if ins.get("semantics", "").startswith("mem")}
    img = Path(image).read_bytes()
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "q.log"
        r = subprocess.run(
            [str(QEMU_DIR / f"qemu-system-{n}"), "-M", f"{n}-board", "-nographic", "-bios", "none",
             "-kernel", str(image), "-d", "cpu,nochain", "-accel", "tcg,one-insn-per-tb=on", "-D", str(log)],
            capture_output=True, text=True, errors="replace", timeout=timeout,
        )
        lines: list[str] = []
        last_name: str = ""
        prev_pc: int | None = None
        cur_pc: int | None = None
        cur_regs: dict[int, int] = {}

        def _flush_prev() -> bool:
            nonlocal last_name
            if prev_pc is None:
                return True
            if prev_pc == cur_pc:
                # Self-loop after finisher shutdown request (e.g. jal r0, 0): trim the finisher store that halted SoC.
                if lines and last_name in is_store:
                    lines.pop()
                return False
            word = int.from_bytes(img[prev_pc:prev_pc + 4], "little") if prev_pc + 4 <= len(img) else 0
            dec = isa.decode(m, word)
            name = dec[0] if dec else ""
            rd = dec[1].get("rd", 0) if dec else 0
            val = cur_regs.get(rd, 0) if (rd and name in writes_rd) else 0
            lines.append(f"{prev_pc:016x} {word:08x} {rd} {val:016x}")
            last_name = name
            return True

        if log.exists():
            stopped = False
            with log.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    mp = _RE_PC.match(line.strip())
                    if mp:
                        if cur_pc is not None:
                            if not _flush_prev():
                                stopped = True
                                break
                            prev_pc = cur_pc
                        cur_pc = int(mp.group(1), 16)
                        cur_regs = {}
                        continue
                    if cur_pc is not None:
                        for k, v in _RE_REG.findall(line):
                            cur_regs[int(k)] = int(v, 16)
            if not stopped and cur_pc is not None:
                _flush_prev()
        return lines, r.returncode
