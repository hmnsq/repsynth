# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-A4 and WP-A5 acceptance: the generated console font shows code 0x42 as the glyph of A (swap_ab); kbd's setfont
and loadkeys parse the generated font and keymap; a C program built against the firmware header draws the encoded
bytes of "AB" exactly as the source font draws "AB"."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gen.text import console, encoding, firmware  # noqa: E402

SPEC = ROOT / "spec/reps/text/swap_ab.yaml"
SRC = Path("/usr/share/consolefonts/Lat15-Fixed16.psf.gz")


@unittest.skipUnless(SRC.exists(), "console-setup fonts absent")
class Console(unittest.TestCase):
    def test_font_and_keymap(self):
        t = encoding.load(SPEC)
        _, _, src = console.read_psf(SRC)
        with tempfile.TemporaryDirectory() as d:
            f, k = console.write(t, SRC, Path(d))
            h, w, got = console.read_psf(f)
            self.assertEqual(got["A"], src["A"])
            data = f.read_bytes()
            glyph42 = data[32 + 0x42 * 16: 32 + 0x43 * 16]
            self.assertEqual(glyph42, src["A"])             # byte 0x42 is drawn as A
            if shutil.which("psfgettable"):   # kbd parses the font offline (setfont needs a real console)
                r = subprocess.run(["psfgettable", str(f), str(Path(d) / "table.txt")], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("0x042\tU+0041", (Path(d) / "table.txt").read_text())
            if shutil.which("loadkeys"):
                r = subprocess.run(["loadkeys", "-p", str(k)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("keycode  30 = 0x0062 0x0042", k.read_text())   # the A key sends a's code 0x62 and A's code 0x42


@unittest.skipUnless(SRC.exists() and shutil.which("cc"), "fonts or C compiler absent")
class Firmware(unittest.TestCase):
    def test_header_renders(self):
        t = encoding.load(SPEC)
        _, _, src = console.read_psf(SRC)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "font.h").write_text(firmware.header(t, SRC))
            (d / "main.c").write_text('#include <stdio.h>\n#include "font.h"\nint main(int c,char**v){for(int r=0;r<16;r++){for(char*p=v[1];*p;p++){unsigned char b=font_swap_ab[(unsigned char)*p][r];for(int i=7;i>=0;i--)putchar(b>>i&1?\'#\':\'.\');}putchar(10);}return 0;}\n')
            subprocess.run(["cc", "-std=c99", "-Wall", "-o", str(d / "r"), str(d / "main.c")], check=True)
            out = subprocess.run([str(d / "r"), t.encode("AB").decode("latin-1")], capture_output=True, text=True, check=True).stdout
            want = "".join("".join("".join("#" if b >> i & 1 else "." for i in range(7, -1, -1)) for b in (src["A"][r], src["B"][r])) + "\n" for r in range(16))
            self.assertEqual(out, want)


if __name__ == "__main__":
    unittest.main(verbosity=2)
