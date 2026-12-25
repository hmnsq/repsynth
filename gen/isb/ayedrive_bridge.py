# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the cross-project bridge generator connecting RepSynth word-machine definitions (C-INSTANCE,
C-ENCODING, C-DATA, C-BOARD, C-HOSTLAYOUT, C-LINK) to AyeDrive v6.1.1's 6-primitive compositional spine
(AYE_PRIM_STATE_CELL, AYE_PRIM_EXTENT_STORE, AYE_PRIM_RING_QUEUE, AYE_PRIM_ISO_STREAM, AYE_PRIM_TIMED_LAW,
AYE_PRIM_DMA_FABRIC) and canonical HAL waist (dpc_hal_ops, aye_atomic_capsule).

Generated headers are emitted strictly outside AyeDrive's zseal tree (J1 Invariant 3), defaulting to
bridges/J1/generated/ when a sibling bridges/J1/ tree is present or out/ayedrive_bridge/ otherwise,
and configurable via --out-dir or AYEDRIVE_BRIDGE_OUT_DIR.

Usage:
  python3 gen/isb/ayedrive_bridge.py [--check] [--out-dir DIR]
Traces: MRD ISB-01, REP-02, REP-04, REP-05, WMS-01 | Design: DES-WM-AYEDRIVE-101
Tested by: tests/isb/test_ayedrive_bridge.py::test_bridge_maps_all_instances_and_compiles
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parents[1]
REPO = ROOT.parent

import codec  # noqa: E402
import hostlayout  # noqa: E402
import isa  # noqa: E402
import priv  # noqa: E402
import xlat  # noqa: E402

PRIMITIVE_FOR_REGION = {
    "uart": ("AYE_PRIM_STATE_CELL", 1),
    "finisher": ("AYE_PRIM_STATE_CELL", 1),
    "clint": ("AYE_PRIM_TIMED_LAW", 5),
    "pic": ("AYE_PRIM_STATE_CELL", 1),
}


def all_machine_names(root: Path = ROOT) -> list[str]:
    base = sorted(isa.instances(root))
    extra = [x for x in sorted(isa.param_instances(root)) if x not in base]
    return base + extra


def ayedrive_board_nodes(name: str, root: Path = ROOT) -> dict:
    """Derive the AyeDrive compositional spine node mapping for RepSynth machine `name`.

    Traces: MRD ISB-01, REP-02, WMS-01 | Design: DES-WM-AYEDRIVE-101
    Tested by: tests/isb/test_ayedrive_bridge.py::test_bridge_maps_all_instances_and_compiles
    """
    m = priv.derive_priv(name)
    b = priv.board_map(name)
    code = m["code"].get("decoded", m["code"])
    data = m["data"]
    nodes = [
        {
            "name": "ram_low",
            "primitive": "AYE_PRIM_EXTENT_STORE",
            "primitive_id": 2,
            "base": b["ram"]["base"],
            "size": b["ram"]["low_max"],
            "irq_line": -1,
        },
        {
            "name": "ram_high",
            "primitive": "AYE_PRIM_EXTENT_STORE",
            "primitive_id": 2,
            "base": b["ram"]["high_base"],
            "size": b["ram"]["size"],
            "irq_line": -1,
        },
    ]
    for reg in b["regions"]:
        rname = reg["name"]
        if rname.startswith("virtio"):
            prim, pid = ("AYE_PRIM_RING_QUEUE", 3)
        else:
            prim, pid = PRIMITIVE_FOR_REGION.get(rname, ("AYE_PRIM_STATE_CELL", 1))
        irq = b["pic_lines"].get(rname, -1)
        nodes.append(
            {
                "name": rname,
                "primitive": prim,
                "primitive_id": pid,
                "base": reg["base"],
                "size": reg["size"],
                "irq_line": irq,
            }
        )
    has_xlat = bool((m.get("params") or {}).get("system"))
    if has_xlat:
        nodes.append(
            {
                "name": "xlat_core_mem",
                "primitive": "AYE_PRIM_DMA_FABRIC",
                "primitive_id": 6,
                "base": b["ram"]["base"],
                "size": b["ram"]["size"],
                "irq_line": -1,
            }
        )
    return {
        "name": name,
        "radix": m["radix"],
        "digits": m["digits"],
        "register_bits": data["register_bits"],
        "memory_word_bits": data["memory_word_bits"],
        "word_bytes": data["word_bytes"],
        "address_bits": data["address_bits"],
        "addressable_bits": data["addressable_bits"],
        "code_class": m["code"]["class"],
        "insn_bits": code["insn_bits"],
        "insn_bytes": code["insn_bytes"],
        "pc_step": code["pc_step"],
        "branch_scale": code["branch_scale"],
        "insn_align": code["insn_align"],
        "has_xlat": has_xlat,
        "nodes": nodes,
    }


def render_c_header(root: Path = ROOT) -> str:
    """Emit the generated C11 header bridging all RepSynth machines into AyeDrive v6.1.1.

    Traces: MRD ISB-01, REP-02, REP-04, REP-05, WMS-01 | Design: DES-WM-AYEDRIVE-101
    Tested by: tests/isb/test_ayedrive_bridge.py::test_bridge_maps_all_instances_and_compiles
    """
    specs = [ayedrive_board_nodes(n, root) for n in all_machine_names(root)]
    bwm_code = isa.derive("bwm", root)["code"]
    wm40_code = isa.derive("wm64e40", root)["code"]
    twm41_m = isa.derive("twm41", root)
    twm41_lay = hostlayout.layout(twm41_m)
    import yaml
    twm41_sys = yaml.safe_load((root / twm41_m["params"]["system"]).read_text(encoding="utf-8"))
    twm41_link = xlat.links(twm41_sys)[0]
    word_c = hostlayout.emit_word_c(twm41_lay).replace('#include "wm_word.h"\n', "")
    xlat_c = xlat.emit_translator_c(twm41_link).replace('#include "wm_word.h"\n', "")

    lines = [
        "/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.",
        " * SPDX-License-Identifier: GPL-3.0-only",
        " * Generated by repsynth/gen/isb/ayedrive_bridge.py. Do not edit.",
        " * Traces: MRD ISB-01, REP-02, REP-04, REP-05, WMS-01 | Design: DES-WM-AYEDRIVE-101 */",
        "#ifndef AYE_REPSYNTH_GENERATED_MACHINES_H",
        "#define AYE_REPSYNTH_GENERATED_MACHINES_H",
        "#include <stdint.h>",
        "#include <stddef.h>",
        "",
        codec.emit_c(bwm_code, "rs_fixed32"),
        "",
        codec.emit_c(wm40_code, "rs_fixed40"),
        "",
        hostlayout.emit_word_h(twm41_lay),
        "#ifdef AYE_REPSYNTH_BRIDGE_IMPLEMENTATION",
        word_c,
        "",
        xlat_c,
        "#endif /* AYE_REPSYNTH_BRIDGE_IMPLEMENTATION */",
        "",
        "typedef struct {",
        "    const char *name;",
        "    uint32_t primitive_id;",
        "    uint64_t base;",
        "    uint64_t size;",
        "    int32_t irq_line;",
        "} aye_repsynth_region_t;",
        "",
        "typedef struct {",
        "    const char *name;",
        "    uint32_t radix;",
        "    uint32_t digits;",
        "    uint32_t register_bits;",
        "    uint32_t memory_word_bits;",
        "    uint32_t word_bytes;",
        "    uint32_t address_bits;",
        "    uint32_t addressable_bits;",
        "    uint32_t is_coded;",
        "    uint32_t insn_bits;",
        "    uint32_t insn_bytes;",
        "    uint32_t pc_step;",
        "    uint32_t branch_scale;",
        "    uint32_t insn_align;",
        "    uint32_t has_xlat;",
        "    uint32_t region_count;",
        "    aye_repsynth_region_t regions[16];",
        "} aye_repsynth_machine_desc_t;",
        "",
        f"#define AYE_REPSYNTH_MACHINE_COUNT {len(specs)}u",
        "",
        "static const aye_repsynth_machine_desc_t AYE_REPSYNTH_MACHINES[AYE_REPSYNTH_MACHINE_COUNT] = {",
    ]
    for s in specs:
        reg_rows = []
        for r in s["nodes"][:16]:
            reg_rows.append(
                f'        {{ "{r["name"]}", {r["primitive_id"]}u, UINT64_C(0x{r["base"]:x}), UINT64_C(0x{r["size"]:x}), {r["irq_line"]} }}'
            )
        regs_str = ",\n".join(reg_rows)
        lines.append(
            f"    {{\n"
            f'        "{s["name"]}", {s["radix"]}u, {s["digits"]}u, {s["register_bits"]}u, '
            f'{s["memory_word_bits"]}u, {s["word_bytes"]}u, {s["address_bits"]}u, {s["addressable_bits"]}u, '
            f'{1 if s["code_class"] == "coded" else 0}u, {s["insn_bits"]}u, {s["insn_bytes"]}u, '
            f'{s["pc_step"]}u, {s["branch_scale"]}u, {s["insn_align"]}u, {1 if s["has_xlat"] else 0}u, '
            f"{len(s['nodes'][:16])}u,\n        {{\n{regs_str}\n        }}\n    }},"
        )
    lines += [
        "};",
        "",
        "#endif /* AYE_REPSYNTH_GENERATED_MACHINES_H */",
        "",
    ]
    return "\n".join(lines)


def _assert_not_in_ayedrive_seal(path: Path) -> None:
    """Refuse any output path inside AyeDrive's zseal tree (J1 Invariant 3)."""
    if any(part.lower() == "ayedrive" for part in path.resolve().parts):
        raise ValueError(
            f"J1 Invariant 3 violation: refusing to write generated header inside AyeDrive zseal tree: {path}"
        )


def target_header_path(root: Path = ROOT, out_dir: Path | None = None) -> Path:
    """Resolve the out-of-seal destination for aye_repsynth_generated_machines.h (J1 Invariant 3)."""
    if out_dir is not None:
        dest = Path(out_dir).resolve() / "aye_repsynth_generated_machines.h"
    elif os.environ.get("AYEDRIVE_BRIDGE_OUT_DIR"):
        dest = Path(os.environ["AYEDRIVE_BRIDGE_OUT_DIR"]).resolve() / "aye_repsynth_generated_machines.h"
    elif (root.parent / "bridges" / "J1").is_dir():
        dest = (root.parent / "bridges" / "J1" / "generated" / "aye_repsynth_generated_machines.h").resolve()
    else:
        dest = (root / "out" / "ayedrive_bridge" / "aye_repsynth_generated_machines.h").resolve()
    _assert_not_in_ayedrive_seal(dest)
    return dest


def _display_path(path: Path) -> str:
    for base in (ROOT, REPO):
        try:
            return str(path.relative_to(base))
        except ValueError:
            continue
    return str(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Out-of-seal output directory for aye_repsynth_generated_machines.h (J1 Invariant 3).",
    )
    a = ap.parse_args(argv)
    text = render_c_header(ROOT)
    out_p = target_header_path(ROOT, out_dir=a.out_dir)
    disp = _display_path(out_p)
    if a.check:
        if not out_p.is_file() or out_p.read_text(encoding="utf-8") != text:
            print(f"DIFFERS {disp}")
            return 1
        print(f"equal {disp}")
        return 0
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(text, encoding="utf-8")
    print(f"wrote {disp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
