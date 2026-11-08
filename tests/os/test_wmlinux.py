# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""G6 paired tests (written, not run). Offline checks here; the build and boot are round-4 tasks
(python3 lanes/wmlinux.py bwm --step all). Run: python3 -m unittest tests/os/test_wmlinux.py -v"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lanes"))
import wmlinux  # noqa: E402


class WmLinux(unittest.TestCase):
    def test_defconfig_has_initrd_and_console(self):
        c = wmlinux.defconfig("bwm")
        for k in ("CONFIG_BLK_DEV_INITRD=y", "CONFIG_DEVTMPFS=y", "CONFIG_BINFMT_ELF=y"):
            self.assertIn(k, c)
        self.assertIn("SPDX-License-Identifier", c)

    def test_boot_script_uses_rc2_machine(self):
        s = wmlinux.boot_script("twm", Path("k"), Path("i"))
        self.assertIn("-M twm,priv=on", s)
        self.assertIn('expect "login:"', s)
        self.assertIn("WMLINUX_LOGIN_OK", s)

    def test_userland_builds_glibc_sysroot_when_missing(self):
        src = (ROOT / "lanes/wmlinux.py").read_text()
        body = src[src.index("def userland("):src.index("def initramfs(")]
        for call in ("linux_headers(m)", "toolchain(m)", "glibc_static(m)"):
            self.assertIn(call, body)
        self.assertIn("-linux-gnu-", body)

    def test_kernel_uses_linux_triple(self):
        src = (ROOT / "lanes/wmlinux.py").read_text()
        body = src[src.index("def build_kernel("):src.index("def linux_headers(")]
        self.assertIn("-linux-gnu-", body)

    def test_userland_other_language_refused(self):
        with self.assertRaises(wmlinux.WmLinuxError):
            wmlinux.userland("bwm", "coreutils")


if __name__ == "__main__":
    unittest.main()
