# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-D1 acceptance: the soft core runs the vector test program cycle-accurately and agrees with the vectors (which
QEMU and the reference functions already agree with, P4.3 and P2.1).

Usage: python3 lanes/hdl/core_sim.py [--cases N]

Steps: generate the core (gen/hdl/core/gen_core.py); compile the firmware for rv32i with the cross GCC and the .insn
intrinsics; build the Verilator model of PicoRV32 (pinned clone in .cache/picorv32, unmodified) with the PCPI unit;
run it; compare every result with the vector files; write reports/hardware/core_sim.json with the cycle count."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".cache/core"
PICO = ROOT / ".cache/picorv32"
PICO_URL = "https://github.com/YosysHQ/picorv32"


def sh(cmd, cwd=None, timeout=900):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise SystemExit(f"failed ({r.returncode}): {' '.join(map(str, cmd))}\n{r.stdout[-1500:]}{r.stderr[-1500:]}")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=24)
    a = ap.parse_args(argv)
    if not PICO.exists():
        sh(["git", "clone", "-q", "--depth", "1", PICO_URL, str(PICO)])
    pico_commit = sh(["git", "-C", str(PICO), "rev-parse", "HEAD"]).stdout.strip()
    sh([sys.executable, str(ROOT / "gen/hdl/core/gen_core.py"), "--cases", str(a.cases), "--out", str(OUT)])
    sh(["riscv64-unknown-elf-gcc", "-march=rv32i", "-mabi=ilp32", "-O1", "-nostdlib", "-ffreestanding",
        f"-I{ROOT / 'gen/insn/out/balanced_ternary'}", "-Wl,-Ttext=0", "-Wl,--no-relax", "-o", "fw.elf", "start.S", "fw.c", "-lgcc"], cwd=OUT)
    sh(["riscv64-unknown-elf-objcopy", "-O", "binary", "fw.elf", "fw.bin"], cwd=OUT)
    units = sorted(str(p) for p in (ROOT / "gen/hdl/units/balanced_ternary/sv").glob("bt_*16.sv"))
    sh(["verilator", "--cc", "--exe", "--build", "-j", "3", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--top-module", "top",
        "top.sv", "pcpi_xayebt.sv", *units, str(PICO / "picorv32.v"), "tb.cpp", "-o", "sim"], cwd=OUT, timeout=1200)
    r = subprocess.run([str(OUT / "obj_dir/sim"), str(OUT / "fw.bin")], capture_output=True, text=True, timeout=600)
    got = r.stdout.split()
    want = (OUT / "expected.txt").read_text().split()
    cycles = int(re.search(r"cycles (\d+)", r.stderr).group(1)) if "cycles" in r.stderr else None
    bad = [i for i, (g, w) in enumerate(zip(got, want)) if g != w]
    res = {"picorv32_commit": pico_commit, "results": len(got), "expected": len(want), "mismatches": len(bad) + abs(len(got) - len(want)),
           "first_mismatch": bad[0] if bad else None, "cycles": cycles, "sim_exit": r.returncode,
           "verilator": sh(["verilator", "--version"]).stdout.strip()}
    p = ROOT / "reports/hardware/core_sim.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res))
    return 0 if r.returncode == 0 and res["mismatches"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
