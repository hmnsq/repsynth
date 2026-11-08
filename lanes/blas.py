# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-C5: build btblas and its test for rv64 with the cross compiler, run in the patched QEMU with xayebt on."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from repsynth.lanes import tiera
    out = ROOT / ".cache/blas"
    out.mkdir(parents=True, exist_ok=True)
    exe = out / "test_btblas"
    r = subprocess.run(["riscv64-linux-gnu-gcc", "-O2", "-static", f"-I{ROOT / 'gen/blas'}", f"-I{ROOT / 'gen/insn/out/balanced_ternary'}",
                        f"-I{ROOT / 'spec/ref/balanced_ternary'}", str(ROOT / "gen/blas/btblas.c"), str(ROOT / "gen/blas/test_btblas.c"),
                        str(ROOT / "spec/ref/balanced_ternary/balanced_ternary.c"), "-o", str(exe)], capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-2000:])
        return 1
    q = subprocess.run(tiera.qemu_user("rv64", {"x-xayebt": True}) + [str(exe)], capture_output=True, text=True, timeout=600)
    print(q.stdout.strip(), q.stderr[-500:])
    return q.returncode


if __name__ == "__main__":
    raise SystemExit(main())
