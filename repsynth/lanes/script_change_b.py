# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""DEP-05 change (b): one APCISR grid rule in a derived build (demonstrator D2, P3.5).

The change sets the purna flag of the first chart entry (_hra) of the Devanagari grid specification from 1 to 0.
Expected set, stated by artefact kind and independently of the engine's prediction: the script headers of
apcisr_devanagari (gen/script/headers/apcisr_devanagari/apcisr.h) and nothing else; no numeric artefact and no
other script's headers. The legacy clone is never touched: the derived build reads the generated header."""
from __future__ import annotations

from pathlib import Path

from repsynth.impact_cases import Case

SPEC = "spec/reps/script/apcisr_devanagari.yaml"
OLD = "  - index: 0\n    romenagri: _hra\n    acii: d8e8cf\n    purna: 1\n"
NEW = "  - index: 0\n    romenagri: _hra\n    acii: d8e8cf\n    purna: 0\n"


def case(root: Path) -> Case:
    c = Case("dep05b_apcisr_grid_rule", "apcisr_devanagari")
    c.edits = [(SPEC, OLD, NEW)]
    c.expected_kinds = {"script": lambda n: n.spec == "apcisr_devanagari"}
    return c
