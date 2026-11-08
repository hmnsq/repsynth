# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-B1 acceptance: a program whose names are Hindawi's compile-level forms of Hindi names (गिनती -> gina_tee,
योग -> yoaga, as hindawi_chain c-name gives them) is debugged in GDB; hbt and hlocals show both forms."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROM = os.environ.get("ROMENAGRI") or str(ROOT / ".cache/tiera/hindawi/work/.build/chintamani/Romenagri")
PROG = """int yoaga(int gina_tee, int ank)
{
  int jod = gina_tee + ank;
  return jod;
}
int main(void) { return yoaga(2, 3) == 5 ? 0 : 1; }
"""


@unittest.skipUnless(shutil.which("gdb") and shutil.which("cc") and os.access(os.path.join(ROM, "rmn2acii"), os.X_OK), "gdb, cc or Romenagri build absent")
class Gdb(unittest.TestCase):
    def test_both_forms(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "p.c").write_text(PROG)
            subprocess.run(["cc", "-g", "-O0", "-o", str(d / "p"), str(d / "p.c")], check=True)
            r = subprocess.run(["gdb", "-q", "-batch", "-nx", "-ex", f"source {ROOT / 'gen/debug/gdb_hindawi.py'}", "-ex", "break yoaga",
                                "-ex", "run", "-ex", "next", "-ex", "hbt", "-ex", "hlocals", "-ex", "hname main", str(d / "p")],
                               capture_output=True, text=True, env=dict(os.environ, ROMENAGRI=ROM), timeout=120)
            out = r.stdout
            self.assertIn("yoaga [योग]", out, out + r.stderr)
            self.assertIn("gina_tee [गिनती] = 2", out, out + r.stderr)
            self.assertRegex(out, r"#1  main \[[^\]]+\]")


if __name__ == "__main__":
    unittest.main(verbosity=2)
