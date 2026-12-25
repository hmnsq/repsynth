# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The GitHub Pages site (docs/), generated from the tree's own records, never written by hand.

Pages: index, status (packet states, evidence and measured resources), isa (allocation ledger, generated
.insn macros, benefit and promotion, binary baseline), numbers (the C reference functions compiled to
WebAssembly, checked in the page by an independent BigInt implementation of each specification), and
substrates (the simulators' sites and the capability matrix, which shows only classes that a run recorded).

Every page is static and works from GitHub Pages or straight from disk (file://): data and WebAssembly are
embedded as classic scripts (no fetch, no module loading), so a phone opens them offline (GLB-03, WEB-01).
The page set and style follow the site received on 6 November (origin/received-2026-11-06/repsynth-pages.zip)."""
from __future__ import annotations

import base64
import csv
import html
import json
from pathlib import Path

from . import NOTICE, __version__
from .records import ROOT

REPO_URL = "https://github.com/hmnsq/repsynth"
SIMULATORS = [("hmnsq/subcore", "https://hmnsq.github.io/subcore/", "The shared web core: schemas, expression grammar, units, integrators, seeded generator, traces"),
              ("hmnsq/mechsim", "https://hmnsq.github.io/mechsim/", "The mechanical computer: gears, differentials, wheel-and-disc integrators, detent adders"),
              ("hmnsq/anasim", "https://hmnsq.github.io/anasim/", "The analogue computer: integrators, summers, coefficients, scaling and overloads")]

CSS = r"""/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: GPL-3.0-only */
:root{--bg:#0f1419;--surface:#1a2332;--border:#2d3a4d;--text:#e7ecf3;--muted:#9aa9c0;--accent:#5b9dff;--ok:#86efac;--okbg:#14532d;
--warn:#fcd34d;--warnbg:#422006;--bad:#fca5a5;--badbg:#5a1414;--nb:#94a3b8;--nbbg:#1e293b;--code:#0b1220;--radius:10px;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans",sans-serif}
@media (prefers-color-scheme:light){:root{--bg:#f7f8fa;--surface:#fff;--border:#d6dbe3;--text:#14181f;--muted:#566275;--accent:#1d5fd1;
--ok:#14532d;--okbg:#dcfce7;--warn:#713f12;--warnbg:#fef3c7;--bad:#7f1d1d;--badbg:#fee2e2;--nb:#334155;--nbbg:#e2e8f0;--code:#f1f4f8}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);line-height:1.5}
a{color:var(--accent)}a:focus-visible,button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
header{border-bottom:1px solid var(--border);padding:.8rem 1rem;display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;justify-content:space-between;background:var(--surface);position:sticky;top:0;z-index:10}
header h1{margin:0;font-size:1.1rem;font-weight:650}header h1 span{color:var(--accent)}
nav{display:flex;flex-wrap:wrap;gap:.2rem .9rem}nav a{color:var(--muted);font-size:.92rem;text-decoration:none;padding:.2rem 0}nav a.active,nav a:hover{color:var(--text)}
main{max-width:1100px;margin:0 auto;padding:1rem}
.hero h2{margin:.2rem 0 .4rem;font-size:1.5rem}.hero p{margin:0 0 1rem;color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:1rem}
.card{display:block;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:1rem;color:var(--text);text-decoration:none}
a.card:hover{border-color:var(--accent)}.card h3{margin:0 0 .35rem;font-size:1rem}.card p{margin:0;color:var(--muted);font-size:.9rem}
.badge{display:inline-block;font-size:.74rem;padding:.12rem .5rem;border-radius:999px;font-weight:650;white-space:nowrap}
.done{background:var(--okbg);color:var(--ok)}.wired_unproven{background:var(--warnbg);color:var(--warn)}.failed{background:var(--badbg);color:var(--bad)}.not_built{background:var(--nbbg);color:var(--nb)}
.tablewrap{overflow-x:auto;border:1px solid var(--border);border-radius:var(--radius);background:var(--surface)}
table{width:100%;border-collapse:collapse;font-size:.88rem}th,td{text-align:left;padding:.5rem .6rem;border-bottom:1px solid var(--border);vertical-align:top}
th{color:var(--muted);font-weight:600;position:sticky;top:0;background:var(--surface)}td.num{text-align:right;font-variant-numeric:tabular-nums}
pre,code,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
pre{background:var(--code);border:1px solid var(--border);border-radius:var(--radius);padding:.8rem;font-size:.82rem;overflow:auto}
button,select,input{background:var(--surface);color:var(--text);border:1px solid var(--border);border-radius:6px;padding:.45rem .7rem;font:inherit}
button{cursor:pointer}button:hover{border-color:var(--accent)}input{min-width:0}
.row{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.6rem 0}.row label{display:flex;flex-direction:column;gap:.2rem;font-size:.85rem;color:var(--muted)}
.counts{display:flex;flex-wrap:wrap;gap:.5rem;margin:.5rem 0 1rem}.muted{color:var(--muted)}.ok{color:var(--ok)}.bad{color:var(--bad)}
.notices{margin-top:2rem;padding-top:1rem;border-top:1px solid var(--border);color:var(--muted);font-size:.8rem}
footer{text-align:center;color:var(--muted);font-size:.78rem;padding:1.5rem}
.trits{letter-spacing:.08em;word-break:break-all}
"""

PAGES = [("index.html", "Overview"), ("status.html", "Status"), ("numbers.html", "Numbers"), ("isa.html", "Instructions"),
         ("substrates.html", "Substrates")]


def _page(name: str, title: str, hero: str, body: str, script: str, extra_scripts=("data/site-data.js",)) -> str:
    active_cls = ' class="active" aria-current="page"'
    nav = "".join(f'<a href="{f}"{active_cls if f == name else ""}>{t}</a>' for f, t in PAGES)
    scripts = "".join(f'<script src="{s}"></script>' for s in extra_scripts)
    return f"""<!DOCTYPE html>
<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · repsynth</title>
<link rel="stylesheet" href="assets/style.css">
</head>
<body>
<header><h1>rep<span>synth</span></h1><nav aria-label="Pages">{nav}</nav></header>
<main>
<div class="hero">{hero}</div>
{body}
<div class="notices"><p>{html.escape(NOTICE).replace(chr(10), '<br>')}</p>
<p>Generated by <code>repsynth report</code> {__version__} from the repository's run records; never edited by hand. Simulated is not built; emulator counts are not hardware speed.</p></div>
</main>
<footer>repsynth {__version__} · <a href="{REPO_URL}">source</a></footer>
{scripts}
<script>
"use strict";
const D = window.REPSYNTH;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
{script}
</script>
</body>
</html>
"""


# ---------------------------------------------------------------- data


def _packets(root: Path):
    with open(root / "plan" / "packets.csv", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if not r["id"].startswith("#")]


def _latest_resources(root: Path) -> dict:
    """The measured resources of each packet's latest measured record, and of each iteration step (PRF-01)."""
    out = {}
    for f in sorted((root / "records").glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "resources" in d:
            import re
            entry = {**{k: d["resources"].get(k) for k in ("wall_time_s", "peak_memory_mb", "peak_disk_mb")},
                     "record": str(f.relative_to(root)), "step": d.get("step"), "command": d.get("command", "")[:160]}
            named = set(re.findall(r"\bP\d+\.\d+\b", d.get("command", "")))
            if d["packet"].startswith("run-") and named:
                # an iteration step that ran these packets' acceptance; its measure covers all of them together
                for pk in named:
                    out[pk] = {**entry, "shared_with": sorted(named - {pk})}
            else:
                out[d["packet"]] = entry
    return out


def collect(root: Path = ROOT) -> dict:
    from .numeric import SPECS, spec_of
    from .spec import spec_sha256
    statuses = {}
    for p in (root / "reports" / "status").glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            statuses[d["packet"]] = d
        except (OSError, ValueError, KeyError):
            continue
    packets = []
    for r in _packets(root):
        s = statuses.get(r["id"], {})
        packets.append({"id": r["id"], "milestone": r["milestone"], "repository": r["repository"], "title": r["title"],
                        "accepted_when": r["accepted_when"], "state": s.get("state", "not_built"),
                        "summary": s.get("summary", "No status file: nothing has been run for this packet in this repository."),
                        "evidence": s.get("evidence", []), "blocked_by": s.get("blocked_by", [])})
    numeric = {}
    for sid in SPECS:
        sp = spec_of(sid, root)
        enc = sp["encoding"]
        active = enc.get("active")
        numeric[sid] = {"title": sp["identity"]["title"], "version": sp["identity"]["version"], "sha256": spec_sha256(sp),
                        "widths": sp["domain"]["widths"], "statement": sp["semantics"]["statement"],
                        "ops": [{"name": o["name"], "arity": o["arity"], "meaning": o["meaning"],
                                 "symbol": o["reference"]["symbol_pattern"], "candidate": o["candidate"]} for o in sp["operations"]],
                        "encoding": {"active": active, **(enc.get("encodings", {}).get(active, {}))}}
    ledger = []
    for f in sorted((root / "ledger" / "allocations").glob("*/*.yaml")):
        import yaml
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        ledger.append({k: d.get(k) for k in ("spec", "op", "extension", "mnemonic", "format", "opcode_space", "opcode", "funct3", "funct7", "match", "mask", "allocated_in")})
    def _json(rel):
        p = root / rel
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    insn = {}
    for f in sorted((root / "gen" / "insn" / "out").glob("*/*.h")):
        insn[f.parent.name] = f.read_text(encoding="utf-8")
    cap = _json("reports/capability.json")
    return {"version": __version__, "notice": NOTICE, "repo": REPO_URL, "packets": packets,
            "resources": _latest_resources(root), "numeric": numeric, "ledger": ledger,
            "promotion": _json("reports/promotion/promotion.json"), "baseline": _json("reports/baseline/baseline.json"),
            "insn_headers": insn, "capability": cap, "simulators": SIMULATORS}


def _wasm_js(root: Path) -> str:
    from .numeric import SPECS
    from . import software
    parts = []
    for sid in SPECS:
        w = root / "out" / "software" / sid / f"{sid}.wasm"
        if not w.exists():
            software.build_wasm(sid, root)
        parts.append(f'"{sid}":"{base64.b64encode(w.read_bytes()).decode()}"')
    return ("// Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: GPL-3.0-only\n"
            "// The C reference functions of each numeric specification, compiled to WebAssembly by clang from\n"
            "// spec/ref/<id>/ (one semantic source, SPC-03); embedded so the page works from file:// too.\n"
            "window.REPSYNTH_WASM={" + ",".join(parts) + "};\n")


# ---------------------------------------------------------------- pages


INDEX = r"""
const counts = {};
for (const p of D.packets) counts[p.state] = (counts[p.state] || 0) + 1;
document.getElementById("counts").innerHTML = ["done","wired_unproven","failed","not_built"].map(s =>
  `<span class="badge ${s}">${s.replace("_"," ")}: ${counts[s] || 0}</span>`).join("") + ` <span class="muted">of ${D.packets.length} packets in this repository's plan</span>`;
"""

STATUS = r"""
const states = ["all","done","wired_unproven","failed","not_built"];
const sel = document.getElementById("state"), q = document.getElementById("q"), tb = document.querySelector("#t tbody");
sel.innerHTML = states.map(s => `<option value="${s}">${s.replace("_"," ")}</option>`).join("");
function fmt(r) { if (!r) return '<span class="muted">not measured</span>';
  return `${r.wall_time_s ?? "?"} s<br>${r.peak_memory_mb ?? "?"} MB memory<br>${r.peak_disk_mb ?? "?"} MB disk` +
    (r.shared_with && r.shared_with.length ? `<br><span class="muted">one run step with ${esc(r.shared_with.join(", "))}</span>` : ""); }
function draw() {
  const s = sel.value, t = q.value.toLowerCase();
  const rows = D.packets.filter(p => (s === "all" || p.state === s) && (!t || (p.id + " " + p.title + " " + p.summary + " " + p.milestone).toLowerCase().includes(t)));
  tb.innerHTML = rows.map(p => `<tr><td class="mono">${esc(p.id)}</td><td>${esc(p.title)}<br><span class="muted">${esc(p.milestone)}</span></td>
    <td><span class="badge ${p.state}">${p.state.replace("_"," ")}</span></td>
    <td>${esc(p.summary)}${p.blocked_by.length ? `<br><span class="muted">Blocked by: ${esc(p.blocked_by.join(", "))}</span>` : ""}
      <details><summary class="muted">Accepted when</summary>${esc(p.accepted_when)}</details>
      ${p.evidence.length ? `<details><summary class="muted">Evidence</summary>${p.evidence.map(e => `<a href="${D.repo}/blob/main/${esc(e)}">${esc(e)}</a>`).join("<br>")}</details>` : ""}</td>
    <td>${fmt(D.resources[p.id])}</td></tr>`).join("");
  document.getElementById("n").textContent = `${rows.length} of ${D.packets.length} packets`;
}
sel.onchange = draw; q.oninput = draw; draw();
"""

ISA = r"""
const L = D.ledger;
document.querySelector("#ledger tbody").innerHTML = L.map(a => `<tr><td class="mono">${esc(a.mnemonic)}</td><td>${esc(a.spec)}.${esc(a.op)}</td>
  <td>${esc(a.opcode_space)}</td><td class="num">${a.funct3}</td><td class="num">${a.funct7}</td><td class="mono">${esc(a.match)}</td><td class="mono">${esc(a.mask)}</td><td>${esc(a.allocated_in)}</td></tr>`).join("");
const P = D.promotion;
if (P) {
  document.getElementById("rule").textContent = P.threshold;
  document.querySelector("#prom tbody").innerHTML = P.rows.map(r => {
    const key = r.spec + "." + r.op, pr = (P.promotion[key] || {});
    const b = r.binary_baseline_ref && r.binary_baseline_ref.insns_per_op;
    return `<tr><td>${esc(key)}</td><td>${esc(r.profile)}</td><td class="num">${b ?? "n/a"}</td><td class="num">${r.base_isa_ref.insns_per_op}</td>
      <td class="num">${r.extension.insns_per_op}</td><td class="num">${r.ratio_base_over_extension}</td><td>${pr.promoted ? '<span class="badge done">promoted</span>' : '<span class="badge not_built">kept</span>'}</td></tr>`; }).join("");
} else document.getElementById("promwrap").innerHTML = '<p class="muted">No benefit measurement recorded yet (P4.4).</p>';
const B = D.baseline;
if (B) {
  const w = {};
  for (const r of B.rows) { (w[r.workload] = w[r.workload] || {suite: r.suite})[r.profile] = r; }
  document.getElementById("metric").textContent = B.metric;
  document.querySelector("#base tbody").innerHTML = Object.entries(w).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v.suite)}</td>
    ${["RV32IMAC","RV64GC"].map(p => `<td class="num">${v[p] ? v[p].insns.toLocaleString("en") + (v[p].reproduced ? "" : " (not reproduced)") : "n/a"}</td>`).join("")}</tr>`).join("");
} else document.getElementById("basewrap").innerHTML = '<p class="muted">No baseline recorded yet (P4.13).</p>';
document.getElementById("insn").textContent = Object.entries(D.insn_headers).map(([k, v]) => "/* " + k + " */\n" + v).join("\n\n") || "No generated header yet.";
"""

SUBSTRATES = r"""
document.getElementById("sims").innerHTML = D.simulators.map(([repo, url, text]) =>
  `<a class="card" href="${esc(url)}"><h3>${esc(repo)}</h3><p>${esc(text)}</p></a>`).join("");
const C = D.capability;
const el = document.getElementById("cap");
if (!C || !C.cells || !C.cells.length) {
  el.innerHTML = '<p>No capability class is shown, because no cross-substrate run has been recorded yet (P12.1, P12.2). A class appears here only with the run that assigned it (XSC-04).</p>';
} else {
  el.innerHTML = '<div class="tablewrap"><table><thead><tr><th>Model</th><th>Substrate</th><th>Class</th><th>Evidence</th></tr></thead><tbody>' +
    C.cells.map(c => `<tr><td>${esc(c.model)}</td><td>${esc(c.substrate)}</td><td>${esc(c.class)}</td><td class="mono">${esc(c.record)}</td></tr>`).join("") + '</tbody></table></div>';
}
"""

NUMBERS = r"""
const W = {}, mods = {};
async function load(sid) {
  if (mods[sid]) return mods[sid];
  const bin = Uint8Array.from(atob(window.REPSYNTH_WASM[sid]), (c) => c.charCodeAt(0));
  const { instance } = await WebAssembly.instantiate(bin, {});
  return (mods[sid] = instance.exports);
}
const u64 = (v) => BigInt.asUintN(64, v), i64 = (v) => BigInt.asIntN(64, v);
const pow = (b, e) => { let r = 1n; for (let i = 0n; i < e; i++) r *= b; return r; };
// ---------------------------------------------------------------- independent decoders and arithmetic, from the specification
function btDecode(spec, w, n) {      // trits from the spec's code table; null for an invalid code
  const e = spec.encoding, valOf = {};
  for (const [t, code] of Object.entries(e.codes)) valOf[parseInt(code, 2)] = BigInt(t);
  const trits = [];
  for (let i = 0n; i < n; i++) {
    const c = e.layout === "planes" ? Number((((w >> (n + i)) & 1n) << 1n) | ((w >> i) & 1n)) : Number((w >> (2n * i)) & 3n);
    if (!(c in valOf)) return null;
    trits.push(valOf[c]);
  }
  return trits;
}
const btValue = (tr) => tr.reduce((a, t, i) => a + t * pow(3n, BigInt(i)), 0n);
function btReduce(v, n) { const M = pow(3n, n), H = (M - 1n) / 2n; let r = ((v + H) % M + M) % M - H; return r; }
function pdDecode(w, d) {
  const s = Number(w & 0xfn); if (s !== 0xc && s !== 0xd) return null;
  let m = 0n;
  for (let i = d; i >= 1n; i--) { const dig = (w >> (4n * i)) & 0xfn; if (dig > 9n) return null; m = m * 10n + dig; }
  return s === 0xd ? -m : m;
}
function signedOf(a, bits) { a = BigInt.asUintN(bits, a); return a >> BigInt(bits - 1) ? a - (1n << BigInt(bits)) : a; }
function expected(sid, spec, op, a, b, width) {     // the value the result must decode to, or a marker
  const n = BigInt(width.digits), bits = width.register_bits;
  if (sid === "binary_integer") {
    const x = signedOf(a, bits), y = signedOf(b, bits), m = (1n << BigInt(bits));
    const f = { neg: -x, add: x + y, sub: x - y, mul: x * y, cmp: BigInt((x > y) - (x < y)), shl: x << (b % BigInt(bits)), shr: x >> (b % BigInt(bits)) }[op];
    return { kind: "raw", value: ((f % m) + m) % m };
  }
  if (sid === "balanced_ternary") {
    const ta = btDecode(spec, a, n), tb = btDecode(spec, b, n);
    if (op === "from_int") return { kind: "value", value: btReduce(signedOf(a, bits), n) };
    if (op === "cmp") { if (!ta || !tb) return { kind: "raw", value: 2n };
      const cx = btValue(ta), cy = btValue(tb); return { kind: "raw", value: BigInt.asUintN(bits, BigInt((cx > cy) - (cx < cy))) }; }
    if (!ta) return op === "to_int" ? { kind: "raw", value: BigInt.asUintN(bits, -(1n << BigInt(bits - 1))) } : { kind: "invalid" };
    const x = btValue(ta);
    if (op === "to_int") return { kind: "raw", value: BigInt.asUintN(bits, x) };
    if (op === "neg") return { kind: "value", value: btReduce(-x, n) };
    if (op === "shl" || op === "shr") { const k = b % BigInt(bits); if (k >= n) return { kind: "value", value: 0n };
      if (op === "shl") return { kind: "value", value: btReduce(x * pow(3n, k), n) };
      const low = btValue(ta.slice(0, Number(k))); return { kind: "value", value: (x - low) / pow(3n, k) }; }
    if (!tb) return op === "cmp" ? { kind: "raw", value: 2n } : { kind: "invalid" };
    const y = btValue(tb);
    if (op === "cmp") return { kind: "raw", value: BigInt.asUintN(bits, BigInt((x > y) - (x < y))) };
    return { kind: "value", value: btReduce({ add: x + y, sub: x - y, mul: x * y }[op], n) };
  }
  // packed decimal: sign and the low d digits of the magnitude
  const d = n, x = pdDecode(a, d), y = pdDecode(b, d), trunc = (v) => (v < 0n ? -1n : 1n) * ((v < 0n ? -v : v) % pow(10n, d));
  if (op === "from_int") return { kind: "value", value: trunc(signedOf(a, bits)) };
  if (op === "cmp") return (x === null || y === null) ? { kind: "raw", value: 2n } : { kind: "raw", value: BigInt.asUintN(bits, BigInt((x > y) - (x < y))) };
  if (x === null) return { kind: op === "to_int" ? "raw" : "invalid", value: op === "to_int" ? BigInt.asUintN(bits, -(1n << BigInt(bits - 1))) : 0n };
  if (op === "to_int") return { kind: "raw", value: BigInt.asUintN(bits, x) };
  if (op === "neg") return { kind: "value", value: trunc(-x) };
  if (y === null) return op === "cmp" ? { kind: "raw", value: 2n } : { kind: "invalid" };
  if (op === "cmp") return { kind: "raw", value: BigInt.asUintN(bits, BigInt((x > y) - (x < y))) };
  return { kind: "value", value: trunc({ add: x + y, sub: x - y, mul: x * y }[op]) };
}
function decodeWord(sid, spec, w, width) {
  const n = BigInt(width.digits);
  if (sid === "balanced_ternary") { const t = btDecode(spec, w, n); return t ? btValue(t) : null; }
  if (sid === "packed_decimal") return pdDecode(w, n);
  return signedOf(w, width.register_bits);
}
function show(sid, w, width) {
  const hexw = (width.register_bits / 4);
  let s = `<span class="mono">0x${w.toString(16).padStart(hexw, "0")}</span>`;
  if (sid === "balanced_ternary") { const t = btDecode(D.numeric[sid], w, BigInt(width.digits));
    s += t ? `<br><span class="mono trits" title="most significant trit first">${t.slice().reverse().map(x => x === 1n ? "+" : x === -1n ? "−" : "0").join("")}</span>` : "<br>invalid code"; }
  const v = decodeWord(sid, D.numeric[sid], w, width);
  return s + `<br>value: ${v === null ? "none (invalid)" : v.toString()}`;
}
const sidSel = document.getElementById("sid"), wSel = document.getElementById("width"), out = document.getElementById("out");
sidSel.innerHTML = Object.entries(D.numeric).map(([k, v]) => `<option value="${k}">${esc(v.title)}</option>`).join("");
function widths() { const s = D.numeric[sidSel.value]; wSel.innerHTML = s.widths.map((w, i) => `<option value="${i}">${w.digits} digits in ${w.register_bits} bits</option>`).join("");
  document.getElementById("statement").textContent = s.statement;
  document.getElementById("enc").textContent = s.encoding.active ? `Active encoding: ${s.encoding.active}${s.encoding.description ? " (" + s.encoding.description + ")" : ""}. Specification ${sidSel.value} ${s.version}, sha256 ${s.sha256.slice(0, 16)}…` : ""; }
sidSel.onchange = widths; widths();
async function run() {
  const sid = sidSel.value, spec = D.numeric[sid], width = spec.widths[+wSel.value], x = await load(sid);
  const call = (pattern, a, b) => u64(x[pattern.replace("{width}", width.digits)](i64(a), i64(b)));
  let a = BigInt(document.getElementById("a").value || "0"), b = BigInt(document.getElementById("b").value || "0");
  const conv = spec.ops.find(o => o.name === "from_int");
  const wa = conv ? call(conv.symbol, a, 0n) : BigInt.asUintN(width.register_bits, a);
  const wb = conv ? call(conv.symbol, b, 0n) : BigInt.asUintN(width.register_bits, b);
  let rows = `<tr><td>a</td><td colspan="2">${show(sid, wa, width)}</td><td></td></tr><tr><td>b</td><td colspan="2">${show(sid, wb, width)}</td><td></td></tr>`;
  let agree = 0, total = 0;
  for (const op of spec.ops) {
    if (op.name === "from_int") continue;
    const argb = (op.name === "shl" || op.name === "shr") ? (b < 0n ? -b : b) : wb;
    const r = call(op.symbol, wa, argb);
    const e = expected(sid, spec, op.name, wa, argb, width);
    let ok;
    if (e.kind === "raw") ok = (r === e.value);
    else if (e.kind === "invalid") ok = (decodeWord(sid, spec, r, width) === null);
    else ok = (decodeWord(sid, spec, r, width) === e.value);
    total++; if (ok) agree++;
    rows += `<tr><td class="mono">${esc(op.name)}</td><td>${esc(op.meaning)}</td><td>${op.name === "cmp" || op.name === "to_int" ? `<span class="mono">0x${r.toString(16)}</span> = ${signedOf(r, width.register_bits)}` : show(sid, r, width)}</td>
      <td class="${ok ? "ok" : "bad"}">${ok ? "agrees" : "DISAGREES"}</td></tr>`;
  }
  out.innerHTML = `<p>${agree} of ${total} results agree with the page's independent implementation.</p><div class="tablewrap"><table><thead><tr><th>Operation</th><th>Meaning (specification)</th><th>Result of the C reference function, in WebAssembly</th><th>Independent check</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
const fail = (e) => { out.innerHTML = `<p class="bad">Error: ${esc(e.message)}</p>`; };
document.getElementById("go").onclick = () => run().catch(fail);
run().catch(fail);
"""


def build_site(root: Path = ROOT, docs_dir: Path | None = None) -> list[Path]:
    docs = Path(docs_dir) if docs_dir is not None else root / "docs"
    (docs / "assets").mkdir(parents=True, exist_ok=True)
    (docs / "data").mkdir(parents=True, exist_ok=True)
    data = collect(root)
    written = []

    def w(rel, text):
        p = docs / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
        written.append(p)

    w("assets/style.css", CSS)
    w("data/site-data.js", "// Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0\n"
      "// Generated by repsynth report from reports/, records/, ledger/ and spec/. Never edited by hand.\n"
      "window.REPSYNTH=" + json.dumps(data, ensure_ascii=False, sort_keys=True) + ";\n")
    w("data/wasm.js", _wasm_js(root))
    w(".nojekyll", "")
    w("index.html", _page("index.html", "Representation synthesis",
        "<h2>Representation synthesis harness</h2><p>Representations (number systems, encodings, scripts, instruction extensions) are chosen by specification, and the software, instructions and hardware that depend on them are regenerated by existing tools and held to one set of vectors. Binary is the performance baseline; balanced ternary is the representation-change demonstrator.</p>",
        """<div id="counts" class="counts" aria-live="polite"></div>
<div class="grid">
<a class="card" href="status.html"><h3>Status</h3><p>Every packet of the build plan with its state, the evidence behind it and the measured time, memory and disk of its last run.</p></a>
<a class="card" href="numbers.html"><h3>Numbers</h3><p>Balanced ternary, packed decimal and the binary baseline: the C reference functions compiled to WebAssembly, checked live against an independent implementation.</p></a>
<a class="card" href="isa.html"><h3>Instructions</h3><p>The allocation ledger of the RISC-V custom extensions, the generated <code>.insn</code> macros, measured benefit and promotion, and the binary baseline.</p></a>
<a class="card" href="scripts/index.html"><h3>Scripts</h3><p>APCISR's 9-grid model instantiated for a working set of scripts, measured against HarfBuzz and Unicode clusters, with the findings register (M6).</p></a>
<a class="card" href="quantum/index.html"><h3>Quantum</h3><p>A circuit set in OpenQASM 3 run by Qiskit, Qiskit Aer and Panini Q, with the recorded agreement (D11).</p></a>
<a class="card" href="substrates.html"><h3>Substrates</h3><p>The mechanical and analogue computers and the shared web core, and the capability matrix as runs fill it.</p></a>
</div>""", INDEX))
    w("status.html", _page("status.html", "Status",
        "<h2>Status</h2><p>States come from each packet's status file and run records. Done means its acceptance command ran and passed; wired but unproven means the code exists but the acceptance has not run or passed; failed means it ran and failed; not built means nothing ran. Resources are those measured on the build machine for the latest measured run (PRF-01).</p>",
        """<div class="row"><label>State <select id="state"></select></label><label>Search <input id="q" type="search" placeholder="packet, title or text"></label><span id="n" class="muted" aria-live="polite"></span></div>
<div class="tablewrap"><table id="t"><thead><tr><th>Packet</th><th>Title</th><th>State</th><th>Summary</th><th>Last measured run</th></tr></thead><tbody></tbody></table></div>""", STATUS))
    w("isa.html", _page("isa.html", "Instructions",
        "<h2>Instruction extensions</h2><p>Tier A extends RISC-V in the custom opcode space. Encodings are allocated once in the ledger, checked against the RISC-V opcode database and the pinned binutils, and never moved by regeneration (ISA-04). Counts are dynamic instructions in QEMU, not hardware speed.</p>",
        """<h3>Allocation ledger</h3><div class="tablewrap"><table id="ledger"><thead><tr><th>Mnemonic</th><th>Operation</th><th>Space</th><th>funct3</th><th>funct7</th><th>Match</th><th>Mask</th><th>Since</th></tr></thead><tbody></tbody></table></div>
<h3>Benefit and promotion</h3><div id="promwrap"><p class="muted">Rule: <span id="rule"></span>. Dynamic instructions per operation; the binary baseline runs the binary integer reference function on the base ISA.</p>
<div class="tablewrap"><table id="prom"><thead><tr><th>Operation</th><th>Profile</th><th>Binary baseline</th><th>Base ISA</th><th>Extension</th><th>Ratio</th><th>Decision</th></tr></thead><tbody></tbody></table></div></div>
<h3>Binary performance baseline</h3><div id="basewrap"><p class="muted" id="metric"></p><div class="tablewrap"><table id="base"><thead><tr><th>Workload</th><th>Suite</th><th>RV32IMAC</th><th>RV64GC</th></tr></thead><tbody></tbody></table></div></div>
<h3>Zero-patch path: generated intrinsics on <code>.insn</code></h3><pre id="insn"></pre>""", ISA))
    w("numbers.html", _page("numbers.html", "Numbers",
        "<h2>Numbers</h2><p>Each operation below runs the specification's C reference function, compiled to WebAssembly from the same source the conformance vectors, QEMU helpers and hardware units are checked against. The page checks every result with its own implementation of the specification, written separately in JavaScript with arbitrary-precision integers.</p>",
        """<div class="row"><label>Representation <select id="sid"></select></label><label>Width <select id="width"></select></label>
<label>a <input id="a" inputmode="numeric" value="1234" size="12"></label><label>b <input id="b" inputmode="numeric" value="-567" size="12"></label><button id="go">Compute</button></div>
<p class="muted" id="statement"></p><p class="muted" id="enc"></p><div id="out" aria-live="polite"></div>""", NUMBERS,
        extra_scripts=("data/site-data.js", "data/wasm.js")))
    w("substrates.html", _page("substrates.html", "Substrates",
        "<h2>Substrates</h2><p>The same computational model can run on mechanical, analogue, digital, quantum and optical substrates. Each simulator has its own site; the capability matrix fills only as cross-substrate runs are recorded. Simulated is not built (XSC-04).</p>",
        """<div class="grid" id="sims"></div><h3>Capability matrix</h3><div id="cap"></div>""", SUBSTRATES))
    return written
