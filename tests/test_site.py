# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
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


def test_site_works_from_disk(tmp_path):
    from repsynth import report, site

    resume = report.resume_text(ROOT)
    assert "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved." in resume
    assert "SPDX-License-Identifier: CC-BY-SA-4.0" in resume

    docs_out = tmp_path / "docs"
    site.build_site(ROOT, docs_dir=docs_out)
    for html_name in ("index.html", "status.html", "isa.html", "numbers.html", "substrates.html"):
        text = (docs_out / html_name).read_text(encoding="utf-8")
        assert "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved." in text, html_name
        assert "SPDX-License-Identifier: CC-BY-SA-4.0" in text, html_name

    rc, out, err = _run(docs_out)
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


def test_notebooks_parse():
    """Checks: notebooks/*.ipynb | Design: DES-REL-102 | MRD REL-02, D17

    Behaviour checked: every notebook under notebooks/ parses as valid nbformat-4 JSON, and
    notebooks/05_self_hosting_and_apt.ipynb exists with the required copyright/CC-BY-SA-4.0 notice,
    zero em dashes, and commands for D.5 (wmselfhost), E.7 (wmrootfs), and E.8 (wmapt).
    Command: python3 -m pytest tests/test_site.py::test_notebooks_parse
    """
    nb_dir = ROOT / "notebooks"
    nb_files = sorted(nb_dir.glob("*.ipynb"))
    names = [p.name for p in nb_files]
    assert "05_self_hosting_and_apt.ipynb" in names
    assert len(nb_files) >= 6

    for p in nb_files:
        raw = p.read_text(encoding="utf-8")
        nb = json.loads(raw)
        assert nb.get("nbformat") == 4, p.name
        assert isinstance(nb.get("cells"), list) and len(nb["cells"]) > 0, p.name
        for cell in nb["cells"]:
            assert cell.get("cell_type") in ("markdown", "code", "raw"), p.name
            assert "source" in cell, p.name

    nb05_raw = (nb_dir / "05_self_hosting_and_apt.ipynb").read_text(encoding="utf-8")
    assert "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved." in nb05_raw
    assert "SPDX-License-Identifier: CC-BY-SA-4.0" in nb05_raw
    assert "\u2014" not in nb05_raw
    assert "lanes/wmselfhost.py" in nb05_raw
    assert "lanes/wmrootfs.py" in nb05_raw
    assert "lanes/wmapt.py" in nb05_raw
