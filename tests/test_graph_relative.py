# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""R1.2a: graph/build.ninja carries no runner path. The file written for two
different checkout roots is byte-identical and matches no absolute host path."""
import re
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
WORK = SRC / ".cache" / "tmp" / "graphrel"
PATHRE = re.compile(r"(^|[^A-Za-z0-9_.~$/-])/(home|root|tmp|Users|mnt|media)/")


def _ninja_for(name: str) -> bytes:
    d = WORK / name
    if d.exists():
        subprocess.run(["rm", "-rf", str(d)], check=True)
    d.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "-q", str(SRC), str(d)], check=True)
    code = ("import sys; sys.path.insert(0, '.'); from pathlib import Path; "
            "from repsynth import graph; r = Path('.').resolve(); "
            "graph.write_ninja(graph.all_nodes(r), r)")
    subprocess.run([sys.executable, "-c", code], cwd=d, check=True, capture_output=True)
    return (d / "graph" / "build.ninja").read_bytes()


def test_build_ninja_is_root_independent():
    a, b = _ninja_for("a"), _ninja_for("b-other-root")
    assert a == b
    hits = [l for l in a.decode().splitlines() if PATHRE.search(l)]
    assert hits == [], hits[:3]
    assert b"cd " not in a and sys.executable.encode() not in a
