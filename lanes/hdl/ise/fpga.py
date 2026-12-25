# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Spartan-3A build of the soft core (WP-D2).

Usage: python3 lanes/hdl/ise/fpga.py [--part xc3s700a-4-fg484] [--clk-pin E12] [--yosys-only]

Writes .cache/fpga/: fw.hex (the vector firmware as block RAM contents), project.tcl (Xilinx ISE 14.7 xtclsh flow:
xst, ngdbuild, map, par, trce, bitgen), board.ucf (pins: EDIT for the author's board; the defaults follow the
Spartan-3A Starter Kit) and, always, a Yosys synthesis of the same design for the Spartan-3A family
(synth_xilinx -family xc3sa), whose cell counts show whether the design fits before ISE runs. ISE itself is
proprietary (Xilinx account download) and runs on the author's machine; Vivado does not support Spartan-3A."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CORE, OUT = ROOT / ".cache/core", ROOT / ".cache/fpga"
PARTS = {"xc3s700a-4-fg484": {"luts": 11776, "ffs": 11776, "bram18": 20}, "xc3s200a-4-vq100": {"luts": 3584, "ffs": 3584, "bram18": 16}}


def sources() -> list[Path]:
    return ([CORE / "top.sv", CORE / "pcpi_xayebt.sv", ROOT / "gen/hdl/core/fpga_top.sv"] +
            sorted((ROOT / "gen/hdl/units/balanced_ternary/sv").glob("bt_*16.sv")) + [ROOT / ".cache/picorv32/picorv32.v"])


def fw_hex():
    data = (CORE / "fw.bin").read_bytes()
    data += bytes(-len(data) % 4)
    (OUT / "fw.hex").write_text("".join(f"{int.from_bytes(data[i:i + 4], 'little'):08x}\n" for i in range(0, len(data), 4)))


def ise_files(part: str, clk_pin: str):
    srcs = sources()
    (OUT / "project.tcl").write_text("# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: GPL-3.0-only\n"
        "# Xilinx ISE 14.7: xtclsh project.tcl\n"
        f"project new repsynth_core.xise\nproject set family Spartan3A\nproject set device {part.split('-')[0]}\n"
        f"project set package {part.split('-')[2]}\nproject set speed -{part.split('-')[1]}\n"
        "project set \"Preferred Language\" Verilog\n"
        + "".join(f"xfile add \"{s}\"\n" for s in srcs) + "xfile add board.ucf\nproject set top fpga_top\n"
        "process run \"Generate Programming File\"\nproject close\n")
    (OUT / "board.ucf").write_text("# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0\n"
        "# EDIT for the author's board. Defaults: Spartan-3A Starter Kit (50 MHz oscillator); confirm against its manual.\n"
        f'NET "clk" LOC = "{clk_pin}" | IOSTANDARD = LVCMOS33;\nNET "clk" TNM_NET = "clk";\nTIMESPEC "TS_clk" = PERIOD "clk" 20 ns HIGH 50%;\n'
        'NET "btn_reset" LOC = "T14" | IOSTANDARD = LVCMOS33;\nNET "uart_tx" LOC = "E15" | IOSTANDARD = LVCMOS33;\n'
        + "".join(f'NET "led<{i}>" LOC = "{p}" | IOSTANDARD = LVCMOS33;\n' for i, p in enumerate(["R20", "T19", "U20", "U19", "V19", "V20", "Y22", "W21"])))


def parse_stat(log: str) -> dict:
    """Cell counts from the last 'Printing statistics' block of a Yosys log (lines '  CELLTYPE   count')."""
    if "Printing statistics" not in log:
        return {}
    block = log.split("Printing statistics")[-1]
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s+([A-Z][A-Z0-9_]+)\s+(\d+)\s*$", block, re.M)}


def yosys(part: str) -> dict:
    script = ("read_verilog -sv " + " ".join(str(s) for s in sources()) + "\n"
              "synth_xilinx -family xc3sa -top fpga_top -flatten\nstat\n")
    (OUT / "synth.ys").write_text(script)
    r = subprocess.run(["yosys", "-q", "-l", str(OUT / "yosys.log"), "-s", str(OUT / "synth.ys")], cwd=OUT, capture_output=True, text=True, timeout=3600)
    log = (OUT / "yosys.log").read_text() if (OUT / "yosys.log").exists() else r.stderr
    cells = parse_stat(log)
    luts = sum(v for k, v in cells.items() if k.startswith("LUT"))
    ffs = sum(v for k, v in cells.items() if k.startswith("FD"))
    bram = sum(v for k, v in cells.items() if k.startswith("RAMB"))
    cap = PARTS.get(part, {})
    return {"yosys_exit": r.returncode, "part": part, "luts": luts, "flip_flops": ffs, "bram": bram, "cells": cells,
            "fits_luts": (luts <= cap["luts"]) if cap else None, "lut_capacity": cap.get("luts"), "stderr_tail": r.stderr[-600:]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="xc3s700a-4-fg484")
    ap.add_argument("--clk-pin", default="E12")
    a = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    if not (CORE / "fw.bin").exists():
        raise SystemExit("run lanes/hdl/core_sim.py first (it builds the core and firmware)")
    fw_hex()
    ise_files(a.part, a.clk_pin)
    res = yosys(a.part)
    res["ise"] = shutil.which("xtclsh") or "not installed here (run project.tcl with ISE 14.7 on the author's machine)"
    (ROOT / "reports/hardware").mkdir(parents=True, exist_ok=True)
    (ROOT / "reports/hardware/fpga_spartan3a.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: v for k, v in res.items() if k != "cells"}))
    return 0 if res["yosys_exit"] == 0 and res["luts"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
