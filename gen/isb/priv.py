# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC2 WM-PRIV: merge the privileged extension (spec/reps/machine/wm_priv.yaml) into a word-machine instance.

derive_priv(name)          the instance dict of isa.derive plus 'priv' (modes, csrs, traps, paging) and the new
                           instructions with opcodes allocated from the free range
allocate_opcodes(priv, m)  free opcodes 50..63 in specification order; refuses a clash or a full range
qemu_impact / rtl_impact / gcc_impact  the files each consumer regenerates (used by the impact graph)"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402

SPEC = ROOT / "spec/reps/machine/wm_priv.yaml"
FREE = range(50, 64)


class PrivError(ValueError):
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-016
    Tested by: none yet (phase 5 names one)"""
    pass


def load() -> dict:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-017
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_openocd_names.py::test_tcl_text, tests/isb/test_priv.py::test_base_family_unchanged"""
    return yaml.safe_load(SPEC.read_text())


def allocate_opcodes(priv: dict, m: dict) -> dict[str, int]:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-018
    Tested by: tests/isb/test_priv.py::test_base_family_unchanged, tests/isb/test_priv_qemu.py::test_every_csr_once_in_read_switch"""
    used = {i["opcode"] for i in m["instructions"]}
    free = [o for o in FREE if o not in used]
    names = [i["name"] for i in priv["instructions"]]
    if len(names) > len(free):
        raise PrivError(f"{m['name']}: {len(names)} privileged instructions, {len(free)} free opcodes")
    clash = [n for n in names if n in {i['name'] for i in m["instructions"]}]
    if clash:
        raise PrivError(f"{m['name']}: names already in the base family: {clash}")
    return dict(zip(names, free))


def derive_priv(name: str) -> dict:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-019
    Tested by: tests/isb/test_atomics_and_priv_tools.py::test_cas_in_spec_and_allocated, tests/isb/test_priv.py::test_base_family_unchanged, tests/isb/test_priv_qemu.py::test_every_csr_once_in_read_switch"""
    m = isa.derive(name)
    priv = load()
    nums = [c["number"] for c in priv["csrs"]]
    if len(nums) != len(set(nums)):
        raise PrivError("CSR numbers must be unique")
    alloc = allocate_opcodes(priv, m)
    extra = [{**i, "opcode": alloc[i["name"]], "privileged": True} for i in priv["instructions"]]
    out = dict(m)
    out["instructions"] = list(m["instructions"]) + extra
    out["priv"] = {k: priv[k] for k in ("modes", "csrs", "traps", "paging", "devices")}
    return out


def qemu_impact(name: str) -> list[str]:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-020
    Tested by: none yet (phase 5 names one)"""
    return [f"gen/isb/targets/{name}/qemu/target/{name}/{f}" for f in ("cpu.h", "cpu.c", "translate.c", "op_helper.c", "insn.decode", "csr.c", "pmp-free-mmu.c")]


def rtl_impact(name: str) -> list[str]:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-021
    Tested by: none yet (phase 5 names one)"""
    return [f"gen/isb/core/out/{name}/{name}_core.sv", f"gen/isb/core/out/{name}/{name}_csr.sv", f"gen/isb/core/out/{name}/{name}_mmu.sv"]


def gcc_impact(name: str) -> list[str]:
    """Traces: MRD INT-11, ISB-01, WMS-01, SELF-05 | Design: DES-WM-SPEC-022
    Tested by: none yet (phase 5 names one)"""
    return [f"gen/isb/binutils/out/{name}/opcodes/{name}-opc.c", f"gen/isb/gcc/out/{name}/gcc/config/{name}/{name}.md"]


# ---------------------------------------------------------------- design elements of phases 3 and 4 (docs/build/02_DESIGN.md)
def board_map(name: str):
    """→ C-BOARD: RAM (base 0, size from the machine property), UART, finisher, CLINT, PIC, virtio slots, the PIC line of each device, the CPU line of the CLINT and of the PIC

    Errors and invariants: regions never overlap; every PIC line used once; refuses a device map that breaks either, naming both regions
    Why a function of its own: one producer for the board and the contract
    Traces: MRD WMS-01, SELF-05 | Design: DES-WM-SPEC-102
    Tested by: tests/isb/test_priv.py::test_board_map_regions_disjoint, tests/isb/test_priv.py::test_board_map_lines_unique
    """
    # C-BOARD is assembled from two specifications: the family's memory map (RAM, UART, finisher), which every instance
    # shares, and the privileged extension's devices (CLINT, interrupt controller, virtio slots, lines, high RAM). The
    # sizes of the regions are what the board maps: 8 bytes of 16550 registers at register shift 0, a page for the
    # finisher, the 64 KiB window of the CLINT, and the declared sizes of the PIC and the virtio slots.
    p = derive_priv(name)
    mm, dv = p["memory_map"], p["priv"]["devices"]
    ram_base = mm["ram"]["base"]
    uart_size = load_device("uart16550", machine=p)["size"]
    regions = [("uart", mm["uart"]["base"], uart_size), ("finisher", mm["exit"]["base"], 0x1000),
               ("clint", dv["clint"]["base"], 0x10000), ("pic", dv["pic"]["base"], dv["pic"]["size"])]
    vt = dv["virtio"]
    first_line, last_line = dv["lines"]["virtio"]
    if last_line - first_line + 1 != vt["count"]:
        raise PrivError(f"{name}: virtio lines {first_line} to {last_line} do not give one line to each of {vt['count']} slots")
    slots = [{"slot": i, "base": vt["base"] + i * vt["stride"], "size": vt["size"], "line": first_line + i}
             for i in range(vt["count"])]
    regions += [(f"virtio{s['slot']}", s["base"], s["size"]) for s in slots]
    regions.sort(key=lambda r: r[1])
    for (a, ab, asz), (b, bb, _) in itertools.pairwise(regions):
        if ab + asz > bb:
            raise PrivError(f"{name}: device regions overlap: {a} [0x{ab:X}, 0x{ab + asz:X}) and {b} at 0x{bb:X}")
    # F-10: RAM at ram_base reaches up to the lowest device; the rest goes to the high bank, above every device
    low_max = min(r[1] for r in regions if r[1] > ram_base) - ram_base
    high_base = dv["ram_high"]["base"]
    top = max(r[1] + r[2] for r in regions)
    if high_base < top:
        raise PrivError(f"{name}: ram_high 0x{high_base:X} lies below the end of the devices at 0x{top:X}")
    if mm["ram"]["size"] > low_max:
        raise PrivError(f"{name}: the default RAM (0x{mm['ram']['size']:X}) overlaps the lowest device at 0x{ram_base + low_max:X}")
    pic_lines = {"uart": dv["lines"]["uart"], **{f"virtio{s['slot']}": s["line"] for s in slots}}
    seen = {}
    for dev, line in pic_lines.items():
        if not 0 <= line < dv["pic"]["inputs"]:
            raise PrivError(f"{name}: {dev} on PIC line {line}, outside the {dv['pic']['inputs']} inputs")
        if line in seen:
            raise PrivError(f"{name}: PIC line {line} used by both {seen[line]} and {dev}")
        seen[line] = dev
    fields = {int(k): v for k, v in dv["cpu_lines"].items()}
    by_field = {v: k for k, v in fields.items()}
    if set(by_field) != {"MTIP", "MEIP"}:
        raise PrivError(f"{name}: cpu_lines must name MTIP and MEIP once each, not {fields}")
    return {"name": name,
            "ram": {"base": ram_base, "size": mm["ram"]["size"], "low_max": low_max, "high_base": high_base},
            "regions": [{"name": r[0], "base": r[1], "size": r[2]} for r in regions],
            "uart": {"base": mm["uart"]["base"], "size": uart_size, "line": dv["lines"]["uart"]},
            "finisher": {"base": mm["exit"]["base"], "size": 0x1000},
            "clint": {"base": dv["clint"]["base"], "size": 0x10000, "mtimecmp": dv["clint"]["mtimecmp"],
                      "mtime": dv["clint"]["mtime"], "cpu_line": by_field["MTIP"]},
            "pic": {"model": dv["pic"]["model"], "base": dv["pic"]["base"], "size": dv["pic"]["size"],
                    "inputs": dv["pic"]["inputs"], "cpu_line": by_field["MEIP"]},
            "virtio": slots,
            "pic_lines": pic_lines,
            "cpu_lines": fields}


def validate_priv(p: dict):
    """→ problems: cause numbers unique, ip and ie fields agree with interrupts, CSR numbers fit 12 bits

    Errors and invariants: pure
    Why a function of its own: the draft is checked before any generator reads it
    Traces: MRD WMS-01 | Design: DES-WM-SPEC-103
    Tested by: tests/isb/test_priv.py::test_validate_priv_catches_field_mismatch
    """
    # The draft as loaded (load()) or as merged into an instance (derive_priv()["priv"]): both carry the same keys.
    q = p.get("priv", p)
    problems = []
    exc, irq = q["traps"]["exceptions"], q["traps"]["interrupts"]
    for group, codes in (("exception", exc), ("interrupt", irq)):
        dup = sorted({c for c in codes.values() if list(codes.values()).count(c) > 1})
        problems += [f"{group} cause {c} used twice" for c in dup]   # exceptions and interrupts are separate (cause bit 63)
    nums = [c["number"] for c in q["csrs"]]
    problems += [f"CSR {c['name']}: number 0x{c['number']:X} does not fit 12 bits" for c in q["csrs"] if not 0 <= c["number"] < 0x1000]
    problems += [f"CSR number 0x{n:X} used twice" for n in sorted({n for n in nums if nums.count(n) > 1})]
    csr = {c["name"]: c for c in q["csrs"]}
    for reg, suffix in (("ip", "IP"), ("ie", "IE")):
        if reg not in csr:
            problems.append(f"CSR {reg} missing")
            continue
        bits = {v: k for k, v in csr[reg].get("fields", {}).items() if isinstance(v, int)}
        for name, code in irq.items():
            if code not in bits:
                problems.append(f"interrupt {name} (cause {code}) has no bit in {reg}")
            elif not bits[code].endswith(suffix):
                problems.append(f"{reg} bit {code} is named {bits[code]}, not M?{suffix}")
        problems += [f"{reg}.{f} at bit {b} is not an interrupt cause" for b, f in sorted(bits.items()) if b not in irq.values()]
    lines = q.get("devices", {}).get("cpu_lines", {})
    ip_fields = csr.get("ip", {}).get("fields", {})
    problems += [f"cpu line {k} names {v}, which is not a field of ip" for k, v in lines.items() if v not in ip_fields]
    return problems




def load_device(name: str, root=None, machine: dict | str | None = None, allow_limbs: bool = False) -> dict:
    """a device name -> its validated declaration (spec/reps/machine/devices/<name>.yaml; spec/schema/machine_device.schema.json)

    Errors and invariants: refuses a declaration that fails the schema, a register wider than the machine's
    `memory_word_bits` unless `allow_limbs=True` lays it in limbs via DES-BUS-201, a DMA width above
    `addressable_bits`, and two registers at one offset; `size` is the declared one or the last register's
    offset plus its bytes, shifted by `register_shift`.
    Why a function of its own: one reader of device declarations for the board map and every generator (AD-22)
    Traces: MRD WMS-01, SELF-05 | Design: DES-DEV-201
    Tested by: tests/isb/test_priv.py::test_device_declaration_axis
    """
    import json
    import jsonschema

    base = Path(root) if root is not None else ROOT
    candidates = [
        base / "spec" / "reps" / "machine" / "devices" / f"{name}.yaml",
        base / f"{name}.yaml",
    ]
    path = next((c for c in candidates if c.is_file()), None)
    if path is None:
        raise PrivError(f"{name}: device declaration not found under {base}")

    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise PrivError(f"{name}: device declaration must be a YAML mapping")

    schema_path = ROOT / "spec" / "schema" / "machine_device.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    try:
        jsonschema.Draft202012Validator(schema).validate(doc)
    except jsonschema.ValidationError as exc:
        raise PrivError(f"{name}: schema validation failed: {exc.message}") from exc

    m = isa.derive("bwm") if machine is None else (isa.derive(machine) if isinstance(machine, str) else machine)
    data = m["data"]
    mem_word_bits = int(data["memory_word_bits"])
    addressable_bits = int(data["addressable_bits"])

    shift = int(doc["register_shift"])
    seen_offsets: dict[int, str] = {}
    max_end = 0
    for reg in doc["registers"]:
        rname = reg["name"]
        off = int(reg["offset"])
        bits = int(reg["bits"])
        if off in seen_offsets:
            raise PrivError(f"{name}: registers {seen_offsets[off]} and {rname} share offset {off}")
        seen_offsets[off] = rname
        if bits > mem_word_bits and not allow_limbs:
            raise PrivError(
                f"{name}: register {rname} ({bits} bits) exceeds {m['name']} memory_word_bits ({mem_word_bits})"
            )
        reg_bytes = -(-bits // 8)
        end = (off << shift) + reg_bytes
        if end > max_end:
            max_end = end

    dma_bits = doc.get("dma_bits")
    if dma_bits is not None and int(dma_bits) > addressable_bits:
        raise PrivError(
            f"{name}: dma_bits ({dma_bits}) exceeds {m['name']} addressable_bits ({addressable_bits})"
        )

    out = dict(doc)
    out["size"] = int(doc["size"]) if doc.get("size") is not None else max_end
    return out
