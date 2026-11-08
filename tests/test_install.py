# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""CLI-06: the harness installs with pipx, and the installed command works on this checkout (found from the
current directory or from REPSYNTH_ROOT), printing the notices with --version (GOV-09)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / ".cache" / "tmp" / "pipxtest"


def test_pipx_install_and_run():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    env = {**os.environ, "PIPX_HOME": str(WORK / "pipx"), "PIPX_BIN_DIR": str(WORK / "bin"), "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    subprocess.run([sys.executable, "-m", "venv", str(WORK / "tools")], check=True)
    subprocess.run([str(WORK / "tools/bin/pip"), "install", "-q", "pipx"], check=True, env=env)
    r = subprocess.run([str(WORK / "tools/bin/pipx"), "install", str(ROOT)], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    exe = WORK / "bin" / "repsynth"
    v = subprocess.run([str(exe), "--version"], capture_output=True, text=True, env=env)
    assert v.returncode == 0 and "© 1993–2026 Abhishek Choudhary" in v.stdout and "GPL-3.0-or-later" in v.stdout, v.stdout + v.stderr
    # inside the checkout: the tree is found from the current directory
    c = subprocess.run([str(exe), "spec", "check", "spec/reps/numeric/balanced_ternary.yaml"], cwd=ROOT, capture_output=True, text=True, env=env)
    assert c.returncode == 0 and "VALID" in c.stdout, c.stdout + c.stderr
    # elsewhere: REPSYNTH_ROOT names the checkout
    c2 = subprocess.run([str(exe), "spec", "check", str(ROOT / "spec/reps/numeric/packed_decimal.yaml")], cwd=WORK,
                        capture_output=True, text=True, env={**env, "REPSYNTH_ROOT": str(ROOT)})
    assert c2.returncode == 0 and "VALID" in c2.stdout, c2.stdout + c2.stderr
