# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC2 WM-PRIV: merge the privileged extension (spec/reps/machine/wm_priv.yaml) into a word-machine instance.

derive_priv(name)          the instance dict of isa.derive plus 'priv' (modes, csrs, traps, paging) and the new
                           instructions with opcodes allocated from the free range
allocate_opcodes(priv, m)  free opcodes 50..63 in specification order; refuses a clash or a full range
qemu_impact / rtl_impact / gcc_impact  the files each consumer regenerates (used by the impact graph)"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402

SPEC = ROOT / "spec/reps/machine/wm_priv.yaml"
FREE = range(50, 64)


class PrivError(ValueError):
    pass


def load() -> dict:
    return yaml.safe_load(SPEC.read_text())


def allocate_opcodes(priv: dict, m: dict) -> dict[str, int]:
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
    return [f"gen/isb/targets/{name}/qemu/target/{name}/{f}" for f in ("cpu.h", "cpu.c", "translate.c", "op_helper.c", "insn.decode", "csr.c", "pmp-free-mmu.c")]


def rtl_impact(name: str) -> list[str]:
    return [f"gen/isb/core/out/{name}/{name}_core.sv", f"gen/isb/core/out/{name}/{name}_csr.sv", f"gen/isb/core/out/{name}/{name}_mmu.sv"]


def gcc_impact(name: str) -> list[str]:
    return [f"gen/isb/binutils/out/{name}/opcodes/{name}-opc.c", f"gen/isb/gcc/out/{name}/gcc/config/{name}/{name}.md"]
