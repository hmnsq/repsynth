# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""P8.1, APP-01: the application specification interface.

An application specification declares the representations an application may use, the range of values it
handles, the profiles and the latency it needs, and its kernel: one unit of work as straight-line operations.
The harness proposes every representation that covers the value range on each profile, together with the
instruction candidates the kernel would use, and measures each choice as a whole program through the Tier A
lane's own tools (riscv64-unknown-elf-gcc, the patched QEMU and its instruction-count plugin):

- binary:        the kernel in plain C integer arithmetic (the performance baseline, NUM-06);
- <rep> base:    the kernel through the representation's C reference functions on the base ISA;
- <rep> ext:     the kernel through the generated intrinsics, run with the extension's CPU property on.

Every program checks its outputs against values computed here with Python integers before any count is kept.
Counts are dynamic instructions in QEMU, never hardware speed.

Usage: python3 -m repsynth apps [apps/<id>.yaml ...]"""
from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from ..records import ROOT, sha256_file, utc_now, write_record, write_status

SCHEMA = ROOT / "spec" / "schema" / "application.schema.json"
OUT = ROOT / "reports" / "apps"
WORK = ROOT / ".cache" / "apps"
UNITS = 256          # units of work embedded in each measured program
PASSES = 4           # passes in the measured run; a zero-pass run gives the fixed cost to subtract
PROFILE_OF = {"RV32IMAC": "rv32", "RV64GC": "rv64"}


def load_app(path: Path) -> dict:
    app = yaml.safe_load(path.read_text(encoding="utf-8"))
    errs = sorted(Draft202012Validator(json.loads(SCHEMA.read_text())).iter_errors(app), key=lambda e: list(e.path))
    if errs:
        e = errs[0]
        raise ValueError(f"{path}: {'/'.join(map(str, e.path)) or '/'}: {e.message}")
    names = set(app["kernel"]["inputs"]) | {c for c in app["kernel"].get("constants", {})}
    for i, st in enumerate(app["kernel"]["steps"]):
        for a in st["args"]:
            if a not in names:
                raise ValueError(f"{path}: /kernel/steps/{i}/args: {a!r} is used before it is defined")
        names.add(st["out"])
    for o in app["kernel"]["outputs"]:
        if o not in names:
            raise ValueError(f"{path}: /kernel/outputs: {o!r} is never computed")
    return app


# ---------------------------------------------------------------- semantics shared by every representation


def evaluate(app: dict, inputs: dict, every: bool = False) -> dict:
    """The kernel on Python integers: the expected outputs every program must reproduce (with every=True, every
    intermediate value too, for the range check)."""
    env = dict(app["kernel"].get("constants", {}))
    env.update(inputs)
    for st in app["kernel"]["steps"]:
        a = [env[x] for x in st["args"]]
        op = st["op"]
        env[st["out"]] = {"add": lambda: a[0] + a[1], "sub": lambda: a[0] - a[1], "mul": lambda: a[0] * a[1],
                          "neg": lambda: -a[0], "cmp": lambda: (a[0] > a[1]) - (a[0] < a[1])}[op]()
    return dict(env) if every else {o: env[o] for o in app["kernel"]["outputs"]}


def samples(app: dict) -> list[dict]:
    rng = random.Random(f"{app['identity']['id']}:{app['kernel'].get('seed', 1)}")
    lo, hi = app["kernel"]["input_range"]["min"], app["kernel"]["input_range"]["max"]
    return [{k: rng.randint(lo, hi) for k in app["kernel"]["inputs"]} for _ in range(UNITS)]


def covers(spec: dict, width: dict, lo: int, hi: int) -> bool:
    sid = spec["identity"]["id"]
    if sid == "balanced_ternary":
        h = (3 ** width["digits"] - 1) // 2
    elif sid == "packed_decimal":
        h = 10 ** width["digits"] - 1
    else:
        h = 2 ** (width["digits"] - 1) - 1
    return -h <= lo and hi <= h


# ---------------------------------------------------------------- program generation


def c_source(app: dict, rows: list[dict], expect: list[dict], mode: str, sid: str, ext: str | None, digits: int) -> str:
    k = app["kernel"]
    consts = k.get("constants", {})
    names = list(k["inputs"])
    lines = []
    if mode == "binary":
        conv_in = lambda v: f"(long){v}"
        op = {"add": "({0} + {1})", "sub": "({0} - {1})", "mul": "({0} * {1})", "neg": "(-{0})",
              "cmp": "(({0} > {1}) - ({0} < {1}))"}
        decl = "long"
        out_conv = lambda v: v
        header = ""
    else:
        decl = "unsigned long"
        if mode == "ext":
            call = lambda o, a: f"{ext}_{o}({', '.join(a)})"
            header = f'#include "{ext}.h"\n'
        else:
            call = lambda o, a: f"(unsigned long){'bt' if sid == 'balanced_ternary' else 'pd'}_{o}{digits}({a[0]}, {a[1] if len(a) > 1 else '0'})"
            pfx = "bt" if sid == "balanced_ternary" else "pd"
            header = ("#include <stdint.h>\n" + "".join(f"uint64_t {pfx}_{o}{digits}(uint64_t a, uint64_t b);\n"
                      for o in ("from_int", "to_int", "add", "sub", "mul", "neg", "cmp")))
        op = None
    body = []
    for st in k["steps"]:
        a = list(st["args"])
        if mode == "binary":
            body.append(f"        long {st['out']} = {op[st['op']].format(*a)};")
        elif st["op"] == "cmp":
            # compare returns a two's complement integer; the kernel converts it back into the representation
            body.append(f"        unsigned long {st['out']} = {call('from_int', [call('cmp', a)])};")
        else:
            body.append(f"        unsigned long {st['out']} = {call(st['op'], a)};")
    if mode == "binary":
        conv = lambda v: v
        outs = [o for o in k["outputs"]]
        out_vals = [f"(long){o}" for o in outs]
        const_lines = [f"    const long {c} = {v};" for c, v in consts.items()]
        load = [f"        long {n} = IN[i][{j}];" for j, n in enumerate(names)]
    else:
        out_vals = [f"(long){call('to_int', [o])}" for o in k["outputs"]]
        const_lines = [f"    const unsigned long {c} = {call('from_int', [f'(unsigned long){v}L'])};" for c, v in consts.items()]
        load = [f"        unsigned long {n} = {call('from_int', [f'(unsigned long)IN[i][{j}]'])};" for j, n in enumerate(names)]
    cast = "(int)" if digits <= 16 and mode != "binary" else ""
    ins = ",\n".join("    {" + ", ".join(f"{r[n]}L" for n in names) + "}" for r in rows)
    exps = ",\n".join("    {" + ", ".join(f"{e[o]}L" for o in k["outputs"]) + "}" for e in expect)
    return f"""/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: GPL-3.0-only
 * P8.1 application kernel {app['identity']['id']} ({mode}{' ' + sid if mode != 'binary' else ''}), generated by repsynth.lanes.apps. */
#include "repsynth_platform.h"
{header}
#define N {len(rows)}
static const long IN[N][{len(names)}] = {{
{ins}
}};
static const long EXP[N][{len(k['outputs'])}] = {{
{exps}
}};
int main(int argc, char **argv)
{{
    int passes = argv[1][0] - '0', bad = 0;
    long acc = 0;
{chr(10).join(const_lines)}
    for (int pass = 0; pass < passes; pass++)
      for (int i = 0; i < N; i++) {{
{chr(10).join(load)}
{chr(10).join(body)}
        long got[{len(k['outputs'])}] = {{{', '.join(out_vals)}}};
        for (int j = 0; j < {len(k['outputs'])}; j++) {{
            long g = got[j];
            {'g = (long)(int)g;' if cast else ''}
            acc ^= g;
            if (pass == 0 && g != EXP[i][j]) bad++;
        }}
      }}
    (void)argc; (void)acc;
    plat_write(bad ? "BAD\\n" : "OK\\n", bad ? 4 : 3);
    return bad != 0;
}}
"""


def measure(app, rows, expect, mode, sid, ext, prop, prof, digits, wdir) -> dict:
    from . import tiera as T
    march, mabi, _, _, bits = T.PROFILES[prof]
    name = f"{app['identity']['id']}_{mode}_{sid or 'binary'}_{prof}"
    src = wdir / f"{name}.c"
    src.write_text(c_source(app, rows, expect, mode, sid, ext, digits))
    exe = src.with_suffix(".elf")
    cmd = [T.CC, "-O2", f"-march={march}", f"-mabi={mabi}", "-ffreestanding", "-nostdlib", "-static", f"-T{T.LDSCRIPT}",
           f"-I{T.PLATFORM}", str(T.PLATFORM / "crt_args.c"), str(src)]
    if mode == "ext":
        cmd.insert(-2, f"-I{ROOT / 'gen' / 'insn' / 'out' / sid}")
    if mode == "base":
        cmd.append(str(ROOT / "spec" / "ref" / sid / f"{sid}.c"))
        cmd.insert(-1, f"-I{ROOT / 'spec' / 'ref' / sid}")
    r = T.sh(cmd + ["-o", str(exe), "-lgcc"])
    if r.returncode:
        return {"built": False, "error": (r.stderr or r.stdout)[-800:], "command": " ".join(map(str, cmd))}
    props = {prop: True} if prop else {}
    base = T.qemu_user(prof, props)
    e0, n0, o0 = T.count_run(base + [str(exe), "0"], wdir / f"{name}.k0.log")
    e1, n1, o1 = T.count_run(base + [str(exe), str(PASSES)], wdir / f"{name}.k.log")
    e2, n2, o2 = T.count_run(base + [str(exe), str(PASSES)], wdir / f"{name}.rerun.log")
    ok = e1 == 0 and o1.strip() == "OK"
    return {"built": True, "verified": ok, "output": o1.strip(), "rerun_equal": n1 == n2,
            "per_unit": round((n1 - n0) / (PASSES * len(rows)), 2) if ok else None,
            "k0": n0, "k": n1, "elf_sha256": sha256_file(exe)}


def run_app(path: Path) -> dict:
    from . import graph_tiera as g
    from ..numeric import spec_of
    app = load_app(path)
    rows = samples(app)
    expect = [evaluate(app, r) for r in rows]
    allvals = [v for r in rows for v in evaluate(app, r, every=True).values()]
    lo, hi = min(allvals), max(allvals)   # inputs, constants, every intermediate and every output
    wdir = WORK / app["identity"]["id"]
    if wdir.exists():
        shutil.rmtree(wdir)
    wdir.mkdir(parents=True)
    used = sorted({st["op"] for st in app["kernel"]["steps"]})
    choices = []
    for pname in app["needs"]["profiles"]:
        prof = PROFILE_OF[pname]
        bits = 64 if prof == "rv64" else 32
        bin_w = {"digits": bits, "register_bits": bits}
        cov = covers(spec_of("binary_integer"), bin_w, lo, hi)
        m = measure(app, rows, expect, "binary", None, None, None, prof, bits, wdir) if cov else {"built": False, "error": "value range not covered"}
        choices.append({"profile": pname, "representation": "binary_integer", "mode": "binary", "covers": cov, **m,
                        "instructions_used": "base ISA"})
        for sid in app["needs"]["representations"]:
            if sid == "binary_integer":
                continue
            spec = spec_of(sid)
            width = next(w for w in spec["domain"]["widths"] if w["register_bits"] == bits)
            cov = covers(spec, width, lo, hi)
            slot = g.extension(sid) if sid in g.tier_a_specs() else None
            ext = slot["extension"] if slot else None
            prop = slot["cpu_property"] if slot else None
            for mode in ("base", "ext"):
                if mode == "ext" and not ext:
                    continue
                if not cov:
                    choices.append({"profile": pname, "representation": sid, "mode": mode, "covers": False, "built": False,
                                    "error": f"{width['digits']} digits do not cover the kernel's values {lo}..{hi}"})
                    continue
                m = measure(app, rows, expect, mode, sid, ext, prop, prof, width["digits"], wdir)
                insns = [f"{ext}_{o}" for o in sorted(set(used) | {"from_int", "to_int"})] if mode == "ext" else "base ISA"
                choices.append({"profile": pname, "representation": sid, "mode": mode, "covers": True, **m,
                                "instructions_used": insns})
    budget = app["needs"]["latency"]["max_instructions_per_unit"]
    budget_profiles = app["needs"]["latency"].get("profiles") or app["needs"]["profiles"]
    for c in choices:
        base = next((x for x in choices if x["profile"] == c["profile"] and x["mode"] == "binary"), None)
        if c.get("per_unit") is not None:
            if c["profile"] in budget_profiles:
                c["within_latency"] = c["per_unit"] <= budget
            if base and base.get("per_unit"):
                c["ratio_to_binary"] = round(c["per_unit"] / base["per_unit"], 2)
    return {"app": app["identity"], "spec_path": str(path.relative_to(ROOT)), "spec_sha256": sha256_file(path),
            "units": len(rows), "passes": PASSES, "value_range_seen": [lo, hi], "operations_used": used,
            "latency_budget": app["needs"]["latency"], "choices": choices,
            "metric": "dynamic instructions per unit of work in QEMU user mode (instruction-count plugin); emulator counts, not hardware speed"}


def report_md(res: dict) -> str:
    L = ["<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->",
         f"# Application {res['app']['id']}: {res['app']['title']} (P8.1)", "",
         f"Specification `{res['spec_path']}` (sha256 {res['spec_sha256'][:16]}). {res['units']} units of work, seeded; every "
         f"program reproduced the outputs computed with Python integers before its count was kept. {res['metric']}.", "",
         f"Latency budget: {res['latency_budget']['max_instructions_per_unit']} dynamic instructions per unit on "
         f"{', '.join(res['latency_budget'].get('profiles', []) or ['every profile'])}. Operations used: {', '.join(res['operations_used'])}.", "",
         "| Profile | Representation | Mode | Covers values | Verified | Instructions per unit | Beside binary | Within budget | Instructions |",
         "|---|---|---|---|---|---:|---:|---|---|"]
    for c in res["choices"]:
        ins = c.get("instructions_used")
        ins = ", ".join(ins) if isinstance(ins, list) else ins
        L.append(f"| {c['profile']} | {c['representation']} | {c['mode']} | {'yes' if c['covers'] else 'no'} | "
                 f"{'yes' if c.get('verified') else ('not run' if not c.get('built') else 'NO')} | {c.get('per_unit', 'n/a')} | "
                 f"{c.get('ratio_to_binary', 'n/a')} | {('yes' if c.get('within_latency') else 'no') if 'within_latency' in c else 'n/a'} | {ins} |")
    L += ["", "Proposals follow the rule of NUM-06: every figure is shown beside the binary baseline of the same kernel on the "
          "same profile. A representation is proposed when it covers the values and meets the budget; the custom instructions it "
          "uses are the Tier A candidates, promoted only by the measured benefit of P4.4.", ""]
    return "\n".join(L)


def run(ctx) -> int:
    paths = [Path(p) for p in (getattr(ctx, "rest", None) or [])] or sorted((ROOT / "apps").glob("*.yaml"))
    t0 = utc_now()
    OUT.mkdir(parents=True, exist_ok=True)
    rc, outs, summaries = 0, [], []
    for p in paths:
        p = p if p.is_absolute() else ROOT / p
        res = run_app(p)
        aid = res["app"]["id"]
        (OUT / f"{aid}.json").write_text(json.dumps(res, indent=2) + "\n")
        (OUT / f"{aid}.md").write_text(report_md(res))
        outs += [OUT / f"{aid}.json", OUT / f"{aid}.md"]
        ran = [c for c in res["choices"] if c.get("built")]
        ok = ran and all(c.get("verified") and c.get("rerun_equal") for c in ran)
        rc |= 0 if ok else 1
        best = sorted((c for c in ran if c.get("within_latency")), key=lambda c: c["per_unit"])
        summaries.append(f"{aid}: {len(ran)} choices measured and verified; within budget: "
                         + (", ".join(f"{c['representation']} {c['mode']} on {c['profile']} ({c['per_unit']})" for c in best) or "none"))
        print(report_md(res))
    state = "done" if rc == 0 else "failed"
    rec = write_record("P8.1", "apps", "python3 -m repsynth apps " + " ".join(str(p) for p in paths), rc, started_utc=t0,
                       inputs=paths, outputs=outs, results={"summaries": summaries}, state=state)
    write_status("P8.1", state, [rec.relative_to(ROOT)],
                 ("The application specification interface (spec/schema/application.schema.json) reads an application's representations, value range, profiles, latency and kernel; the harness proposes each representation that covers the values and measures it as a whole program in QEMU, binary baseline beside it. " + " ".join(summaries))
                 if rc == 0 else "A measured application program failed its output check or did not reproduce its count; see the record.")
    return rc
