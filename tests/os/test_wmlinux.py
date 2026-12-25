# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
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


def test_gcc_final_builds_libstdcxx():
    """Verifies: gcc_final | Design: DES-LANE-TOOLS-102 | MRD SELF-03

    Behaviour checked: also builds and installs all-target-libstdc++-v3 and all-target-libatomic into the sysroot
    Command: python3 -m pytest tests/os/test_wmlinux.py::test_gcc_final_builds_libstdcxx
    """
    raise NotImplementedError("DES-LANE-TOOLS-102: phase 4 test skeleton")


def test_pins_from_table():
    """Verifies: (the element) | Design: DES-LANE-LINUX-101 | MRD TCH-02, WMS-03

    Behaviour checked: read from tools/pins.yaml: Linux 6.14.0 (AD-13), glibc 2.41, BusyBox 1.36.1
    Command: python3 -m pytest tests/os/test_wmlinux.py::test_pins_from_table
    """
    import pytest
    import yaml

    pins = {p["name"]: p for p in yaml.safe_load((ROOT / "tools/pins.yaml").read_text(encoding="utf-8"))["pins"]}

    assert wmlinux._pin_version("linux") == "6.14.0" == str(pins["linux"]["version"])
    assert wmlinux._pin_version("glibc") == "2.41" == str(pins["glibc"]["version"])
    assert wmlinux._pin_version("busybox") == "1.36.1" == str(pins["busybox"]["version"])

    # Hardcoded version constants were removed in favour of tools/pins.yaml.
    for removed_const in ("LINUX", "GLIBC", "BUSYBOX"):
        assert not hasattr(wmlinux, removed_const)

    # Unknown package names are refused with LookupError by both helpers.
    with pytest.raises(LookupError):
        wmlinux._pin_version("unpinned-package-name")
    with pytest.raises(LookupError):
        wmlinux._pinned("unpinned-package-name")


def test_kernel_tree_uses_one_producer(tmp_path, monkeypatch):
    """Verifies: kernel_tree | Design: DES-LANE-LINUX-102 | MRD WMS-03

    Behaviour checked: writes gen/os/linux.arch_files(mc); the defconfig comes from the port
    Command: python3 -m pytest tests/os/test_wmlinux.py::test_kernel_tree_uses_one_producer
    """
    if str(ROOT / "gen/os") not in sys.path:
        sys.path.insert(0, str(ROOT / "gen/os"))
    import contract
    import linux

    fake_upstream = tmp_path / "upstream_linux"
    fake_upstream.mkdir()
    (fake_upstream / "Makefile").write_text("VERSION = 6\nPATCHLEVEL = 14\n", encoding="utf-8")
    (fake_upstream / "Kconfig").write_text('mainmenu "Linux"\n', encoding="utf-8")

    monkeypatch.setattr(wmlinux, "W", tmp_path / "wmlinux")
    monkeypatch.setattr(wmlinux, "_pinned", lambda name: fake_upstream if name == "linux" else (_ for _ in ()).throw(AssertionError(name)))

    tree = wmlinux.kernel_tree("bwm")
    assert tree == tmp_path / "wmlinux/bwm/linux"
    assert (tree / "Makefile").read_text(encoding="utf-8") == "VERSION = 6\nPATCHLEVEL = 14\n"
    assert not (fake_upstream / "arch").exists()

    expected = linux.arch_files(contract.machine_contract("bwm"))
    assert len(expected) == len(linux.PRODUCERS)
    for rel, text in expected.items():
        p = tree / rel
        assert p.is_file(), f"missing {rel}"
        assert p.read_text(encoding="utf-8") == text, f"mismatch in {rel}"

    # Confirm defconfig comes from gen/os/linux.arch_files, not the legacy lane defconfig().
    port_defconfig = expected["arch/bwm/configs/defconfig"]
    assert (tree / "arch/bwm/configs/defconfig").read_text(encoding="utf-8") == port_defconfig
    assert port_defconfig != wmlinux.defconfig("bwm")


def test_first_login_transcript():
    """Verifies: first_login | Design: DES-LANE-LINUX-104 | MRD D15, D19

    Behaviour checked: → the transcript from boot to a successful login and dyncheck
    Command: python3 -m pytest tests/os/test_wmlinux.py::test_first_login_transcript
    """
    raise NotImplementedError("DES-LANE-LINUX-104: phase 4 test skeleton")
