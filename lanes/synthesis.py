# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-G1: substrate synthesis. Given a system or an algorithm, choose the substrates that can realise it, with the
MRD 9.12 class and the evidence for each, best first.

Usage: python3 lanes/synthesis.py <task.yaml>          task kinds:
  ode            {kind: ode, model: harmonic-oscillator}   classes from the recorded capability matrix
                 (reports/capability.json, P12.2); a model not in it is compiled now (repsynth.lanes.xsc)
  linear_map     {kind: linear_map, matrix: [[...], ...]}  y = M x
  integer_kernel {kind: integer_kernel, op: dot|gemm, max_abs: N, n: K}   exact integer arithmetic

Rules for the non-ODE kinds (each states its constraint; a substrate is never assumed to work):
  digital binary (RV64)      exact for integers within 64 bits; floating point Approximate
  digital ternary (xayebt)   exact for integers whose results stay within (3^32-1)/2 (btblas, WP-C5)
  optical (Clements mesh)    a unitary M: Supported (optisim mesh); any other M: Supported with restrictions via
                             SVD (U and V^H as meshes, Sigma as attenuators after scaling by the largest singular value)
  analogue (anasim)          summing amplifiers: Approximate (component tolerance); entries limited by gain range
  mechanical (mechsim)       differential adders and gear trains: Supported with restrictions while every coefficient
                             is a ratio of gears with at most 200 teeth; otherwise Not realisable
Output: ranked list written to reports/synthesis/<task>.json."""
from __future__ import annotations

import json
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CLASSES = ["Supported", "Supported with restrictions", "Approximate", "Simulation only", "Not realisable under stated constraints"]
MAX_TEETH, TERNARY_MAX = 200, (3 ** 32 - 1) // 2


def rank(rows):
    return sorted(rows, key=lambda r: (CLASSES.index(r["class"]), r.get("error") or 0))


def ode(task) -> list:
    cap = json.loads((ROOT / "reports/capability.json").read_text())
    rows = [c for c in cap["cells"] if c["model"] == task["model"]]
    if not rows:
        from repsynth.lanes import xsc
        rows = [xsc.compile_and_run(task["model"], s) for s in xsc.SUBSTRATES]
    return rank([{"substrate": c["substrate"], "class": c.get("class") or "Not realisable under stated constraints",
                  "error": c.get("error"), "evidence": c.get("record") or "reports/capability.json",
                  "constraint": c.get("constraint") or c.get("not_established")} for c in rows])


def gear_ratio(x: float):
    f = Fraction(x).limit_denominator(MAX_TEETH)
    return f, abs(float(f) - x)


def linear_map(task) -> list:
    M = np.array(task["matrix"], dtype=complex)
    n, k = M.shape
    rows = []
    integer = np.allclose(M.imag, 0) and np.allclose(M.real, np.round(M.real))
    rows.append({"substrate": "digital binary (RV64)", "class": "Supported" if integer else "Approximate",
                 "constraint": None if integer else "floating point rounding", "evidence": "P2.1 software lane"})
    if integer and np.abs(M.real).max() * k < TERNARY_MAX:
        rows.append({"substrate": "digital ternary (xayebt, btblas)", "class": "Supported", "constraint": "inputs bounded so results stay within (3^32-1)/2",
                     "evidence": "WP-C5 btblas"})
    else:
        rows.append({"substrate": "digital ternary (xayebt, btblas)", "class": "Not realisable under stated constraints",
                     "constraint": "non-integer entries or results beyond (3^32-1)/2", "evidence": "WP-C5 btblas"})
    if n == k and np.allclose(M.conj().T @ M, np.eye(n), atol=1e-9):
        rows.append({"substrate": "optical (Clements mesh)", "class": "Supported", "constraint": f"{n * (n - 1) // 2} interferometers",
                     "evidence": "optisim P13.1 mesh decomposition"})
    else:
        s = np.linalg.svd(M, compute_uv=False)
        rows.append({"substrate": "optical (SVD: two meshes and attenuators)", "class": "Supported with restrictions",
                     "constraint": f"output scaled by 1/{s.max():.4g} (attenuators cannot amplify)", "evidence": "optisim P13.1 meshes"})
    rows.append({"substrate": "analogue (summing amplifiers)", "class": "Approximate" if np.allclose(M.imag, 0) else "Not realisable under stated constraints",
                 "constraint": "component tolerance; real entries only", "evidence": "anasim P11"})
    if np.allclose(M.imag, 0):
        worst = max(gear_ratio(abs(x))[1] for x in M.real.flat if x != 0) if np.any(M.real != 0) else 0.0
        too_big = np.abs(M.real).max() > MAX_TEETH / 8
        cls = "Not realisable under stated constraints" if too_big else ("Supported with restrictions" if worst > 0 else "Supported")
        rows.append({"substrate": "mechanical (differentials and gear trains)", "class": cls,
                     "constraint": f"ratios with at most {MAX_TEETH} teeth; worst ratio error {worst:.2e}" + ("; coefficient too large" if too_big else ""),
                     "evidence": "mechsim P10"})
    return rank(rows)


def integer_kernel(task) -> list:
    n, mx = int(task.get("n", 1)), int(task["max_abs"])
    worst = n * mx * mx
    rows = [{"substrate": "digital binary (RV64)", "class": "Supported" if worst < 2 ** 63 else "Not realisable under stated constraints",
             "constraint": f"worst result {worst} within 2^63", "evidence": "P2.1"},
            {"substrate": "digital ternary (xayebt, btblas)", "class": "Supported" if worst <= TERNARY_MAX else "Not realisable under stated constraints",
             "constraint": f"worst result {worst} within (3^32-1)/2", "evidence": "WP-C5 btblas"},
            {"substrate": "analogue (summing amplifiers)", "class": "Approximate", "constraint": "exact integers not guaranteed", "evidence": "anasim P11"},
            {"substrate": "optical (Clements mesh)", "class": "Not realisable under stated constraints", "constraint": "an integer kernel is not a unitary map",
             "evidence": "optisim P13.1"}]
    return rank(rows)


def choose(task: dict) -> list:
    return {"ode": ode, "linear_map": linear_map, "integer_kernel": integer_kernel}[task["kind"]](task)


def main(argv) -> int:
    if not argv:
        print(__doc__)
        return 2
    p = Path(argv[0])
    task = yaml.safe_load(p.read_text())
    res = choose(task)
    out = ROOT / "reports/synthesis" / f"{p.stem}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"task": task, "ranked": res}, indent=1, default=str) + "\n")
    for r in res:
        print(f"{r['class']:<42} {r['substrate']}  ({r.get('constraint') or ''})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
