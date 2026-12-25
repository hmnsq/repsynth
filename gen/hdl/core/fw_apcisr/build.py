# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC5 build: APCISR firmware for the PicoRV32 soft core.

Usage: python3 gen/hdl/core/fw_apcisr/build.py [--text नमस्ते]

1. export APCISR from the chintamani clone (gen/script/build.py export; the clone is never edited);
2. ACII of the sample through Romenagri's uni2acii (gen/script/build.py build_romenagri) -> sample.h;
3. compile APCISR's acii2csr.c with the generated apcisr.h and APCISR's cisr2asc.h for rv32i with picolibc
   (riscv64-unknown-elf-gcc -march=rv32i -mabi=ilp32 --specs=picolibc.specs), link with start.S of the core
   (.cache/core/start.S) at address 0, flat binary fw_apcisr.bin and BRAM hex for WP-D2;
4. run(): the Verilator model of the core (lanes/hdl/core_sim.py builds it) on fw_apcisr.bin; returns the printed line."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
OUT = ROOT / ".cache/fw_apcisr"


def acii(text: str) -> bytes:
    from gen.script import build
    rb = build.build_romenagri(ROOT)
    r = subprocess.run(f"iconv -f UTF-8 -t UTF-16LE | {rb['outputs']['uni2acii']}", shell=True, input=text.encode(), capture_output=True, check=True)
    return r.stdout.rstrip(b"\n")


def build_fw(text: str) -> Path:
    from gen.script import build
    OUT.mkdir(parents=True, exist_ok=True)
    exp = OUT / "apcisr"
    build.export(ROOT, "APCISR", exp)
    a = exp / "APCISR"
    shutil.copy2(ROOT / "gen/script/headers/apcisr_devanagari/apcisr.h", a / "apcisr.h")
    (OUT / "sample.h").write_text("static const char SAMPLE[] = \"" + "".join(f"\\x{b:02x}" for b in acii(text)) + "\";\n")
    elf = OUT / "fw_apcisr.elf"
    subprocess.run(["riscv64-unknown-elf-gcc", "-march=rv32i", "-mabi=ilp32", "--specs=picolibc.specs", "-O1", "-nostartfiles",
                    "-ffunction-sections", "-fdata-sections", "-Wl,--no-relax",
                    "-T", str(Path(__file__).parent / "fw.ld"),
                    f"-I{a}", f"-I{OUT}", "-o", str(elf), str(ROOT / ".cache/core/start.S"),
                    str(Path(__file__).parent / "main.c"), str(a / "acii2csr.c")], check=True)
    bin_ = OUT / "fw_apcisr.bin"
    subprocess.run(["riscv64-unknown-elf-objcopy", "-O", "binary", str(elf), str(bin_)], check=True)
    data = bin_.read_bytes() + bytes(-len(bin_.read_bytes()) % 4)
    (OUT / "fw_apcisr.hex").write_text("".join(f"{int.from_bytes(data[i:i + 4], 'little'):08x}\n" for i in range(0, len(data), 4)))
    return bin_


def run(bin_: Path) -> str:
    sim = ROOT / ".cache/core/obj_dir/sim"
    r = subprocess.run([str(sim), str(bin_)], capture_output=True, text=True, timeout=1200)
    return "".join(chr(int(w, 16) & 0xFF) for w in r.stdout.split())


def native(text: str) -> str:
    """The same sample through the native probe of the script lane: its 'R' line."""
    from gen.script import build
    b = build.build_native(ROOT, "apcisr_devanagari", ROOT / "gen/script/headers/apcisr_devanagari")
    r = subprocess.run([b["outputs"]["apcisr_probe"]], input=acii(text) + b"\n", capture_output=True, check=True)
    return r.stdout.decode().splitlines()[0] + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", default="नमस्ते")
    a = ap.parse_args()
    print(run(build_fw(a.text)))
