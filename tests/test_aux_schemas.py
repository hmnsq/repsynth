# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Strict validation and mutation refusal tests for auxiliary spec schemas and xsc analogue notice."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from repsynth.spec import AUX_SCHEMA_PATHS, SCHEMA_PATH, _select_schema, check, load_spec  # noqa: E402
from repsynth.lanes import xsc  # noqa: E402

AUX_SAMPLE_FILES = {
    "machine_params": [
        "spec/reps/machine/params/bwmh.yaml",
        "spec/reps/machine/params/twm41.yaml",
        "spec/reps/machine/params/wm128.yaml",
        "spec/reps/machine/params/wm32l7.yaml",
        "spec/reps/machine/params/wm64e40.yaml",
        "spec/reps/machine/params/radix/wr10c20.yaml",
        "spec/reps/machine/params/radix/wr2p70x2.yaml",
        "spec/reps/machine/params/radix/wr7b23.yaml",
        "spec/reps/machine/params/radix/wr7b23l2.yaml",
    ],
    "machine_target": [
        "spec/reps/machine/targets/bwm.yaml",
        "spec/reps/machine/targets/bwmh.yaml",
        "spec/reps/machine/targets/twm.yaml",
        "spec/reps/machine/targets/twm41.yaml",
        "spec/reps/machine/targets/wm128.yaml",
        "spec/reps/machine/targets/wm32l7.yaml",
        "spec/reps/machine/targets/wm64e40.yaml",
        "spec/reps/machine/targets/wr10c20.yaml",
        "spec/reps/machine/targets/wr2p70x2.yaml",
        "spec/reps/machine/targets/wr7b23.yaml",
        "spec/reps/machine/targets/wr7b23l2.yaml",
    ],
    "machine_abi": ["spec/reps/machine/abi/wm16.yaml"],
    "machine_codes": ["spec/reps/machine/codes/bwmh.yaml"],
    "machine_device": ["spec/reps/machine/devices/uart16550.yaml"],
    "machine_encoding": ["spec/reps/machine/encodings/fixed40.yaml"],
    "machine_extension": ["spec/reps/machine/wm_priv.yaml"],
    "system_links": ["spec/reps/system/twm41.yaml"],
}


def test_aux_schemas_are_strict_draft202012_with_copyright():
    assert len(AUX_SCHEMA_PATHS) == 8
    for kind, path in AUX_SCHEMA_PATHS.items():
        assert path.is_file(), f"missing schema for {kind}: {path}"
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        assert schema.get("additionalProperties") is False, f"{kind} must forbid unknown top-level keys"
        assert schema.get("required"), f"{kind} must declare required keys"
        comment = schema.get("$comment", "")
        assert "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved." in comment
        assert "SPDX-License-Identifier:" in comment


def test_all_26_bucket_a_auxiliary_specs_validate():
    total = 0
    for kind, rel_paths in AUX_SAMPLE_FILES.items():
        for rel in rel_paths:
            total += 1
            p = ROOT / rel
            spec = load_spec(p)
            schema_path, selected_kind = _select_schema(spec, p)
            assert selected_kind == kind, f"{rel} selected {selected_kind}, expected {kind}"
            assert schema_path == AUX_SCHEMA_PATHS[kind]
            errs = check(spec, p)
            assert errs == [], f"{rel} refused: {[str(e) for e in errs]}"
    assert total == 26


def test_aux_schemas_refuse_unknown_keys_and_missing_required():
    for kind, rel_paths in AUX_SAMPLE_FILES.items():
        p = ROOT / rel_paths[0]
        base = load_spec(p)
        schema = json.loads(AUX_SCHEMA_PATHS[kind].read_text(encoding="utf-8"))

        extra = copy.deepcopy(base)
        extra["unexpected_auxiliary_key"] = 1
        assert check(extra, p), f"{kind} failed to refuse unexpected top-level key"

        first_req = schema["required"][0]
        missing = copy.deepcopy(base)
        del missing[first_req]
        assert check(missing, p), f"{kind} failed to refuse missing required key {first_req}"

        bare = copy.deepcopy(base)
        bare["_notice"] = "tbd"
        assert check(bare, p), f"{kind} failed to refuse bare 'tbd' marker"


def test_machine_params_refuses_missing_referenced_file():
    p = ROOT / "spec/reps/machine/params/bwmh.yaml"
    mutated = load_spec(p)
    mutated["parameters"]["code_table"] = "spec/reps/machine/codes/nonexistent.yaml"
    errs = check(mutated, p)
    assert any(e.path == "/parameters/code_table" for e in errs)


def test_representation_files_still_use_representation_schema():
    for rel in (
        "spec/reps/numeric/balanced_ternary.yaml",
        "spec/reps/machine/bwm.yaml",
        "spec/reps/machine/twm41.yaml",
        "spec/reps/machine/wr7b23.yaml",
    ):
        p = ROOT / rel
        spec = load_spec(p)
        schema_path, kind = _select_schema(spec, p)
        assert kind == "representation"
        assert schema_path == SCHEMA_PATH


def test_xsc_analogue_notice_matches_anasim_requirement():
    model = {
        "identity": {"id": "harmonic-oscillator", "version": "1.0.0", "title": "Harmonic oscillator"},
        "parameters": [{"name": "omega", "value": 2.0}],
        "states": [
            {"name": "x", "initial": 1.0},
            {"name": "v", "initial": 0.0},
        ],
        "equations": [
            {"der": "x", "expression": "v"},
            {"der": "v", "expression": "-omega^2 * x"},
        ],
        "horizon": {"t0": 0.0, "t1": 1.0},
    }
    terms = xsc.linear_terms(model)
    peaks = xsc.amplitudes(model, terms)
    prog, _ = xsc.analogue_program(model, terms, peaks)
    import yaml
    parsed = yaml.safe_load(prog)
    notice = parsed["_notice"]
    assert notice.startswith("© 1993\u20132026 Abhishek Choudhary. All rights reserved. AyeAI.")
    assert "\u2014" not in notice
