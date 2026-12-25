# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the generator of the MISRA compliance records (PRC-04, PRC-05): the guideline enforcement plan
(compliance/misra/GEP.md) and the guideline compliance summary (compliance/misra/GCS.md), in the manner of MISRA
Compliance:2020.

What goes in it: the loaders of the guideline list, the template rules and the deviation records, and the two writers.
What must not: any text of the MISRA documents; guidelines are cited by number with our own one-line summaries.

Why one file: the two records are computed from the same three inputs and the static analysis's findings; generated
together, they cannot disagree.
Architecture: ARC-PRC-MISRA. Design: DES-PRC-MISRA-101 to DES-PRC-MISRA-106.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MISRA = ROOT / "compliance" / "misra"
LINE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."


@dataclass
class Deviation:
    """One deviation record (DES-PRC-MISRA-103): which guideline, where, why the upstream practice is robust, and the
    author's approval, without which the record is a finding (PRC-05)."""
    id: str
    guideline: str
    place: str
    upstream_practice: str
    evidence: str
    risk_control: str
    approved_by: str

    def covers(self, guideline: str | None, where: str) -> bool:
        """True when this record deviates `guideline` at a place whose label contains this record's place."""
        return bool(guideline) and guideline == self.guideline and self.place in where and bool(self.approved_by)


def load_guidelines(path: Path) -> list:
    """each guideline of MISRA C:2025 and MISRA C++:2023: edition, number, category (mandatory, required, advisory), decidability, scope, our one-line summary, enforcement (construction: template rule IDs; tool: check names; review)

    Errors and invariants: numbers and categories only, never MISRA's text; the list must come from the licensed editions (from_ac/Q-013)
    Why a function of its own: the plan is data the author can audit
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-101
    Tested by: tests/tools/test_misra_records.py::test_guidelines_complete
    """
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8"))["guidelines"]


def load_template_rules(path: Path) -> list:
    """the constructs every C-emitting template keeps (braces on every body, default in every switch, fixed-width types, explicit essential-type conversions, no implicit fall-through, every value set before use, no unused parameters, goto only under a deviation), each with the guidelines it serves

    Errors and invariants: each rule names at least one guideline
    Why a function of its own: compliance by construction needs the constructs written down once
    Traces: MRD PRC-04, PRC-05 | Design: DES-PRC-MISRA-102
    Tested by: tests/tools/test_misra_records.py::test_template_rules_name_guidelines
    """
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8"))["rules"]


def load_deviations(folder: Path) -> list:
    """DEV-nnn.md files → records: guideline, place, the upstream practice, evidence of robustness, risk control, approval

    Errors and invariants: a record without the author's approval is a finding
    Why a function of its own: the deviation is the author's decision, so its record is checked
    Traces: MRD PRC-05 | Design: DES-PRC-MISRA-103
    Tested by: tests/tools/test_misra_records.py::test_unapproved_deviation_is_a_finding
    """
    out = []
    fields = {"guideline and category": "guideline", "place": "place", "the upstream practice": "upstream_practice",
              "evidence that it is robust": "evidence", "risk control": "risk_control", "approved by": "approved_by"}
    for f in sorted(folder.glob("DEV-*.md")):
        rec = {"id": f.stem}
        for line in f.read_text(encoding="utf-8").split("\n"):
            m = re.match(r"^- ([^:]+): (.*)$", line)
            if m and m.group(1).strip().lower() in fields:
                rec[fields[m.group(1).strip().lower()]] = m.group(2).strip()
        g = re.match(r"((?:Rule|Dir) \d+\.\d+)", rec.get("guideline", ""))
        rec["guideline"] = g.group(1) if g else rec.get("guideline", "")
        out.append(Deviation(**{k: rec.get(k, "") for k in ("id", "guideline", "place", "upstream_practice", "evidence",
                                                            "risk_control", "approved_by")}))
    return out


def gep(guidelines: list, rules: list) -> str:
    """→ GEP.md, one row per guideline with its enforcement

    Errors and invariants: a guideline with no enforcement is a finding
    Why a function of its own: generated from data
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-104
    Tested by: tests/tools/test_misra_records.py::test_gep_has_every_guideline
    """
    lines = ["<!-- %s SPDX-License-Identifier: CC-BY-SA-4.0 -->" % LINE, "# Guideline enforcement plan", "", LINE, "",
             "Generated by tools/misra_records.py from compliance/misra/guidelines.yaml and template_rules.yaml, in the manner "
             "of MISRA Compliance:2020. Every guideline is cited by number only. Entries marked to confirm are drafted from "
             "MISRA C:2012 numbering and wait for the licensed editions (from_ac/Q-013).", "",
             "| Guideline | Category | Our summary | By construction | By tool | By review | To confirm |", "|---|---|---|---|---|---|---|"]
    problems = 0
    for g in guidelines:
        if not (g.get("construction") or g.get("tool") or g.get("review")):
            problems += 1
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (g["id"], g["category"], g.get("summary", ""),
                     ", ".join(g.get("construction") or []), ", ".join(g.get("tool") or []), "yes" if g.get("review") else "",
                     "yes" if g.get("confirm") else ""))
    lines += ["", "Template rules (compliance by construction):", "", "| Rule | Construct | Guidelines |", "|---|---|---|"]
    lines += ["| %s | %s | %s |" % (r["id"], r["construct"], ", ".join(r["guidelines"])) for r in rules]
    lines += ["", "Guidelines with no means of enforcement: %d." % problems]
    return "\n".join(lines) + "\n"


def gcs(guidelines: list, findings: list, deviations: list) -> str:
    """S13 findings → GCS.md: compliant, deviated (with records) or disapplied (advisory only, with the author's word)

    Errors and invariants: a mandatory guideline can be neither deviated nor disapplied
    Why a function of its own: the summary is computed from the analysis, never asserted
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-105
    Tested by: tests/tools/test_misra_records.py::test_gcs_refuses_mandatory_deviation
    """
    by = {}
    for f in findings:
        g, where, line, dev = f[0], f[1], f[2], f[4] if len(f) > 4 else None
        if g:
            by.setdefault(g, []).append((where, line, dev))
    devs = {d.id: d for d in deviations}
    lines = ["<!-- %s SPDX-License-Identifier: CC-BY-SA-4.0 -->" % LINE, "# Guideline compliance summary", "", LINE, "",
             "Generated by tools/misra_records.py from the S13 findings of tools/static_check.py (reports/misra_findings.json) "
             "and the deviation records. A guideline with no finding is compliant only as far as the tools reach; the plan "
             "says what else enforces it.", "", "| Guideline | Category | Status | Findings | Deviations |", "|---|---|---|---|---|"]
    problems = []
    for g in guidelines:
        hits = by.get(g["id"], [])
        open_hits = [h for h in hits if not h[2]]
        dev_ids = sorted({h[2] for h in hits if h[2]})
        status = "violations" if open_hits else "deviated" if dev_ids else "no finding"
        if g["category"] == "mandatory" and dev_ids:
            raise ValueError("%s is mandatory and cannot be deviated (%s)" % (g["id"], ", ".join(dev_ids)))
        for d in dev_ids:
            if d in devs and not devs[d].approved_by:
                problems.append("%s: deviation %s has no approval" % (g["id"], d))
        lines.append("| %s | %s | %s | %d | %s |" % (g["id"], g["category"], status, len(open_hits), ", ".join(dev_ids)))
    lines += ["", "Problems: %d." % len(problems)] + ["- " + x for x in problems]
    return "\n".join(lines) + "\n"


def main(argv: list | None = None) -> int:
    """→ writes GEP.md and GCS.md

    Errors and invariants: none beyond the types.
    Why a function of its own: entry point
    Traces: MRD PRC-04 | Design: DES-PRC-MISRA-106
    Tested by: tests/tools/test_misra_records.py::test_main_writes_both
    """
    guidelines = load_guidelines(MISRA / "guidelines.yaml")
    rules = load_template_rules(MISRA / "template_rules.yaml")
    deviations = load_deviations(MISRA / "deviations")
    (MISRA / "GEP.md").write_text(gep(guidelines, rules), encoding="utf-8")
    found = ROOT / "reports" / "misra_findings.json"
    findings = json.loads(found.read_text(encoding="utf-8")) if found.exists() else []
    (MISRA / "GCS.md").write_text(gcs(guidelines, findings, deviations), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
