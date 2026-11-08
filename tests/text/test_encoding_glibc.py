# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-A1 and WP-A2 acceptance: the swap_ab specification loads; planted inconsistent mappings are refused; the glibc
charmap is accepted by localedef and iconv round-trips the corpus with the same bytes as the table."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gen.text import encoding, glibc  # noqa: E402

SPEC = ROOT / "spec/reps/text/swap_ab.yaml"
CORPUS = "ABBA abba: A Big Bad Banana, 0123456789 !\n"


class Encoding(unittest.TestCase):
    def test_swap(self):
        t = encoding.load(SPEC)
        self.assertEqual(t.encode("AB ab"), b"BA ba")
        self.assertEqual(t.decode(b"BA ba"), "AB ab")
        self.assertEqual(len(t.to_code), 128)

    def test_planted_clash_refused(self):
        with tempfile.TemporaryDirectory(dir=ROOT / ".cache" if (ROOT / ".cache").exists() else None) as d:
            d = Path(d)
            (d / "mappings").mkdir()
            shutil.copy(SPEC, d / "bad.yaml")
            (d / "mappings/swap_ab.csv").write_text("code_point,code\nU+0041,0x42\n")   # A -> 0x42 but B still at 0x42
            with self.assertRaisesRegex(encoding.EncodingError, "code 0x42 is given to 2 characters"):
                encoding.load(d / "bad.yaml")
            (d / "mappings/swap_ab.csv").write_text("code_point,code\nU+0041,0x42\nU+0041,0x43\n")
            with self.assertRaisesRegex(encoding.EncodingError, "mapped twice"):
                encoding.load(d / "bad.yaml")

    def test_unmapped_rejected(self):
        with self.assertRaises(encoding.EncodingError):
            encoding.load(SPEC).encode("é")


@unittest.skipUnless(shutil.which("iconv") and shutil.which("localedef"), "glibc tools absent")
class Glibc(unittest.TestCase):
    def test_charmap_iconv_localedef(self):
        t = encoding.load(SPEC)
        with tempfile.TemporaryDirectory(dir=ROOT / ".cache" if (ROOT / ".cache").exists() else None) as d:
            cm = glibc.write(t, Path(d))
            r = glibc.iconv_roundtrip(t, cm, CORPUS)
            self.assertEqual((r["encode_exit"], r["decode_exit"]), (0, 0), r)
            self.assertTrue(r["matches_table"] and r["roundtrip"], r)
            loc = glibc.build_locale(cm, Path(d) / "locale")
            self.assertIn(loc.returncode, (0, 1), loc.stderr)   # 1 = warnings only, recorded by the lane
            self.assertTrue((Path(d) / "locale" / f"POSIX.{t.charset_name}" / "LC_CTYPE").exists(), loc.stderr[-800:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
