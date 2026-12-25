# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The script lane (M6: P6.1 to P6.7; MRD 10.11, SCR-01 to SCR-06).

Usage: python3 -m repsynth script <step> [--scripts Deva,Taml,...]

  refs       P6.2  versions and sha256 of every pinned reference (UCD, CLDR, ICU, HarfBuzz, Noto faces, APCISR clone)
  reading    P6.1  the reading record of the 9-grid model from APCISR's source; needs the author's confirmation
  build      P6.3  candidate grid tables for the working set, APCISR built per script natively and in WebAssembly;
                   the generated Devanagari tables must reproduce APCISR's own tables exactly (dump comparison)
  conform    P6.4  cluster boundaries and positional classes against HarfBuzz (Noto) and ICU grapheme clusters
  registry   P6.5  every script in the ILM registry pinned in tajziya, each with its state; coverage is never a gate
  review     P6.6  one native-reader review packet per working-set script (needs:human)
  findings   P6.7  the register of grid-model gaps, each citing script, text and measurement; none is closed here
  all              every step in order

The lane only measures. It never alters the grid model or a table to make a comparison agree (SCR-04). Results go
to reports/scripts/ and to docs/scripts/data.js, the browser face's data."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import yaml

from ..records import ROOT, utc_now, write_record, write_status

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REPORTS = ROOT / "reports" / "scripts"
WEB = ROOT / "docs" / "scripts" / "data.js"
CAND = ROOT / "spec" / "reps" / "script" / "candidates"
NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
# SCR-05: the first working set, spanning regions, with the CLDR locale that fixes the orthography
WORKING_SET = {"Deva": "hi", "Taml": "ta", "Arab": "ur", "Khmr": "km", "Ethi": "am", "Tfng": "zgh", "Hebr": "he",
               "Cyrl": "ru", "Hani": "zh"}
MAX_TEXTS = 60


def _dump(p: Path, obj) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return p


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _sid(script: str) -> str:
    return "apcisr_devanagari" if script == "Deva" else f"apcisr_{script.lower()}_candidate"


def _ctx():
    from gen.script import cldr, refs, ucd
    return refs, ucd.load(str(refs.ucd_dir(ROOT))), cldr.load(str(refs.cldr_dir(ROOT)))


# ---------------------------------------------------------------- P6.2 references


def step_refs() -> int:
    from gen.script import fonts, refs
    t0 = utc_now()
    u = refs.ucd_dir(ROOT)
    rec = {"ucd": {"dir": str(u), "files": {f.name: refs.sha256(f) for f in sorted(u.glob("*.txt"))}},
           "cldr": {"dir": str(refs.cldr_dir(ROOT))}, "icu": refs.icu_versions(),
           "harfbuzz": {"hb-shape": str(refs.hb_tool(ROOT, "hb-shape"))},
           "apcisr_clone": refs.git_state(refs.apcisr_src(ROOT)),
           "registry": {"path": str(refs.registry_tsv(ROOT)), "sha256": refs.sha256(refs.registry_tsv(ROOT))},
           "fonts": [{k: f[k] for k in ("file", "name", "sha256") if k in f} for f in fonts.build_index(ROOT)["faces"]]}
    cpj = refs.cldr_dir(ROOT) / "cldr-core" / "package.json"
    if cpj.exists():
        rec["cldr"]["version"] = json.loads(cpj.read_text())["version"]
    out = _dump(REPORTS / "refs.json", rec)
    ok = bool(rec["ucd"]["files"]) and bool(rec["fonts"])
    r = write_record("P6.2", "refs", "python3 -m repsynth script refs", 0 if ok else 1, started_utc=t0, outputs=[out], state="done" if ok else "failed")
    write_status("P6.2", "done" if ok else "failed", [str(r.relative_to(ROOT))],
                 f"Versions and hashes of {len(rec['ucd']['files'])} UCD files, CLDR, ICU, HarfBuzz, {len(rec['fonts'])} Noto faces and the APCISR clone recorded in reports/scripts/refs.json.")
    return 0 if ok else 1


# ---------------------------------------------------------------- P6.1 reading record


def step_reading() -> int:
    """Writes what APCISR's source says about the grid, with file and line, for the author to confirm."""
    from gen.script import refs
    src = refs.apcisr_src(ROOT) / "APCISR"
    cites = []
    for f in ("apcisr.h", "acii2csr.c", "cisr2asc.h", "acii2csr.lex"):
        p = src / f
        if not p.exists():
            continue
        for i, line in enumerate(p.read_text(encoding="latin-1").splitlines(), 1):
            if any(k in line for k in ("_urdha", "_madhya", "_nimna", "_matrik", "_lipik", "_purak", "purna", "curpos", "grid9", "cisr_")):
                cites.append(f"| APCISR/{f} | {i} | `{line.strip()[:110].replace('|', '/')}` |")
    p = ROOT / "reports" / "readings" / "apcisr_9grid.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"""<!-- {NOTICE} SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The 9-grid model as APCISR defines it (P6.1, SCR-01)

Read from hindawiai/chintamani (APCISR/) at commit `{refs.git_state(refs.apcisr_src(ROOT)).get('head', 'not established')}`, read only.

## What is read

- A rendition is three rows of text, urdha (above), madhya (the line) and nimna (below), and a cursor (`cisr`).
- Each chart entry (`grid9`) has a Romenagri key, an ACII byte string, a purna flag and nine cells: three rows
  (offsets `_urdha` 0, `_madhya` 3, `_nimna` 6) by three columns (`_matrik` 0, `_lipik` 1, `_purak` 2).
- Lookup takes the first entry whose ACII prefixes the input (chart order matters).
- Cell values are glyph numbers in a 256-glyph console font; `cisr2asc.h` maps each row's values to font codes.
- Dynamic rules in acii2csr.c rewrite cells for ISCII sequences (half forms, reph, nukta); they are code, not data.

## What is not assumed

No canonical form of a rendition, no meaning for cells beyond what the code does with them, and no rule for
scripts APCISR does not cover. Candidate tables for other scripts (P6.3) use only the cells and value ranges read here.

## Evidence (lines that define the grid)

| File | Line | Text |
|---|---:|---|
""" + "\n".join(cites[:80]) + """

## Confirmation

State: needs the author's confirmation before P6.3's tables are adopted (they stay candidates until then).
""", encoding="utf-8")
    write_status("P6.1", "wired_unproven", [str(p.relative_to(ROOT))],
                 "The reading record of the 9-grid model is written from APCISR's source with file and line; acceptance is the author's confirmation (needs:human).",
                 blocked_by=["author confirmation"])
    print(f"wrote {p.relative_to(ROOT)} ({len(cites)} cited lines)")
    return 0


# ---------------------------------------------------------------- P6.3 tables and builds


def _candidate(script: str, ucd, cl) -> tuple[dict, str | None]:
    from gen.script import derive, refs
    loc = WORKING_SET.get(script) or cl.locale_for(script)
    items = cl.exemplar(loc) if loc else []
    if not items:
        long = ucd.sc_long.get(script)
        items = [chr(c) for c in ucd.code_points(long) if ucd.is_letter(c) or ucd.is_mark(c)] if long else []
    spec = derive.derive(script, ucd, items=items, locale=loc, chintamani=refs.apcisr_src(ROOT), root=ROOT)
    return spec, loc


def build_script(script: str, ucd, cl) -> dict:
    """Write the specification (candidates only), generate its headers through the graph node, build APCISR."""
    from gen.script import apcisr, build
    from . import graph_script
    sid = _sid(script)
    row = {"script": script, "spec": sid}
    if script != "Deva":
        spec, loc = _candidate(script, ucd, cl)
        row["locale"] = loc
        CAND.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=200)
        p = CAND / f"{sid}.yaml"
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
        row["entries"] = len(spec["structure"]["grid_table"])
        row["excluded"] = len(spec["structure"].get("excluded", []))
    graph_script.generate(sid, ROOT)
    hdir = ROOT / graph_script.OUT / sid
    if script == "Deva":
        # P1.6 carries no glyph tables: the build keeps APCISR's own cisr2asc.h (header_dir holds apcisr.h only)
        own = build.derived_dir(ROOT, sid) / "own_headers"
        build.export(ROOT, "APCISR", own)
        mixed = build.derived_dir(ROOT, sid) / "headers"
        mixed.mkdir(parents=True, exist_ok=True)
        (mixed / "apcisr.h").write_bytes((hdir / "apcisr.h").read_bytes())
        (mixed / "cisr2asc.h").write_bytes((own / "APCISR" / "cisr2asc.h").read_bytes())
        dumper = ROOT / "conformance/runners/script/dump_tables.c"
        a = apcisr.dump_tables(own / "APCISR", build.derived_dir(ROOT, sid) / "dump_own", dumper)
        b = apcisr.dump_tables(mixed, build.derived_dir(ROOT, sid) / "dump_gen", dumper)
        row["reproduces_apcisr_tables"] = a == b
        row["dump_sha256"] = {"apcisr": hashlib.sha256(a.encode()).hexdigest(), "generated": hashlib.sha256(b.encode()).hexdigest()}
        hdir = mixed
    nat, wasm = build.build_native(ROOT, sid, hdir), build.build_wasm(ROOT, sid, hdir)
    row["native"] = {"ok": nat["ok"], "clone_unchanged": nat["export"]["unchanged"], "outputs": nat["outputs"]}
    row["wasm"] = {"ok": wasm["ok"], "outputs": wasm["outputs"]}
    row["ok"] = nat["ok"] and wasm["ok"] and row.get("reproduces_apcisr_tables", True)
    return row


def step_build(scripts: list[str]) -> int:
    t0 = utc_now()
    _, ucd, cl = _ctx()
    rows = {}
    for s in scripts:
        try:
            rows[s] = build_script(s, ucd, cl)
        except Exception as e:  # recorded per script; the other scripts carry on
            rows[s] = {"script": s, "ok": False, "error": f"{type(e).__name__}: {e}"[:600]}
        print(f"{s}: {'ok' if rows[s].get('ok') else 'FAILED'} {rows[s].get('error', '')}")
    out = _dump(REPORTS / "builds.json", rows)
    ok = all(r.get("ok") for r in rows.values()) and rows.get("Deva", {}).get("reproduces_apcisr_tables") is True
    if ok and set(scripts) != set(WORKING_SET):     # acceptance covers the whole working set (SCR-05)
        rec = write_record("P6.3", "build", "python3 -m repsynth script build --scripts " + ",".join(scripts), 0, started_utc=t0, outputs=[out], results=rows, state="wired_unproven")
        write_status("P6.3", "wired_unproven", [str(rec.relative_to(ROOT))], f"Built and passed for {', '.join(scripts)} only; acceptance needs every working-set script (python3 -m repsynth script build).")
        return 0
    rec = write_record("P6.3", "build", "python3 -m repsynth script build", 0 if ok else 1, started_utc=t0, outputs=[out], results=rows, state="done" if ok else "failed")
    write_status("P6.3", "done" if ok else "failed", [str(rec.relative_to(ROOT))],
                 "Every working-set script builds natively and in WebAssembly, and the generated Devanagari tables reproduce APCISR's own (dump identical)." if ok
                 else "A build failed or the Devanagari tables differ from APCISR's own; see reports/scripts/builds.json.",
                 blocked_by=[])
    return 0 if ok else 1


# ---------------------------------------------------------------- P6.4 conformance


def _texts(script: str, spec: dict | None, ucd, cl) -> tuple[list[str], str | None, list[str]]:
    loc = WORKING_SET.get(script) or cl.locale_for(script)
    items = cl.exemplar(loc) if loc else []
    bases = [i for i in items if not (len(i) == 1 and ucd.is_mark(ord(i)))]
    marks = [i for i in items if len(i) == 1 and ucd.is_mark(ord(i))]
    texts = list(bases[:MAX_TEXTS // 2])
    if bases:
        texts += [bases[0] + m for m in marks][:MAX_TEXTS - len(texts)]
    return texts, loc, marks


def conform_script(script: str, builds: dict, ucd, cl) -> dict:
    from gen.script import build, derive, fonts
    from conformance.runners.script import runner as R
    b = builds.get(script, {})
    if not b.get("ok"):
        return {"script": script, "state": "not_established", "reason": "no successful build (P6.3)"}
    sid = _sid(script)
    texts, loc, marks = _texts(script, None, ucd, cl)
    if not texts:
        return {"script": script, "state": "not_established", "reason": "no CLDR exemplars for the script"}
    if script == "Deva":
        rb = build.build_romenagri(ROOT)
        enc = R.Encoder("uni2acii", uni2acii=Path(rb["outputs"]["uni2acii"]))
    else:
        from gen.script import refs
        tbl = derive.iscii_map(refs.apcisr_src(ROOT), script)
        enc = R.Encoder("iscii_map", table=tbl) if tbl else R.Encoder("utf8")
    out = b["native"]["outputs"]
    ap = R.Apcisr(Path(out["apcisr_probe"]), Path(out["acii2csr"]), Path(b["wasm"]["outputs"]["acii2csr.wasm"]), enc,
                  {"urdha": 0x20, "madhya": 0x20, "nimna": 0x20}, ROOT)
    work = build.derived_dir(ROOT, sid) / "conform"
    cps = sorted({ord(c) for t in texts for c in t})
    font = fonts.choose(ROOT, script, cps)
    res = {"script": script, "locale": loc, "texts": len(texts), "font": font and {k: font[k] for k in ("file", "name", "covered", "of", "choice") if k in font}}
    res["filter"] = ap.filter_outputs([e or b"" for e in enc.encode_many(texts)], work)
    ab = R.apcisr_boundaries(ap, texts)
    if font is None:
        res.update(state="not_established", reason="no Noto face covers the texts")
        return res
    g = R.hb_shape(ROOT, font, texts, loc, work)
    rows = R.compare_clusters(texts, ab, g, ROOT)
    res["clusters"] = rows
    res["cluster_agreement"] = {"apcisr_icu": sum(1 for r in rows if r["apcisr_eq_icu"]), "apcisr_hb": sum(1 for r in rows if r["apcisr_eq_hb"]),
                                "hb_icu": sum(1 for r in rows if r["hb_eq_icu"]), "comparable": sum(1 for r in rows if r["apcisr"] is not None)}
    if marks and texts:
        base = texts[0]
        pa = R.apcisr_positions(ap, base, marks)
        gb = R.hb_shape(ROOT, font, [base] + [base + m for m in marks], loc, work / "pos")
        pos = {}
        for m, gm in zip(marks, gb[1:]):
            u, why = R.ucd_position(ucd, ord(m))
            pos[f"U+{ord(m):04X}"] = {"mark": m, "apcisr": pa[m].get("apcisr"), "harfbuzz": R.hb_position(gb[0], gm, font.get("upem", 1000)),
                                      "ucd": u, "ucd_source": why}
        res["positions"] = pos
    res["state"] = "measured"
    return res


def step_conform(scripts: list[str]) -> int:
    t0 = utc_now()
    _, ucd, cl = _ctx()
    bp = REPORTS / "builds.json"
    builds = json.loads(bp.read_text()) if bp.exists() else {}
    summary = {}
    for s in scripts:
        try:
            r = conform_script(s, builds, ucd, cl)
        except Exception as e:
            r = {"script": s, "state": "failed", "reason": f"{type(e).__name__}: {e}"[:600]}
        _dump(REPORTS / "conformance" / f"{s}.json", r)
        summary[s] = {k: r.get(k) for k in ("state", "reason", "texts", "cluster_agreement", "locale")}
        print(f"{s}: {r['state']} {r.get('cluster_agreement') or r.get('reason', '')}")
    out = _dump(REPORTS / "conformance.json", summary)
    measured = [s for s, v in summary.items() if v["state"] == "measured"]
    rec = write_record("P6.4", "conform", "python3 -m repsynth script conform", 0, started_utc=t0, outputs=[out], results=summary, state="done")
    write_status("P6.4", "done" if len(measured) == len(scripts) else "wired_unproven", [str(rec.relative_to(ROOT))],
                 f"Cluster and positional-class measurements recorded for {len(measured)} of {len(scripts)} scripts (reports/scripts/conformance/); results are status, not gates.")
    _web()
    return 0


# ---------------------------------------------------------------- P6.5 registry


def step_registry() -> int:
    from gen.script import refs
    t0 = utc_now()
    _, ucd, cl = _ctx()
    rows = []
    with open(refs.registry_tsv(ROOT), encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            code = r["code"]
            row = {"code": code, "name": r["name"], "registry_status": r["status"], "unicode_version": r.get("unicode_version", "")}
            if r["status"] != "encoded" or code not in ucd.sc_long:
                row.update(state="not_applicable", reason="not encoded in the pinned Unicode version")
            else:
                try:
                    spec, loc = _candidate(code, ucd, cl) if code != "Deva" else (None, "hi")
                    if spec is None:
                        row.update(state="canon", reason="APCISR's own Devanagari chart")
                    else:
                        s = spec["structure"]
                        row.update(state="candidate", locale=loc, entries=len(s["grid_table"]), excluded=len(s.get("excluded", [])),
                                   spec_sha256=_sha(spec))
                except Exception as e:
                    row.update(state="failed", reason=f"{type(e).__name__}: {e}"[:300])
            rows.append(row)
    out = _dump(REPORTS / "registry.json", rows)
    counts = {}
    for r in rows:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    rec = write_record("P6.5", "registry", "python3 -m repsynth script registry", 0, started_utc=t0, outputs=[out], results=counts, state="done")
    write_status("P6.5", "done", [str(rec.relative_to(ROOT))],
                 f"Every one of the {len(rows)} registry scripts is listed with its state ({counts}); coverage is never a gate.")
    _web()
    print(counts)
    return 0


# ---------------------------------------------------------------- P6.6 review packets


def step_review(scripts: list[str]) -> int:
    _, ucd, cl = _ctx()
    made = []
    for s in scripts:
        texts, loc, _ = _texts(s, None, ucd, cl)
        cp = REPORTS / "conformance" / f"{s}.json"
        conf = json.loads(cp.read_text()) if cp.exists() else {}
        p = REPORTS / "review" / f"{s}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        samples = "\n".join(f"| {i + 1} | {t} | {' '.join(f'U+{ord(c):04X}' for c in t)} |" for i, t in enumerate(texts[:24]))
        p.write_text(f"""<!-- {NOTICE} SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Native-reader review: {s} (P6.6, SCR-06)

Locale {loc}. Render each sample with APCISR's build for this script (`.cache/script/derived/{_sid(s)}/native/APCISR/acii2csr`)
and with a Noto face; say whether the APCISR rendition reads correctly. Coverage is status, never a gate.

| # | Sample | Code points |
|---:|---|---|
{samples}

Conformance state: {conf.get('state', 'not run')}.

## Record (filled by the reviewer)

- Reviewer's role (no name required):
- Date:
- Samples reviewed (numbers):
- Readable as written (yes, no, partly), per sample:
- Notes:
""", encoding="utf-8")
        made.append(str(p.relative_to(ROOT)))
    write_status("P6.6", "wired_unproven", made, "One review packet per working-set script is written; acceptance is the reviewers' records (needs:human).",
                 blocked_by=["native readers"])
    print("\n".join(made))
    return 0


# ---------------------------------------------------------------- P6.7 findings


def step_findings() -> int:
    """Every gap between a script and the grid model, from the derivation's exclusions and the measurements.
    Each cites script, text and measurement. The harness closes none (SCR-04)."""
    t0 = utc_now()
    found = []
    for p in sorted(CAND.glob("*.yaml")):
        spec = yaml.safe_load(p.read_text(encoding="utf-8"))
        for e in spec["structure"].get("excluded", []):
            found.append({"script": spec["identity"]["id"], "text": e.get("text"), "code_points": e.get("code_points"),
                          "measurement": e.get("reason"), "source": str(p.relative_to(ROOT)), "state": "open, for the author's ruling"})
    for p in sorted((REPORTS / "conformance").glob("*.json")):
        c = json.loads(p.read_text(encoding="utf-8"))
        for r in c.get("clusters", []):
            if r.get("apcisr") is not None and r["apcisr"] != r["icu"]:
                found.append({"script": c["script"], "text": r["text"], "measurement": f"APCISR cluster boundaries {r['apcisr']} against ICU {r['icu']} (HarfBuzz {r['hb']})",
                              "source": str(p.relative_to(ROOT)), "state": "open, for the author's ruling"})
        for k, v in (c.get("positions") or {}).items():
            if v.get("apcisr") is not None and v.get("ucd") is not None and sorted(v["apcisr"]) != sorted(v["ucd"]):
                found.append({"script": c["script"], "text": v["mark"], "measurement": f"{k}: APCISR places it {v['apcisr']}, UCD {v['ucd']} ({v['ucd_source']})",
                              "source": str(p.relative_to(ROOT)), "state": "open, for the author's ruling"})
    out = _dump(REPORTS / "findings.json", found)
    md = REPORTS / "findings.md"
    md.write_text(f"<!-- {NOTICE} SPDX-License-Identifier: CC-BY-SA-4.0 -->\n# Findings register: gaps between scripts and the 9-grid model (P6.7, SCR-04)\n\n"
                  "Each gap cites its script, text and measurement. The harness closes none; each waits for the author's ruling.\n\n"
                  "| # | Script | Text | Measurement | Source |\n|---:|---|---|---|---|\n" +
                  "\n".join(f"| {i + 1} | {f['script']} | {f.get('text') or ''} | {str(f['measurement']).replace('|', '/')} | {f['source']} |" for i, f in enumerate(found)) + "\n",
                  encoding="utf-8")
    rec = write_record("P6.7", "findings", "python3 -m repsynth script findings", 0, started_utc=t0, outputs=[out, md], results={"findings": len(found)}, state="done")
    write_status("P6.7", "done" if found or (REPORTS / "conformance").exists() else "wired_unproven", [str(rec.relative_to(ROOT))],
                 f"{len(found)} gaps recorded, each citing script, text and measurement; none closed by the harness.")
    _web()
    print(f"{len(found)} findings")
    return 0


# ---------------------------------------------------------------- browser face data


def _web() -> None:
    def rd(p):
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    def rel(v):   # R1.2c: the browser face carries repository-relative paths only, never a runner path
        if isinstance(v, dict):
            return {k: rel(x) for k, x in v.items()}
        if isinstance(v, list):
            return [rel(x) for x in v]
        if isinstance(v, str) and v.startswith("/"):
            if v.startswith(str(ROOT) + "/"):
                return v[len(str(ROOT)) + 1:]
            i = v.find("/.cache/")
            if i > 0:
                return v[i + 1:]
        return v
    data = {"builds": rd(REPORTS / "builds.json"), "conformance": rd(REPORTS / "conformance.json"),
            "registry": rd(REPORTS / "registry.json"), "findings": (rd(REPORTS / "findings.json") or [])[:400]}
    WEB.parent.mkdir(parents=True, exist_ok=True)
    WEB.write_text(f"// {NOTICE} SPDX-License-Identifier: CC-BY-SA-4.0\n// Generated by repsynth script from reports/scripts/.\nwindow.SCRIPTS=" +
                   json.dumps(rel(data), ensure_ascii=False) + ";\n", encoding="utf-8")


def run(ctx) -> int:
    ap = argparse.ArgumentParser(prog="repsynth script")
    ap.add_argument("step", choices=["refs", "reading", "build", "conform", "registry", "review", "findings", "all"])
    ap.add_argument("--scripts", default=",".join(WORKING_SET))
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    scripts = a.scripts.split(",")
    steps = {"refs": step_refs, "reading": step_reading, "build": lambda: step_build(scripts), "conform": lambda: step_conform(scripts),
             "registry": step_registry, "review": lambda: step_review(scripts), "findings": step_findings}
    if a.step == "all":
        rc = 0
        for k in ("refs", "reading", "build", "conform", "registry", "review", "findings"):
            rc |= steps[k]()
        return rc
    return steps[a.step]()
