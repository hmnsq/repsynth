# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""P8.3, GLB-03, WEB-01: the generated site opens from file:// on desktop and phone profiles without errors or
sideways scrolling, and the Numbers page's WebAssembly results agree with its independent implementation for
every representation and width. A planted wrong result in the WebAssembly is caught by the page."""
import base64
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECK = ROOT / "tests" / "browser" / "site_check.cjs"


def _run(docs: Path):
    r = subprocess.run(["node", str(CHECK), str(docs)], capture_output=True, text=True, timeout=600,
                       cwd=ROOT, env={**__import__("os").environ, "NODE_PATH": subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()})
    line = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "{}"
    return r.returncode, json.loads(line), r.stderr


def test_site_works_from_disk():
    subprocess.run(["python3", "-m", "repsynth", "report"], cwd=ROOT, check=True, capture_output=True)
    rc, out, err = _run(ROOT / "docs")
    assert rc == 0, (out.get("errors"), err[-1500:])
    assert len(out["numbers"]) >= 30 and all(n["ok"] for n in out["numbers"])
    assert out["pages"]["desktop:status.html"]["rows"] >= 70


def test_planted_wrong_result_is_caught(tmp_path=None):
    """Build balanced ternary's WebAssembly from a planted mutant of the reference (the trit codec maps code 01
    to 0 instead of +1, the P2.5 table-entry mutant): the page's independent check must report disagreement."""
    work = ROOT / ".cache" / "tmp" / "sitetest"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(ROOT / "docs", work)
    js = (work / "data" / "wasm.js").read_text()
    blob = json.loads(js[js.index("{"):js.rindex("}") + 1])
    mut = ROOT / ".cache" / "tmp" / "site_mutant"
    if mut.exists():
        shutil.rmtree(mut)
    shutil.copytree(ROOT / "spec/ref/balanced_ternary", mut)
    codec = (mut / "bt_codec.h").read_text()
    import re
    planted = re.sub(r"static const int lut\[4\] = \{(-?\d+), (-?\d+),", r"static const int lut[4] = {\1, 0,", codec, count=1)
    assert planted != codec
    (mut / "bt_codec.h").write_text(planted)
    subprocess.run(["clang", "--target=wasm32", "-nostdlib", "-O2", "-std=c11", f"-I{mut}", "-Wl,--no-entry", "-Wl,--export-all",
                    str(mut / "balanced_ternary.c"), "-o", str(mut / "bt.wasm")], check=True)
    blob["balanced_ternary"] = base64.b64encode((mut / "bt.wasm").read_bytes()).decode()
    (work / "data" / "wasm.js").write_text("window.REPSYNTH_WASM=" + json.dumps(blob) + ";\n")
    rc, out, err = _run(work)
    assert rc != 0
    bad = [e for e in out.get("errors", []) if e.startswith("numbers balanced_ternary")]
    assert bad and all("numbers balanced_ternary" in e or "numbers" not in e for e in out["errors"]), (out.get("errors", [])[:5], err[-500:])
    assert not [e for e in out["errors"] if e.startswith("numbers packed_decimal") or e.startswith("numbers binary_integer")]
