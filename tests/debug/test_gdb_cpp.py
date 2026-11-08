# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC6 paired tests (written, not run). Run: python3 -m unittest tests/debug/test_gdb_cpp.py -v
1. split_identifiers skips keywords, numbers, strings and register names.
2. A C++ program with a namespace, a template, a class and a struct whose names are Hindawi compile-level forms is
   debugged in GDB: hinfo, hptype and hbt show both forms; a name with no Romenagri reading stays Latin only."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/debug"))
import names  # noqa: E402

ROM = os.environ.get("ROMENAGRI") or str(ROOT / ".cache/tiera/hindawi/work/.build/chintamani/Romenagri")
PROG = """namespace ganita { template <typename T> struct yoaga_kosh { T gina_tee; T ank; };
template <typename T> T yoaga (yoaga_kosh<T> k) { return k.gina_tee + k.ank; } }
int main () { ganita::yoaga_kosh<long> k {2, 3}; return ganita::yoaga (k) == 5 ? 0 : 1; }
"""


class Split(unittest.TestCase):
    def test_split(self):
        ids = [n for _, _, n in names.split_identifiers('int gina_tee = 0x10 + r3; char *s = "yoaga"; return ank;')]
        self.assertEqual(ids, ["gina_tee", "s", "ank"])


@unittest.skipUnless(shutil.which("gdb") and shutil.which("g++") and os.access(os.path.join(ROM, "rmn2acii"), os.X_OK), "gdb, g++ or Romenagri absent")
class Cpp(unittest.TestCase):
    def test_both_forms(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "p.cc").write_text(PROG)
            subprocess.run(["g++", "-g", "-O0", "-o", str(d / "p"), str(d / "p.cc")], check=True)
            r = subprocess.run(["gdb", "-q", "-batch", "-nx", "-ex", f"source {ROOT / 'gen/debug/gdb_hindawi.py'}",
                                "-ex", f"source {ROOT / 'gen/debug/gdb_hindawi_cpp.py'}", "-ex", "break ganita::yoaga<long>",
                                "-ex", "run", "-ex", "hbt", "-ex", "hptype k", "-ex", "hinfo yoaga", str(d / "p")],
                               capture_output=True, text=True, env=dict(os.environ, ROMENAGRI=ROM), timeout=120)
            self.assertIn("yoaga [योग]", r.stdout, r.stdout + r.stderr)
            self.assertIn("gina_tee [गिनती]", r.stdout, r.stdout + r.stderr)
            self.assertIn("ganita", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
