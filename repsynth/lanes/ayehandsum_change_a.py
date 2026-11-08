# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""DEP-05 change (a): one AyeHandSum encoding rule (demonstrator D2, P3.5).

The change widens the padded word of the alfox alphabet from 7 to 8 terms (terms_per_word, the left-padding
rule). Expected set, by artefact kind and independently of the engine's prediction: the four codec files of
alfox (gen/software/ayehandsum/alfox/) and nothing else; no other alphabet's codec and no numeric artefact."""
from __future__ import annotations

from pathlib import Path

from repsynth.impact_cases import Case

SPEC = "spec/reps/numeric/ayehandsum.yaml"
OLD = "  - alphabet: alfox\n    symbols: 26\n    digit_base: 24\n    terms_per_word: 7\n"
NEW = "  - alphabet: alfox\n    symbols: 26\n    digit_base: 24\n    terms_per_word: 8\n"


def case(root: Path) -> Case:
    c = Case("dep05a_ayehandsum_rule", "ayehandsum")
    c.edits = [(SPEC, OLD, NEW)]
    c.expected_kinds = {"software": lambda n: n.id == "ayehandsum:alfox"}
    return c
