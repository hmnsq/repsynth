# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""WP-A1 and WP-A2: the swap_ab specification loads; planted inconsistent mappings are refused; the glibc
charmap builds with localedef and iconv round-trips the corpus with the same bytes as the table."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gen.text import encoding, glibc  # noqa: E402

SPEC = ROOT / "spec/reps/text/swap_ab.yaml"
CORPUS = "ABBA abba: A Big Bad Banana, 0123456789 !\n"

_MINIMAL_POSIX_LOCALE = """\
comment_char %
escape_char /

LC_CTYPE
upper <U0041>;<U0042>;<U0043>;<U0044>;<U0045>;<U0046>;<U0047>;<U0048>;/
      <U0049>;<U004A>;<U004B>;<U004C>;<U004D>;<U004E>;<U004F>;<U0050>;/
      <U0051>;<U0052>;<U0053>;<U0054>;<U0055>;<U0056>;<U0057>;<U0058>;/
      <U0059>;<U005A>
lower <U0061>;<U0062>;<U0063>;<U0064>;<U0065>;<U0066>;<U0067>;<U0068>;/
      <U0069>;<U006A>;<U006B>;<U006C>;<U006D>;<U006E>;<U006F>;<U0070>;/
      <U0071>;<U0072>;<U0073>;<U0074>;<U0075>;<U0076>;<U0077>;<U0078>;/
      <U0079>;<U007A>
digit <U0030>;<U0031>;<U0032>;<U0033>;<U0034>;/
      <U0035>;<U0036>;<U0037>;<U0038>;<U0039>
space <U0009>;<U000A>;<U000B>;<U000C>;<U000D>;<U0020>
cntrl <U0000>;<U0001>;<U0002>;<U0003>;<U0004>;<U0005>;<U0006>;<U0007>;/
      <U0008>;<U0009>;<U000A>;<U000B>;<U000C>;<U000D>;<U000E>;<U000F>;/
      <U0010>;<U0011>;<U0012>;<U0013>;<U0014>;<U0015>;<U0016>;<U0017>;/
      <U0018>;<U0019>;<U001A>;<U001B>;<U001C>;<U001D>;<U001E>;<U001F>;/
      <U007F>
punct <U0021>;<U0022>;<U0023>;<U0024>;<U0025>;<U0026>;<U0027>;<U0028>;/
      <U0029>;<U002A>;<U002B>;<U002C>;<U002D>;<U002E>;<U002F>;<U003A>;/
      <U003B>;<U003C>;<U003D>;<U003E>;<U003F>;<U0040>;<U005B>;<U005C>;/
      <U005D>;<U005E>;<U005F>;<U0060>;<U007B>;<U007C>;<U007D>;<U007E>
blank <U0009>;<U0020>
xdigit <U0030>;<U0031>;<U0032>;<U0033>;<U0034>;<U0035>;<U0036>;<U0037>;/
       <U0038>;<U0039>;<U0041>;<U0042>;<U0043>;<U0044>;<U0045>;<U0046>;/
       <U0061>;<U0062>;<U0063>;<U0064>;<U0065>;<U0066>
toupper (<U0061>,<U0041>);(<U0062>,<U0042>);(<U0063>,<U0043>);/
        (<U0064>,<U0044>);(<U0065>,<U0045>);(<U0066>,<U0046>);/
        (<U0067>,<U0047>);(<U0068>,<U0048>);(<U0069>,<U0049>);/
        (<U006A>,<U004A>);(<U006B>,<U004B>);(<U006C>,<U004C>);/
        (<U006D>,<U004D>);(<U006E>,<U004E>);(<U006F>,<U004F>);/
        (<U0070>,<U0050>);(<U0071>,<U0051>);(<U0072>,<U0052>);/
        (<U0073>,<U0053>);(<U0074>,<U0054>);(<U0075>,<U0055>);/
        (<U0076>,<U0056>);(<U0077>,<U0057>);(<U0078>,<U0058>);/
        (<U0079>,<U0059>);(<U007A>,<U005A>)
tolower (<U0041>,<U0061>);(<U0042>,<U0062>);(<U0043>,<U0063>);/
        (<U0044>,<U0064>);(<U0045>,<U0065>);(<U0046>,<U0066>);/
        (<U0047>,<U0067>);(<U0048>,<U0068>);(<U0049>,<U0069>);/
        (<U004A>,<U006A>);(<U004B>,<U006B>);(<U004C>,<U006C>);/
        (<U004D>,<U006D>);(<U004E>,<U006E>);(<U004F>,<U006F>);/
        (<U0050>,<U0070>);(<U0051>,<U0071>);(<U0052>,<U0072>);/
        (<U0053>,<U0073>);(<U0054>,<U0074>);(<U0055>,<U0075>);/
        (<U0056>,<U0076>);(<U0057>,<U0077>);(<U0058>,<U0078>);/
        (<U0059>,<U0079>);(<U005A>,<U007A>)
END LC_CTYPE

LC_COLLATE
order_start forward
UNDEFINED
order_end
END LC_COLLATE

LC_MONETARY
int_curr_symbol ""
currency_symbol ""
mon_decimal_point ""
mon_thousands_sep ""
mon_grouping -1
positive_sign ""
negative_sign ""
int_frac_digits -1
frac_digits -1
p_cs_precedes -1
p_sep_by_space -1
n_cs_precedes -1
n_sep_by_space -1
p_sign_posn -1
n_sign_posn -1
END LC_MONETARY

LC_NUMERIC
decimal_point "<U002E>"
thousands_sep ""
grouping -1
END LC_NUMERIC

LC_TIME
abday "<U0053><U0075><U006E>";"<U004D><U006F><U006E>";/
      "<U0054><U0075><U0065>";"<U0057><U0065><U0064>";/
      "<U0054><U0068><U0075>";"<U0046><U0072><U0069>";/
      "<U0053><U0061><U0074>"
day "<U0053><U0075><U006E><U0064><U0061><U0079>";/
    "<U004D><U006F><U006E><U0064><U0061><U0079>";/
    "<U0054><U0075><U0065><U0073><U0064><U0061><U0079>";/
    "<U0057><U0065><U0064><U006E><U0065><U0073><U0064><U0061><U0079>";/
    "<U0054><U0068><U0075><U0072><U0073><U0064><U0061><U0079>";/
    "<U0046><U0072><U0069><U0064><U0061><U0079>";/
    "<U0053><U0061><U0074><U0075><U0072><U0064><U0061><U0079>"
abmon "<U004A><U0061><U006E>";"<U0046><U0065><U0062>";/
      "<U004D><U0061><U0072>";"<U0041><U0070><U0072>";/
      "<U004D><U0061><U0079>";"<U004A><U0075><U006E>";/
      "<U004A><U0075><U006C>";"<U0041><U0075><U0067>";/
      "<U0053><U0065><U0070>";"<U004F><U0063><U0074>";/
      "<U004E><U006F><U0076>";"<U0044><U0065><U0063>"
mon "<U004A><U0061><U006E><U0075><U0061><U0072><U0079>";/
    "<U0046><U0065><U0062><U0072><U0075><U0061><U0072><U0079>";/
    "<U004D><U0061><U0072><U0063><U0068>";/
    "<U0041><U0070><U0072><U0069><U006C>";/
    "<U004D><U0061><U0079>";/
    "<U004A><U0075><U006E><U0065>";/
    "<U004A><U0075><U006C><U0079>";/
    "<U0041><U0075><U0067><U0075><U0073><U0074>";/
    "<U0053><U0065><U0070><U0074><U0065><U006D><U0062><U0065><U0072>";/
    "<U004F><U0063><U0074><U006F><U0062><U0065><U0072>";/
    "<U004E><U006F><U0076><U0065><U006D><U0062><U0065><U0072>";/
    "<U0044><U0065><U0063><U0065><U006D><U0062><U0065><U0072>"
d_t_fmt "<U0025><U0061><U0020><U0025><U0062><U0020><U0025><U0065><U0020><U0025><U0048><U003A><U0025><U004D><U003A><U0025><U0053><U0020><U0025><U0059>"
d_fmt "<U0025><U006D><U002F><U0025><U0064><U002F><U0025><U0079>"
t_fmt "<U0025><U0048><U003A><U0025><U004D><U003A><U0025><U0053>"
am_pm "<U0041><U004D>";"<U0050><U004D>"
t_fmt_ampm "<U0025><U0049><U003A><U0025><U004D><U003A><U0025><U0053><U0020><U0025><U0070>"
END LC_TIME

LC_MESSAGES
yesexpr "<U005E><U005B><U0079><U0059><U005D>"
noexpr "<U005E><U005B><U006E><U004E><U005D>"
END LC_MESSAGES
"""


def _ensure_posix_i18npath(work_dir: Path) -> str | None:
    """Return an I18NPATH value providing locales/POSIX when host /usr/share/i18n lacks it."""
    if Path("/usr/share/i18n/locales/POSIX").is_file():
        return None
    existing = os.environ.get("I18NPATH", "")
    for entry in (p for p in existing.split(":") if p):
        if (Path(entry) / "locales" / "POSIX").is_file():
            return None
    i18n_root = work_dir / "i18n"
    locales_dir = i18n_root / "locales"
    locales_dir.mkdir(parents=True, exist_ok=True)
    (locales_dir / "POSIX").write_text(_MINIMAL_POSIX_LOCALE, encoding="utf-8")
    return f"{i18n_root}:{existing}" if existing else str(i18n_root)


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
            work = Path(d)
            cm = glibc.write(t, work)
            r = glibc.iconv_roundtrip(t, cm, CORPUS)
            self.assertEqual((r["encode_exit"], r["decode_exit"]), (0, 0), r)
            self.assertTrue(r["matches_table"] and r["roundtrip"], r)
            staged_i18n = _ensure_posix_i18npath(work)
            if staged_i18n is not None:
                with mock.patch.dict(os.environ, {"I18NPATH": staged_i18n}):
                    loc = glibc.build_locale(cm, work / "locale")
            else:
                loc = glibc.build_locale(cm, work / "locale")
            self.assertIn(loc.returncode, (0, 1), loc.stderr)   # 1 = warnings only, recorded by the lane
            self.assertTrue((work / "locale" / f"POSIX.{t.charset_name}" / "LC_CTYPE").exists(), loc.stderr[-800:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
