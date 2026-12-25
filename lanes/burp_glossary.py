# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Item K: BURP's glossaries and keyword tables checked for consistency, without running an ingestion.

Usage: python3 lanes/burp_glossary.py [--burp .cache/assets/hmnsq__burp] [--translate]

Static checks (read only, every language):
  1. glossary TSVs are well formed (English, tab, word) and no English word has two different words;
  2. no two English words share one word (identifiers would merge on the way in and could not come back);
  3. every forward keyword rule (h2<shaili>: word -> keyword) has the matching reverse rule (<shaili>2h: keyword ->
     the same word): a mismatch is the kind of fault behind P8.4 (Tagalog: Python's return did not come back);
  4. no glossary word equals a keyword word of the same language (an identifier would turn into a keyword).
--translate (needs Argos Translate, BURP's offline translator; not run in this round, ingestion boundary): back-
translates each glossary word to English and reports the words whose meaning drifted, as a review list.
Writes reports/burp/glossary_check.json and .md. Findings are for BURP's maintainers; nothing is edited here."""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULE = re.compile(r'^"?(?P<pat>[^\s"{]+)"?\s+\{\s*printf\s*\(\s*"(?P<out>[^"%\\]+)"')


def rules(path: Path) -> list[tuple[str, str]]:
    out, in_rules = [], False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("%%"):
            if in_rules:
                break
            in_rules = True
            continue
        if in_rules:
            m = RULE.match(line)
            if m:
                out.append((m.group("pat").replace("\\", ""), m.group("out")))
    return out


def glossary(path: Path) -> tuple[dict, list]:
    g, problems = {}, []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 2:
            problems.append(f"line {n}: expected English<TAB>word")
            continue
        en, w = parts
        if en in g and g[en] != w:
            problems.append(f"line {n}: '{en}' has two words ({g[en]}, {w})")
        g[en] = w
    return g, problems


def check(burp: Path) -> dict:
    langs = burp / "src/burp_ilm/languages"
    gdir = burp / "src/burp_ilm/burp/glossary"
    res = {}
    for ld in sorted(p for p in langs.iterdir() if p.is_dir()):
        lang = ld.name
        r = {"keyword_mismatches": [], "shared_keyword_words": [], "glossary_problems": [], "glossary_merges": [], "glossary_keyword_clashes": []}
        kw_words = set()
        for fwd in sorted(ld.glob("h2*.uhin")):
            shaili = fwd.stem[2:]
            rev = ld / f"{shaili}2h.uhin"
            f = rules(fwd)
            back = dict(rules(rev)) if rev.exists() else {}
            by_word = defaultdict(set)
            for word, kw in f:
                by_word[word].add(kw)
                kw_words.add(word)
                if back and back.get(kw) != word:
                    r["keyword_mismatches"].append({"shaili": shaili, "word": word, "keyword": kw, "reverse_gives": back.get(kw)})
            r["shared_keyword_words"] += [{"shaili": shaili, "word": w, "keywords": sorted(k)} for w, k in by_word.items() if len(k) > 1]
        gp = gdir / f"{lang}.tsv"
        if gp.exists():
            g, probs = glossary(gp)
            r["glossary_problems"] = probs
            inv = defaultdict(list)
            for en, w in g.items():
                inv[w].append(en)
            r["glossary_merges"] = [{"word": w, "english": e} for w, e in inv.items() if len(e) > 1]
            r["glossary_keyword_clashes"] = sorted(w for w in inv if w in kw_words)
            r["glossary_entries"] = len(g)
        r["clean"] = not any(r[k] for k in ("keyword_mismatches", "shared_keyword_words", "glossary_problems", "glossary_merges", "glossary_keyword_clashes"))
        res[lang] = r
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--burp", default=str(ROOT / ".cache/assets/hmnsq__burp"))
    ap.add_argument("--translate", action="store_true")
    a = ap.parse_args(argv)
    if a.translate:
        raise SystemExit("--translate needs Argos Translate and runs in the ingestion round (boundary); not run here")
    res = check(Path(a.burp))
    out = ROOT / "reports/burp"
    out.mkdir(parents=True, exist_ok=True)
    (out / "glossary_check.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    bad = {k: v for k, v in res.items() if not v["clean"]}
    lines = ["<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->",
             "# BURP glossary and keyword-table check (item K)", "",
             f"{len(res)} languages read; {len(res) - len(bad)} clean; {len(bad)} with findings. Read only; nothing in BURP was edited.", "",
             "| Language | Keyword rule mismatches | Words with two keywords | Glossary merges | Glossary/keyword clashes |", "|---|---:|---:|---:|---:|"]
    lines += [f"| {k} | {len(v['keyword_mismatches'])} | {len(v['shared_keyword_words'])} | {len(v['glossary_merges'])} | {len(v['glossary_keyword_clashes'])} |" for k, v in sorted(bad.items())]
    (out / "glossary_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(res)} languages; {len(bad)} with findings; tagalog: {json.dumps({k: len(v) if isinstance(v, list) else v for k, v in res.get('tagalog', {}).items()})}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
