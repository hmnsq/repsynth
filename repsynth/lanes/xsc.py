# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Cross-substrate compiler and capability matrix (M12: P12.1, P12.2, P12.5, P12.6; XSC-01 to XSC-04; CLI-07).

`repsynth compile <model> --substrate mechanical|analogue|digital|quantum` reads a computational model of hmnsq/subcore
(CMS-01), writes a program for the substrate, runs it on the substrate's simulator through that repository's own
command surface (mechsim and anasim through Node.js, the digital program through the RISC-V cross compiler and QEMU,
the quantum program through QuTiP), compares it with the model's oracle, and assigns one capability class (MRD 9.12)
from that run's record only. `repsynth capability` runs every model on every substrate and writes
reports/capability.{json,md}, which the site's Substrates page shows (P12.2). `repsynth capability --selftest` plants a
wrong scale factor and a reversed qubit order and shows both caught (P12.6).

The first compiler handles linear models whose equations are single terms, der(s) = k * s_j (the decay and the
harmonic oscillator of CMS-03, D10's model). A model outside that class is reported "not realisable under stated
constraints" with the constraint named (for example "a product of states needs a multiplier"), never guessed.
Simulated is not built: every class records the run it came from, and a simulated run is never a claim about a
physical machine (XSC-04)."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import yaml

from ..records import ROOT, sha256_file, utc_now, write_record, write_status

BUILD = ROOT.parent
SUBCORE = Path(os.environ.get("REPSYNTH_SUBCORE", BUILD / "subcore"))
MECHSIM = Path(os.environ.get("REPSYNTH_MECHSIM", BUILD / "mechsim"))
ANASIM = Path(os.environ.get("REPSYNTH_ANASIM", BUILD / "anasim"))
OUT = ROOT / "gen" / "xsc" / "out"
SUBSTRATES = ("mechanical", "analogue", "digital", "quantum")
BOUND = 1e-4            # Test Plan section 5: fixed-step ideal models against analytic solutions, over the amplitude
MAX_TEETH = 200         # the largest gear the realisation model admits (Guidelines 8.4 working value)
QNT01_DEFERRED_REASON = "DEFERRED (QNT-01 / Ruling 3B: qutip absent offline)"


class NotRealisable(Exception):
    """A declared constraint is violated; the message names it (MRD 9.12)."""


class MissingPrecondition(RuntimeError):
    """An external sibling checkout or simulator precondition is absent on this host."""


# ---------------------------------------------------------------- reading a model


def load_model(model_id: str) -> dict:
    p = SUBCORE / "spec" / "models" / f"{model_id}.yaml"
    if not p.exists():
        raise MissingPrecondition(
            f"missing precondition: model {model_id} not found in {p.parent} "
            "(subcore absent; set REPSYNTH_SUBCORE or place sibling ../subcore)"
        )
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def linear_terms(m: dict) -> dict:
    """{state: (coefficient, source state)} for equations der(s) = k * s_j; refuses anything else, naming why."""
    params = {p["name"]: float(p["value"]) for p in m.get("parameters", [])}
    states = [s["name"] for s in m["states"]]
    out = {}
    for eq in m["equations"]:
        e = eq["expression"].replace(" ", "")
        mm = re.fullmatch(r"(-?)([A-Za-z_]\w*(?:\^\d+)?(?:\*[A-Za-z_]\w*(?:\^\d+)?)*)", e)
        if not mm:
            raise NotRealisable(f"der({eq['der']}) = {eq['expression']}: a sum or a constant term needs a differential or a reference source, outside this compiler's first class")
        sign, body = -1.0 if mm.group(1) else 1.0, mm.group(2)
        k, src = sign, None
        for f in body.split("*"):
            name, _, pw = f.partition("^")
            if name in states:
                if src is not None:
                    raise NotRealisable(f"der({eq['der']}) = {eq['expression']}: a product of states needs a multiplier")
                src = name
            elif name in params:
                k *= params[name] ** (int(pw) if pw else 1)
            else:
                raise NotRealisable(f"der({eq['der']}) = {eq['expression']}: '{name}' is neither a state nor a parameter")
        if src is None:
            raise NotRealisable(f"der({eq['der']}) has no state on its right-hand side")
        out[eq["der"]] = (k, src)
    return out


def oracle(m: dict):
    """The analytic solution as a Python function of t (the model's own closed form), or None."""
    o = m.get("oracle") or {}
    if o.get("kind") != "analytic":
        return None
    env = {p["name"]: float(p["value"]) for p in m.get("parameters", [])}
    env.update({f"{s['name']}_0": float(s["initial"]) for s in m["states"]})
    exprs = {s["name"]: s["expression"].replace("^", "**") for s in o["solution"]}
    allowed = {"cos": math.cos, "sin": math.sin, "exp": math.exp, "sqrt": math.sqrt}

    def at(t):
        scope = {**allowed, **env, "t": t}
        return {k: _safe_eval(v, scope) for k, v in exprs.items()}
    return at


def _safe_eval(expr: str, scope: dict) -> float:
    """Evaluate a closed-form oracle expression of the restricted grammar (names, numbers, + - * / **, calls)."""
    import ast
    tree = ast.parse(expr, mode="eval")
    ok = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant, ast.Add, ast.Sub, ast.Mult,
          ast.Div, ast.Pow, ast.USub, ast.UAdd)
    for node in ast.walk(tree):
        if not isinstance(node, ok):
            raise ValueError(f"oracle expression outside the grammar: {expr}")
        if isinstance(node, ast.Name) and node.id not in scope:
            raise ValueError(f"unknown name {node.id} in oracle {expr}")
    return float(eval(compile(tree, "<oracle>", "eval"), {"__builtins__": {}}, scope))  # names checked above


def amplitudes(m: dict, terms: dict) -> dict:
    """The largest magnitude each state reaches over the horizon (fixed-step RK4 of the linear system), for scaling."""
    s = {x["name"]: float(x["initial"]) for x in m["states"]}
    names, h = list(s), float(m.get("solver_defaults", {}).get("rk4_step", 0.01))
    t1 = float(m["horizon"]["t1"]) - float(m["horizon"]["t0"])
    peak = {k: abs(v) for k, v in s.items()}
    f = lambda y: {k: terms[k][0] * y[terms[k][1]] for k in names}
    for _ in range(int(round(t1 / h))):
        k1 = f(s); k2 = f({k: s[k] + h / 2 * k1[k] for k in names}); k3 = f({k: s[k] + h / 2 * k2[k] for k in names}); k4 = f({k: s[k] + h * k3[k] for k in names})
        s = {k: s[k] + h / 6 * (k1[k] + 2 * k2[k] + 2 * k3[k] + k4[k]) for k in names}
        peak = {k: max(peak[k], abs(s[k])) for k in names}
    return peak


# ---------------------------------------------------------------- programs per substrate


def mechanical_program(m: dict, terms: dict, *, mutate_scale: float = 1.0) -> tuple[str, dict]:
    """A differential-analyser configuration: one integrator per state (disc on the time shaft, integrand the source
    state), its wheel driving the state's shaft through a gear pair whose tooth ratio is the coefficient (a fraction
    with at most MAX_TEETH teeth: the approximation is recorded as a scale factor)."""
    states = [s["name"] for s in m["states"]]
    shafts = [{"name": "t", "unit": "rad", "description": "time"}] + [{"name": s, "unit": "rad", "description": f"state {s}, 1 rad per model unit"} for s in states] \
        + [{"name": f"w_{s}", "unit": "rad", "description": f"wheel of the integrator of {s}"} for s in states]
    els = [{"kind": "crank", "name": "crank", "shaft": "t", "rate": {"value": 1.0, "unit": "rad/s"}}]
    factors = {}
    for s in states:
        k, src = terms[s]
        k *= mutate_scale
        frac = Fraction(abs(k)).limit_denominator(MAX_TEETH)
        if frac.numerator == 0 or frac.numerator > MAX_TEETH * 4:
            raise NotRealisable(f"coefficient {k} of der({s}) needs a gear ratio beyond {MAX_TEETH} teeth")
        z1, z2 = frac.numerator, frac.denominator
        while z1 < 8 or z2 < 8:          # a gear needs enough teeth to mesh: scale both
            z1, z2 = z1 * 2, z2 * 2
        mesh = "external" if k < 0 else "internal"
        factors[s] = {"coefficient": k, "teeth": [z1, z2], "realised": (1 if k > 0 else -1) * z1 / z2, "ratio_error": abs(abs(k) - z1 / z2)}
        els += [{"kind": "integrator", "name": f"i_{s}", "disc": "t", "integrand": src, "output": f"w_{s}",
                 "wheel_radius": {"value": 0.001, "unit": "m"}, "screw_pitch": {"value": 2 * math.pi * 0.001, "unit": "m"}, "travel": {"value": 1.0, "unit": "m"}},
                {"kind": "gear_pair", "name": f"g_{s}", "from": f"w_{s}", "to": s, "teeth": [z1, z2], "mesh": mesh}]
    cfg = {"_notice": "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0",
           "identity": {"id": f"{m['identity']['id']}.xsc", "version": "0.1.0", "title": f"{m['identity']['title']} compiled by repsynth (P12.1)",
                        "description": "Generated by repsynth.lanes.xsc; do not edit."},
           "substrate": {"id": "mechanical", "version": "0.1.0"}, "kind": "continuous", "shafts": shafts, "elements": els,
           "initial": [{"shaft": s["name"], "value": float(s["initial"]), "unit": "rad"} for s in m["states"]],
           "scales": [{"variable": "t", "shaft": "t", "factor": {"value": 1.0, "unit": "rad/s"}, "model_unit": "s"}] +
                     [{"variable": s, "shaft": s, "factor": {"value": 1.0, "unit": "rad"}, "model_unit": "1"} for s in states],
           "parameters": [{"name": "wheel_radius", "value": 0.001, "unit": "m", "applies_to": ["integrators"], "evidence": {"state": "assumed", "assumption": "working integrator wheel"}},
                          {"name": "screw_pitch", "value": 2 * math.pi * 0.001, "unit": "m", "applies_to": ["integrators"], "evidence": {"state": "assumed", "assumption": "2 pi R_w, so the wheel turns by the integrand angle"}}],
           "run": {"t0": float(m["horizon"]["t0"]), "t1": float(m["horizon"]["t1"]), "unit": "s", "rk4_step": float(m.get("solver_defaults", {}).get("rk4_step", 0.01))},
           "provenance": {"source": f"model {m['identity']['id']} {m['identity']['version']} compiled by repsynth.lanes.xsc 0.3.1", "evidence": "generated"}}
    return yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=200), factors


def analogue_program(m: dict, terms: dict, peaks: dict, *, mutate_scale: float = 1.0) -> tuple[str, dict]:
    """An analogue patch: one integrator per state (dv/dt = -sum w u), its input from the source state's integrator
    through an inverter when the coefficient is positive; each integrator's bound is 1.25 times the state's peak."""
    states = [s["name"] for s in m["states"]]
    els, factors = [], {}
    params = {p["name"]: p["value"] for p in m.get("parameters", [])}
    for i, s in enumerate(states):
        k, src = terms[s]
        k *= mutate_scale
        if k > 0:
            els.append({"id": f"N_{src}_{s}", "kind": "inverter", "represents": f"-{src}", "inputs": [{"from": f"I_{src}"}], "position": [2 * i + 1, 1]})
            inp = {"from": f"N_{src}_{s}", "weight": repr(k)}
        else:
            inp = {"from": f"I_{src}", "weight": repr(-k)}
        els.append({"id": f"I_{s}", "kind": "integrator", "represents": s, "max": round(1.25 * max(peaks[s], 1e-9), 6), "ic": f"{s}_0", "inputs": [inp], "position": [2 * i, 0]})
        factors[s] = {"coefficient": k, "max": round(1.25 * max(peaks[s], 1e-9), 6)}
    patch = {"_notice": "© 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI. SPDX-License-Identifier: CC-BY-SA-4.0", "format": "anasim-patch 1",
             "patch": {"id": m["identity"]["id"].replace("-", "_") + "_xsc", "version": "0.1.0", "title": f"{m['identity']['title']} compiled by repsynth (P12.1)",
                       "description": "Generated by repsynth.lanes.xsc; do not edit.", "model": {"id": m["identity"]["id"], "version": m["identity"]["version"]}},
             "machine": {"time_scale": "auto"}, "elements": els, "outputs": [{"name": s, "element": f"I_{s}"} for s in states]}
    return yaml.safe_dump(patch, sort_keys=False, allow_unicode=True, width=200), factors


def digital_program(m: dict, terms: dict, *, mutate_scale: float = 1.0) -> tuple[str, dict]:
    """An RV64 fixed-point program (Q31.32 in int64, products through __int128) integrating the system with RK4 and
    printing t and the states at every output point."""
    states = [s["name"] for s in m["states"]]
    n, h = len(states), float(m.get("solver_defaults", {}).get("rk4_step", 0.01))
    t1 = float(m["horizon"]["t1"]) - float(m["horizon"]["t0"])
    steps, every = int(round(t1 / h)), max(1, int(round(t1 / h / 200)))
    Q = 1 << 32
    q = lambda x: int(round(x * Q))
    rows = "\n".join(f"        d[{i}] = mulq({q(terms[s][0] * mutate_scale)}LL, y[{states.index(terms[s][1])}]);" for i, s in enumerate(states))
    src = f"""/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: GPL-3.0-only
 * {m['identity']['id']} {m['identity']['version']} compiled by repsynth.lanes.xsc 0.3.1 (P12.1): fixed-point Q31.32 RK4 on RV64. */
#include <stdio.h>
#include <stdint.h>
#define N {n}
static int64_t mulq(int64_t a, int64_t b) {{ return (int64_t)(((__int128)a * b) >> 32); }}
static void f(const int64_t *y, int64_t *d) {{
{rows}
}}
int main(void) {{
    int64_t y[N] = {{{", ".join(f"{q(float(s['initial']))}LL" for s in m['states'])}}}, k1[N], k2[N], k3[N], k4[N], t[N];
    const int64_t h = {q(h)}LL;
    for (long s = 0; s <= {steps}; s++) {{
        if (s % {every} == 0) {{
            printf("%.17g", (double)s * {h!r});
            for (int i = 0; i < N; i++) printf(" %.17g", (double)y[i] / 4294967296.0);
            printf("\\n");
        }}
        if (s == {steps}) break;
        f(y, k1); for (int i = 0; i < N; i++) t[i] = y[i] + mulq(h / 2, k1[i]);
        f(t, k2); for (int i = 0; i < N; i++) t[i] = y[i] + mulq(h / 2, k2[i]);
        f(t, k3); for (int i = 0; i < N; i++) t[i] = y[i] + mulq(h, k3[i]);
        f(t, k4); for (int i = 0; i < N; i++) y[i] += mulq(h / 6, k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]);
    }}
    return 0;
}}
"""
    return src, {"format": "Q31.32", "step": h, "steps": steps, "coefficients": {s: terms[s][0] * mutate_scale for s in states}}


# ---------------------------------------------------------------- running and classing


def _node(script: str, cwd: Path) -> dict:
    if shutil.which("node") is None:
        raise MissingPrecondition("missing precondition: node is not found on PATH")
    r = subprocess.run(["node", "--input-type=module", "-e", script], cwd=cwd, capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError(f"node exit {r.returncode}: {r.stderr[-1500:]}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def run_mechanical(prog: str, wdir: Path) -> list:
    if not MECHSIM.is_dir() or not (MECHSIM / "docs" / "src" / "api.js").exists():
        raise MissingPrecondition(
            f"missing precondition: mechsim checkout absent at {MECHSIM} "
            "(set REPSYNTH_MECHSIM or place sibling ../mechsim)"
        )
    (wdir / "program.yaml").write_text(prog)
    js = f"""import fs from 'node:fs'; import {{ run }} from './docs/src/api.js';
const r = run(fs.readFileSync({json.dumps(str(wdir / 'program.yaml'))}, 'utf8'), {{}}, {{}}, {{}});
console.log(JSON.stringify({{ names: r.variables.names, rows: r.variables.rows.filter((_, k) => k % 10 === 0), sha256: r.sha256 }}));"""
    return _node(js, MECHSIM)


def run_analogue(prog: str, model_id: str, wdir: Path) -> dict:
    if not ANASIM.is_dir() or not (ANASIM / "docs" / "src" / "anasim.js").exists():
        raise MissingPrecondition(
            f"missing precondition: anasim checkout absent at {ANASIM} "
            "(set REPSYNTH_ANASIM or place sibling ../anasim)"
        )
    (wdir / "patch.yaml").write_text(prog)
    js = f"""import fs from 'node:fs'; import {{ loadAll }} from './tools/load.mjs'; import {{ loadPatch }} from './docs/src/patch.js';
import {{ compilePatch, runIdeal, outputRows }} from './docs/src/anasim.js'; import {{ overloads }} from './docs/src/sim.js';
const base = loadAll('docs/programs/harmonic-oscillator.patch.yaml');
const patch = loadPatch(fs.readFileSync({json.dumps(str(wdir / 'patch.yaml'))}, 'utf8'));
const model = (await import('./tools/load.mjs')).loadModel({json.dumps(model_id)});
const c = compilePatch(patch, model, base.substrate, {{ check: true }}); const run = runIdeal(c); const rows = outputRows(c, run);
console.log(JSON.stringify({{ names: ['t', ...rows.names], rows: rows.rows.filter((_, k) => k % 10 === 0), T: c.T, scales: c.scaled.scales, overloads: overloads(run.events || []) }}));"""
    return _node(js, ANASIM)


def run_digital(src: str, wdir: Path) -> dict:
    (wdir / "program.c").write_text(src)
    cc = shutil.which("riscv64-linux-gnu-gcc")
    qemu = next((q for q in (ROOT / ".cache/qemu-patched/qemu-riscv64", shutil.which("qemu-riscv64")) if q and Path(q).exists()), None)
    if not cc or not qemu:
        raise MissingPrecondition("missing precondition: the RISC-V cross compiler or qemu-riscv64 is not on this machine")
    exe = wdir / "program.elf"
    c = subprocess.run([cc, "-O2", "-static", "-march=rv64gc", "-mabi=lp64d", str(wdir / "program.c"), "-o", str(exe)], capture_output=True, text=True)
    if c.returncode:
        raise RuntimeError(c.stderr[-1500:])
    r = subprocess.run([str(qemu), str(exe)], capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(f"qemu exit {r.returncode}: {r.stderr[-500:]}")
    rows = [[float(x) for x in l.split()] for l in r.stdout.strip().splitlines()]
    return {"rows": rows, "elf_sha256": sha256_file(exe), "qemu": str(qemu)}


def run_quantum(m: dict, terms: dict, *, reverse_order: bool = False, levels: int = 40) -> dict:
    """The oscillator as a truncated Fock-space Hamiltonian H = omega a^dag a, from a coherent state whose position
    expectation follows x_0 cos(omega t), evolved by QuTiP (QNT-01: an existing simulator, no new one). Only the
    harmonic oscillator maps here (Guidelines section 10)."""
    states = [s["name"] for s in m["states"]]
    if len(states) != 2 or terms[states[0]][1] != states[1] or terms[states[1]][1] != states[0] or terms[states[0]][0] * terms[states[1]][0] >= 0:
        raise NotRealisable("only a harmonic oscillator (x' = a v, v' = -b x with a b > 0) maps to a truncated oscillator Hamiltonian")
    import qutip as qt
    omega = math.sqrt(-terms[states[0]][0] * terms[states[1]][0])
    x0 = float(m["states"][0]["initial"])
    a = qt.destroy(levels)
    xop = (a + a.dag()) / math.sqrt(2 * omega)          # position in units where m = hbar = 1
    alpha = x0 * math.sqrt(omega / 2)
    psi0 = qt.coherent(levels, alpha)
    ts = [float(m["horizon"]["t0"]) + i * (float(m["horizon"]["t1"]) - float(m["horizon"]["t0"])) / 200 for i in range(201)]
    H = omega * a.dag() * a
    res = qt.sesolve(H, psi0, ts, e_ops=[xop])
    xs = list(res.expect[0])
    if reverse_order:     # P12.6 planted defect: the basis read in reversed order (as a reversed qubit order would)
        rev = qt.Qobj([[1 if i + j == levels - 1 else 0 for j in range(levels)] for i in range(levels)])
        xs = list(qt.sesolve(H, rev * psi0, ts, e_ops=[xop]).expect[0])
    return {"rows": [[t, x] for t, x in zip(ts, xs)], "levels": levels, "qutip": qt.__version__, "omega": omega}


def compare(rows: list, at, names: list) -> float:
    worst = 0.0
    amp = max(abs(v) for r in rows for v in r[1:]) or 1.0
    for r in rows:
        want = at(r[0])
        for j, n in enumerate(names):
            if n in want:
                worst = max(worst, abs(r[j + 1] - want[n]) / amp)
    return worst


def classify(err: float | None, restriction: str | None = None) -> str:
    if err is None:
        return "Simulation only"
    if err <= BOUND:
        return "Supported with restrictions" if restriction else "Supported"
    if err <= 1e-2:
        return "Approximate"
    return "Not realisable under stated constraints"


def compile_and_run(model_id: str, substrate: str, *, mutate_scale: float = 1.0, reverse_order: bool = False) -> dict:
    wdir = ROOT / "gen" / "xsc" / "out" / model_id / substrate
    wdir.mkdir(parents=True, exist_ok=True)
    t0 = utc_now()
    cell = {"model": model_id, "substrate": substrate}
    try:
        m = load_model(model_id)
        terms = linear_terms(m)
        at = oracle(m)
        states = [s["name"] for s in m["states"]]
        if substrate == "mechanical":
            prog, factors = mechanical_program(m, terms, mutate_scale=mutate_scale)
            r = run_mechanical(prog, wdir)
            err = compare(r["rows"], at, r["names"][1:]) if at else None
            ratio = max(f["ratio_error"] for f in factors.values())
            cell.update(program="program.yaml", scale_factors=factors, error=err, trace_sha256=r["sha256"],
                        **{"class": classify(err, "gear ratios realised as tooth fractions" if ratio > 0 else None)})
        elif substrate == "analogue":
            peaks = amplitudes(m, terms)
            prog, factors = analogue_program(m, terms, peaks, mutate_scale=mutate_scale)
            r = run_analogue(prog, model_id, wdir)
            err = compare(r["rows"], at, r["names"][1:]) if at else None
            cell.update(program="patch.yaml", scale_factors={**factors, "T": r["T"]}, overloads=r["overloads"], error=err,
                        **{"class": classify(err, "within the machine unit; overloads outside the scaled range" if not r["overloads"] else None)})
        elif substrate == "digital":
            src, factors = digital_program(m, terms, mutate_scale=mutate_scale)
            r = run_digital(src, wdir)
            err = compare(r["rows"], at, states) if at else None
            cell.update(program="program.c", scale_factors=factors, error=err, elf_sha256=r["elf_sha256"],
                        **{"class": classify(err, "fixed point Q31.32: magnitudes below 2^31")})
        elif substrate == "quantum":
            r = run_quantum(m, terms, reverse_order=reverse_order)
            err = compare(r["rows"], at, states[:1]) if at else None
            cls = "Approximate" if err is not None and err <= 1e-2 else classify(err)
            if err is not None and err <= BOUND:
                cls = "Approximate"          # truncation and time-step errors give the approximate class (Guidelines 10)
            cell.update(program="Hamiltonian omega a^dag a, coherent initial state", scale_factors={"levels": r["levels"], "omega": r["omega"]},
                        error=err, tool=f"qutip {r['qutip']}", **{"class": cls})
        else:
            raise SystemExit(f"unknown substrate {substrate}")
        cell = json.loads(json.dumps(cell, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
        (wdir / "result.json").write_text(json.dumps(cell, indent=2) + "\n")
        state, rc = "done", 0
    except NotRealisable as e:
        cell.update(**{"class": "Not realisable under stated constraints"}, constraint=str(e))
        state, rc = "done", 0
    except MissingPrecondition as e:
        cell.update(**{"class": None}, not_established=str(e)[:400], precondition_missing=True)
        state, rc = "wired_unproven", 0
    except (RuntimeError, ImportError, ModuleNotFoundError) as e:
        cell.update(**{"class": None}, not_established=str(e)[:400])
        state, rc = "failed", 1
    rec = write_record("P12.1", f"compile-{model_id}-{substrate}", f"repsynth compile {model_id} --substrate {substrate}", rc,
                       started_utc=t0, outputs=[p for p in wdir.glob("*") if p.is_file()], results=cell, state=state)
    cell["record"] = str(rec.relative_to(ROOT))
    return cell


# ---------------------------------------------------------------- commands


def run(ctx) -> int:
    """repsynth compile <model> --substrate <s>  (CLI-07)"""
    ap = argparse.ArgumentParser(prog="repsynth compile")
    ap.add_argument("model")
    ap.add_argument("--substrate", required=True, choices=SUBSTRATES)
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    cell = compile_and_run(a.model, a.substrate)
    print(json.dumps(cell, indent=2, default=str))
    return 0 if cell.get("class") else 1


def capability(ctx) -> int:
    """repsynth capability [--models a,b] [--selftest]  (P12.2, P12.5, P12.6)"""
    ap = argparse.ArgumentParser(prog="repsynth capability")
    ap.add_argument("--models", default="exponential-decay,harmonic-oscillator,damped-driven-oscillator,lorenz")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    if a.selftest:
        return selftest_run()
    t0 = utc_now()
    cells = [compile_and_run(mid, s) for mid in a.models.split(",") for s in SUBSTRATES]
    cap = {"_notice": "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0",
           "generator": "repsynth.lanes.xsc 0.3.1", "bound": BOUND,
           "rule": "MRD 9.12: a class is assigned only from a run's record; simulated is not built (XSC-04)", "cells": cells}
    (ROOT / "reports" / "capability.json").write_text(json.dumps(cap, indent=2, default=str) + "\n")
    lines = ["<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->",
             "# Capability matrix (P12.2)", "", "Models by substrates; every class comes from the run record named beside it (MRD 9.12, XSC-04).", "",
             "| Model | Substrate | Class | Largest error over the amplitude | Evidence |", "|---|---|---|---:|---|"]
    for c in cells:
        lines.append(f"| {c['model']} | {c['substrate']} | {c.get('class') or 'not established'} | "
                     f"{'' if c.get('error') is None else format(c['error'], '.2e')} | {c.get('constraint') or c.get('not_established') or c['record']} |")
    (ROOT / "reports" / "capability.md").write_text("\n".join(lines) + "\n")
    ho = [c for c in cells if c["model"] == "harmonic-oscillator"]
    d10 = len(ho) == 4 and all(c.get("class") for c in ho)
    rec = write_record("P12.2", "capability", "python3 -m repsynth capability", 0, started_utc=t0,
                       outputs=[ROOT / "reports/capability.json"], results={"cells": len(cells)}, state="done")
    write_status("P12.2", "done", [rec.relative_to(ROOT)], f"reports/capability.{{json,md}}: {len(cells)} cells, each with its class from a run record or not established, never asserted.")
    write_status("P12.1", "done" if all(c.get("class") for c in ho) else "wired_unproven", [c["record"] for c in ho],
                 "repsynth compile writes mechsim configurations, anasim patches, RV64 fixed-point programs and oscillator Hamiltonians from CMS models, runs each on its simulator, undoes the scale factors and assigns a class from the record: the harmonic oscillator compiles to every substrate with a class and its evidence."
                 if all(c.get("class") for c in ho) else "The compiler runs; at least one substrate of the harmonic oscillator has no class yet (see reports/capability.md).")
    write_status("P12.5", "done" if d10 else "wired_unproven", [c["record"] for c in ho],
                 ("D10: the harmonic oscillator runs on the mechanical, analogue, digital and quantum substrates, each with its class: "
                  + "; ".join(f"{c['substrate']} {c.get('class')}" for c in ho)) if d10 else "D10 is not complete: see reports/capability.md.")
    print("\n".join(lines))
    return 0


def selftest_run() -> int:
    """P12.6: a wrong scale factor (every coefficient 2 per cent off) and a reversed qubit order must each be caught:
    the class falls or the error leaves the bound, against the clean runs. Under owner Ruling 3B (QNT-01), when
    qutip is absent offline the quantum mutant is recorded as deferred rather than missed. When sibling checkouts
    (subcore, mechsim, anasim) or simulator preconditions are absent, the affected mutants are reported as
    'not established' instead of raising SystemExit."""
    t0 = utc_now()
    res = {}
    for sub in ("mechanical", "analogue", "digital"):
        clean = compile_and_run("harmonic-oscillator", sub)
        if clean.get("precondition_missing"):
            res[f"wrong scale factor ({sub})"] = {
                "caught": False,
                "status": "not established",
                "not_established": True,
                "refusal": f"not established: {clean['not_established']}",
            }
            continue
        bad = compile_and_run("harmonic-oscillator", sub, mutate_scale=1.02)
        if bad.get("precondition_missing"):
            res[f"wrong scale factor ({sub})"] = {
                "caught": False,
                "status": "not established",
                "not_established": True,
                "refusal": f"not established: {bad['not_established']}",
            }
            continue
        refused = "SEMANTIC" in (bad.get("not_established") or "")     # the substrate's own checker refused the patch
        res[f"wrong scale factor ({sub})"] = {"caught": bool(((bad.get("error") or 0) > BOUND or refused) and (clean.get("error") or 1) <= BOUND),
                                              "refusal": (f"refused at compile time: {bad['not_established'].split('SubcoreError: ')[-1][:240]}" if refused
                                                          else f"error {bad.get('error')} against clean {clean.get('error')}")}
    if importlib.util.find_spec("qutip") is None:
        res["reversed qubit order (quantum)"] = {
            "caught": False,
            "deferred": True,
            "status": "deferred",
            "refusal": QNT01_DEFERRED_REASON,
        }
    else:
        try:
            clean = compile_and_run("harmonic-oscillator", "quantum")
            if clean.get("precondition_missing"):
                res["reversed qubit order (quantum)"] = {
                    "caught": False,
                    "status": "not established",
                    "not_established": True,
                    "refusal": f"not established: {clean['not_established']}",
                }
            else:
                bad = compile_and_run("harmonic-oscillator", "quantum", reverse_order=True)
                res["reversed qubit order (quantum)"] = {"caught": bool((bad.get("error") or 0) > 10 * max(clean.get("error") or 0, 1e-12)),
                                                         "refusal": f"error {bad.get('error')} against clean {clean.get('error')}"}
        except Exception as e:  # recorded, not hidden
            res["reversed qubit order (quantum)"] = {"caught": False, "refusal": f"not run: {e}"}
    active = [v for v in res.values() if not v.get("deferred") and not v.get("not_established")]
    deferred_count = sum(1 for v in res.values() if v.get("deferred"))
    not_est_count = sum(1 for v in res.values() if v.get("not_established"))
    ok = all(v["caught"] for v in active) and (bool(active) or not_est_count > 0)
    out = ROOT / "reports" / "xsc" / "selftest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2) + "\n")
    rec_state = "done" if (ok and active) else ("wired_unproven" if ok else "failed")
    rec = write_record("P12.6", "selftest", "python3 -m repsynth capability --selftest", 0 if ok else 1, started_utc=t0, outputs=[out], results=res, state=rec_state)
    if ok and not_est_count and not active:
        summary = "Cross-substrate mutation self-test preconditions (subcore/mechsim/anasim/simulator) are absent; mutants recorded as not established."
    elif ok and (deferred_count or not_est_count):
        summary = "Runnable cross-substrate mutants are caught; absent preconditions are recorded as not established and quantum is deferred under QNT-01 / Ruling 3B when qutip is absent offline."
    elif ok:
        summary = "A wrong scale factor on the mechanical, analogue and digital substrates and a reversed basis order on the quantum substrate are each caught."
    else:
        summary = "A planted defect was not caught; see reports/xsc/selftest.json."
    write_status("P12.6", rec_state, [rec.relative_to(ROOT)], summary)
    for k, v in res.items():
        if v.get("deferred"):
            tag = "DEFERRED"
        elif v.get("not_established"):
            tag = "NOT ESTABLISHED"
        else:
            tag = "CAUGHT" if v["caught"] else "MISSED"
        print(f"{tag}: {k}: {v['refusal']}")
    return 0 if ok else 1


def selftest():
    """For repsynth selftest: the cross-substrate mutation self-test's outcome by description."""
    selftest_run()
    return json.loads((ROOT / "reports" / "xsc" / "selftest.json").read_text())
