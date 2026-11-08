# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""PRF-01: every run step records peak memory, peak disk and wall time; the measures are real (a step that
holds 300 MB of memory and writes 200 MB of disk is measured at least that high).
PRF-02: a step whose need exceeds the free disk or the budget is not run, and the record says why.
GLB-02: heavy steps take the heavy-build lock.
Runs in a clone so the working tree is never disturbed."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent
WORK = SRC / ".cache" / "tmp" / "restest"


@pytest.fixture(scope="module")
def clone():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "-q", str(SRC), str(WORK)], check=True)
    for f in ("repsynth/resources.py", "repsynth/runner.py", "repsynth/records.py", "ops/budget.yaml"):
        shutil.copy(SRC / f, WORK / f)   # the working state under test
    return WORK


def _records(clone, it):
    out = []
    for f in sorted((clone / "records").glob(f"*_run-{it}_*.json")):
        out.append(json.loads(f.read_text()))
    return out


def test_steps_are_measured(clone):
    steps = clone / "ops" / "iterations" / "T1.steps"
    steps.write_text(
        "repsynth-base | python3 -c \"import time; b=bytearray(300*1024*1024); time.sleep(2)\"\n"
        "repsynth-base | mkdir -p .cache/tmp && python3 -c \"import os,time; open('.cache/tmp/big.bin','wb').write(os.urandom(200*1024*1024)); time.sleep(1.5); os.remove('.cache/tmp/big.bin')\"\n"
        "repsynth-base | false\n")
    r = subprocess.run([sys.executable, "-m", "repsynth", "run", "--iteration", "T1", "--native", "--fresh"],
                       cwd=clone, capture_output=True, text=True)
    assert r.returncode == 1, r.stdout[-2000:]           # the third step fails, and the run says so
    recs = _records(clone, "T1")
    assert len(recs) == 3
    mem, disk, fail = recs
    for rec in recs:
        res = rec["resources"]
        assert {"wall_time_s", "peak_memory_mb", "peak_disk_mb", "method"} <= set(res)
    assert mem["resources"]["peak_memory_mb"] >= 290, mem["resources"]
    assert disk["resources"]["peak_disk_mb"] >= 180, disk["resources"]
    assert disk["resources"]["disk_delta_mb"] < 100, disk["resources"]   # the file was removed again
    assert mem["resources"]["wall_time_s"] >= 2
    assert fail["state"] == "failed" and fail["exit_code"] == 1


def test_over_budget_step_is_not_run(clone):
    (clone / "ops" / "budget.yaml").write_text("disk_budget_gb: 8\ndisk_reserve_gb: 1\nfirst_run_estimate_gb: 100000\n")
    try:
        (clone / "ops" / "iterations" / "T2.steps").write_text("repsynth-base | touch .cache/tmp/should_not_exist\n")
        r = subprocess.run([sys.executable, "-m", "repsynth", "run", "--iteration", "T2", "--native", "--fresh"],
                           cwd=clone, capture_output=True, text=True)
        assert r.returncode == 1
        assert "NOT RUN" in r.stdout and "budget:" in r.stdout, r.stdout[-1500:]
        assert not (clone / ".cache/tmp/should_not_exist").exists()
        rec = _records(clone, "T2")[-1]
        assert rec["state"] == "not_built" and "estimate" in rec["results"]["budget"]["basis"]
    finally:
        shutil.copy(SRC / "ops/budget.yaml", clone / "ops/budget.yaml")


def test_recorded_peak_replaces_the_estimate(clone):
    from importlib import import_module
    r = subprocess.run([sys.executable, "-c",
                        "from repsynth.resources import check_budget; import json, glob;"
                        "rec=[json.load(open(f)) for f in sorted(glob.glob('records/*_run-T1_step002.json'))][-1];"
                        "print(json.dumps(check_budget(rec['results']['step_key'])))"], cwd=clone, capture_output=True, text=True)
    b = json.loads(r.stdout)
    assert b["basis"] == "recorded peak" and b["need_mb"] >= 180, b


def test_heavy_steps_take_the_lock(clone):
    r = subprocess.run([sys.executable, "-c",
                        "from repsynth.resources import is_heavy; print(is_heavy('repsynth-qemu','true'), is_heavy('repsynth-base','make -j3'), is_heavy('repsynth-base','python3 -m repsynth report'))"],
                       cwd=clone, capture_output=True, text=True)
    assert r.stdout.split() == ["True", "True", "False"], r.stdout + r.stderr
