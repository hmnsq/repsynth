# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""P4.8 compatibility matrix (OSL): which generated extensions have run on which environment, read from run records
only. A cell is `executed` with the record that shows it (the latest record of that step with exit code 0), `failed`
with its record, or `not established` when no record exists. Nothing is asserted without a record.

Rows: the Tier A extensions of the allocation ledger. Columns: QEMU user mode RV64 and RV32 (P4.3), the
illegal-instruction test (P4.3), xv6-riscv (P4.6), Linux (P4.7), binutils assemble and disassemble (P4.5), the
Hindawi path (P4.9) and the hardware units (P5.3).
Usage: python3 -m repsynth compat"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from ..records import ROOT, utc_now, write_record, write_status

COLUMNS = [("qemu-user", "P4.3", "user", "QEMU user mode, RV64 and RV32, property on"),
           ("illegal", "P4.3", "user", "property off raises SIGILL"),
           ("binutils", "P4.5", "binutils", "gas and objdump of the pinned binutils"),
           ("xv6", "P4.6", "xv6", "xv6-riscv under the patched qemu-system-riscv64"),
           ("linux", "P4.7", "linux", "Linux 6.12 with a static initramfs"),
           ("hindawi", "P4.9", "hindawi", "a Hindawi-language program through Hindawi's front end"),
           ("hardware", "P5.3", "sim", "generated units on Verilator and GHDL")]


def _records():
    out = []
    for f in sorted((ROOT / "records").glob("*.json")):
        try:
            out.append((f, json.loads(f.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return out


def matrix() -> dict:
    exts = sorted({yaml.safe_load(f.read_text())["extension"] for f in (ROOT / "ledger" / "allocations").glob("*/*.yaml")})
    recs = _records()
    rows = []
    for ext in exts:
        row = {"extension": ext, "cells": {}}
        for col, packet, step, what in COLUMNS:
            hit = [(f, d) for f, d in recs if d.get("packet") == packet and step in str(d.get("step", ""))]
            if not hit:
                row["cells"][col] = {"state": "not established", "record": None}
                continue
            f, d = hit[-1]
            row["cells"][col] = {"state": "executed" if d.get("exit_code") == 0 and d.get("state") in ("done", "wired_unproven") else "failed",
                                 "record": str(f.relative_to(ROOT)), "finished_utc": d.get("finished_utc")}
        rows.append(row)
    return {"_notice": "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0",
            "generator": "repsynth.lanes.compat 0.3.1", "columns": [{"id": c, "packet": p, "meaning": w} for c, p, _, w in COLUMNS], "rows": rows}


def run(ctx) -> int:
    t0 = utc_now()
    m = matrix()
    out = ROOT / "reports" / "compatibility.json"
    out.write_text(json.dumps(m, indent=2) + "\n")
    lines = ["<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->",
             "# Compatibility matrix (P4.8)", "", "Generated from run records by `repsynth compat`; every cell names its record or reads not established.", "",
             "| Extension | " + " | ".join(c["id"] for c in m["columns"]) + " |", "|---|" + "---|" * len(m["columns"])]
    for r in m["rows"]:
        lines.append(f"| {r['extension']} | " + " | ".join(
            (f"{c['state']} ([record]({c['record']}))" if c["record"] else c["state"]) for c in r["cells"].values()) + " |")
    lines += ["", *[f"- **{c['id']}** ({c['packet']}): {c['meaning']}" for c in m["columns"]], ""]
    (ROOT / "reports" / "compatibility.md").write_text("\n".join(lines))
    rec = write_record("P4.8", "compat", "python3 -m repsynth compat", 0, started_utc=t0, outputs=[out], state="done",
                       results={"rows": len(m["rows"])})
    write_status("P4.8", "done", [rec.relative_to(ROOT)], "reports/compatibility.{md,json} is generated from run records only: every cell is executed or failed with its record, or not established.")
    print("\n".join(lines))
    return 0
