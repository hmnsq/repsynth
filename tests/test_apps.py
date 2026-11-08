# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""P8.1: application specifications validate, planted defects are refused with their path, and the example's
representation choices are measured and verified (every program reproduced the Python-integer outputs)."""
import copy
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
from repsynth.lanes import apps  # noqa: E402

EXAMPLE = ROOT / "apps" / "sensor-fusion.yaml"


def _write(tmp, d):
    p = ROOT / ".cache" / "tmp" / f"app_{tmp}.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(d))
    return p


def test_example_validates():
    apps.load_app(EXAMPLE)


@pytest.mark.parametrize("name,mutate,needle", [
    ("undefined", lambda d: d["kernel"]["steps"][0]["args"].__setitem__(0, "nosuch"), "used before it is defined"),
    ("unknown_op", lambda d: d["kernel"]["steps"][0].__setitem__("op", "div"), "kernel/steps/0/op"),
    ("no_output", lambda d: d["kernel"]["outputs"].append("ghost"), "never computed"),
    ("unknown_rep", lambda d: d["needs"]["representations"].append("posit"), "needs/representations"),
])
def test_planted_defects_are_refused(name, mutate, needle):
    d = yaml.safe_load(EXAMPLE.read_text())
    mutate(d)
    with pytest.raises(ValueError) as e:
        apps.load_app(_write(name, d))
    assert needle in str(e.value), str(e.value)


def test_kernel_semantics():
    app = apps.load_app(EXAMPLE)
    out = apps.evaluate(app, {"s1": 100, "s2": -40, "s3": 10})
    assert out == {"fused": 3 * 100 + 5 * -40 - 2 * 10 + 7, "flag": -1}


def test_report_is_measured_and_verified():
    res = json.loads((ROOT / "reports/apps/sensor-fusion.json").read_text())
    built = [c for c in res["choices"] if c.get("built")]
    assert {(c["representation"], c["mode"]) for c in built} >= {("binary_integer", "binary"), ("balanced_ternary", "base"), ("balanced_ternary", "ext")}
    assert all(c["verified"] and c["rerun_equal"] and c["per_unit"] > 0 for c in built)
    assert all(c["ratio_to_binary"] >= 1 for c in built)    # the baseline is the reference column
