# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""PRV-01, PRF-01: every run record in records/ validates against spec/schema/run_record.schema.json; a record
in state done has exit code 0; every run step written by the runner after PRF-01 landed carries resources."""
import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "spec/schema/run_record.schema.json").read_text())
V = Draft202012Validator(SCHEMA)
PRF01_SINCE = "2026-11-06T03:00:00Z"


def _records():
    for p in sorted((ROOT / "records").glob("*.json")):
        yield p, json.loads(p.read_text(encoding="utf-8"))


def test_every_record_validates():
    bad = []
    for p, d in _records():
        errs = list(V.iter_errors(d))
        if errs:
            bad.append(f"{p.name}: {errs[0].message[:160]} at {list(errs[0].absolute_path)}")
    assert not bad, "\n".join(bad[:20]) + f"\n({len(bad)} records invalid)"


def test_runner_steps_carry_resources_since_prf01():
    missing = [p.name for p, d in _records()
               if d["packet"].startswith("run-") and d["finished_utc"] >= PRF01_SINCE
               and d["state"] != "not_built" and "resources" not in d]
    assert not missing, missing[:10]


def test_planted_defects_are_refused():
    good = {"packet": "P0.0", "step": "s", "command": "true", "exit_code": 0, "started_utc": "2026-11-06T00:00:00Z",
            "finished_utc": "2026-11-06T00:00:01Z", "inputs": {}, "outputs": {"a": "0" * 64}, "tool_versions": {},
            "image_digests": {}, "results": {}, "state": "done", "notes": ""}
    assert not list(V.iter_errors(good))
    for mutate in (lambda d: d.update(exit_code=1),                 # done with a failing exit code
                   lambda d: d.update(state="working"),             # a state outside the four
                   lambda d: d["outputs"].update(a="xyz"),          # a hash that is not a hash
                   lambda d: d.pop("notes"),                         # a missing field
                   lambda d: d.update(resources={"wall_time_s": 1})):  # resources without peaks
        d = json.loads(json.dumps(good))
        mutate(d)
        assert list(V.iter_errors(d)), d
