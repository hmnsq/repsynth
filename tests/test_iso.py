# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""ISO configuration (lanes/iso.py), written, not run. The build is the laptop step `sudo python3 lanes/iso.py build`.
Run: python3 -m unittest tests/test_iso.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lanes")]
import iso  # noqa: E402
from gen.text import encoding  # noqa: E402


class Iso(unittest.TestCase):
    def test_files(self):
        t = encoding.load(ROOT / "spec/reps/text/swap_ab.yaml")
        f = iso.files(t, Path("/nonexistent"))
        cs = t.charset_name
        self.assertIn(f"config/includes.chroot/usr/share/i18n/charmaps/{cs}", f)
        self.assertIn(f"config/includes.chroot/usr/share/keymaps/{cs}.map", f)
        self.assertIn(f"localedef -f /usr/share/i18n/charmaps/{cs}", f["config/hooks/normal/9000-indic-locale.hook.chroot"])
        self.assertIn("qemu-system-misc", f["config/package-lists/indic.list.chroot"])

    def test_lb_config(self):
        self.assertIn("iso-hybrid", iso.lb_config_cmd())


if __name__ == "__main__":
    unittest.main()
