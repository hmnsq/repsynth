# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of DES-ROOTFS, written in phase 4 as skeletons that refuse, filled in phase 5, and run by the testers, never by the implementer (BUILD_PROTOCOL.md section 5).

Why this resolution: one test file per component module, as the design names it.
"""


def test_merge_refuses_conflict(tmp_path):
    """Verifies: merge | Design: DES-ROOTFS-101 | MRD SELF-02

    Behaviour checked: the staging roots of D.5, the glibc and libstdc++ shared libraries, BusyBox, the encoding's locale, and E.8's packages → one root
    Command: python3 -m pytest tests/os/test_rootfs.py::test_merge_refuses_conflict
    """
    import sys
    from pathlib import Path
    import pytest

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmrootfs

    # Disjoint stages sharing directories merge cleanly, preserving files and symlinks.
    s1 = tmp_path / "stage1"
    s2 = tmp_path / "stage2"
    (s1 / "usr/bin").mkdir(parents=True)
    (s1 / "etc").mkdir(parents=True)
    (s1 / "usr/bin/gcc").write_text("gcc-bin\n", encoding="utf-8")
    (s1 / "usr/bin/cc").symlink_to("gcc")
    (s1 / "etc/hostname").write_text("bwm\n", encoding="utf-8")

    (s2 / "usr/bin").mkdir(parents=True)
    (s2 / "usr/lib").mkdir(parents=True)
    (s2 / "usr/bin/busybox").write_text("busybox-bin\n", encoding="utf-8")
    (s2 / "usr/lib/libc.so.6").write_bytes(b"\x7fELF")

    merged = wmrootfs.merge([s1, s2], tmp_path / "merged")
    assert (merged / "usr/bin/gcc").read_text(encoding="utf-8") == "gcc-bin\n"
    assert (merged / "usr/bin/cc").is_symlink()
    assert str((merged / "usr/bin/cc").readlink()) == "gcc"
    assert (merged / "usr/bin/busybox").read_text(encoding="utf-8") == "busybox-bin\n"
    assert (merged / "usr/lib/libc.so.6").read_bytes() == b"\x7fELF"
    assert (merged / "etc/hostname").read_text(encoding="utf-8") == "bwm\n"

    # A path provided by two stages is refused, naming the path and both stages, leaving output untouched.
    s3 = tmp_path / "stage3"
    (s3 / "usr/bin").mkdir(parents=True)
    (s3 / "usr/bin/gcc").write_text("other-gcc\n", encoding="utf-8")
    out_conflict = tmp_path / "should_not_exist"
    with pytest.raises(FileExistsError) as exc_info:
        wmrootfs.merge([s1, s3], out_conflict)
    msg = str(exc_info.value)
    assert "usr/bin/gcc" in msg
    assert str(s1) in msg and str(s3) in msg
    assert not out_conflict.exists()

    # A missing stage directory raises FileNotFoundError.
    with pytest.raises(FileNotFoundError):
        wmrootfs.merge([tmp_path / "missing_stage"], tmp_path / "out_missing")


def test_image_lists_tools(tmp_path):
    """Verifies: image | Design: DES-ROOTFS-102 | MRD SELF-02, SELF-05

    Behaviour checked: → root.ext4 by mke2fs -t ext4 -d <root> (e2fsprogs 1.47.4), no root privilege
    Command: python3 -m pytest tests/os/test_rootfs.py::test_image_lists_tools
    """
    import re
    import shutil
    import subprocess
    import sys
    from pathlib import Path
    import pytest

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmrootfs

    tree = tmp_path / "root"
    (tree / "usr/bin").mkdir(parents=True)
    (tree / "bin").mkdir(parents=True)
    (tree / "etc").mkdir(parents=True)
    for rel, content in (
        ("usr/bin/gcc", "#!/bin/sh\n"),
        ("usr/bin/make", "#!/bin/sh\n"),
        ("bin/sh", "#!/bin/sh\n"),
        ("etc/hostname", "bwm\n"),
        ("etc/passwd", "root::0:0:root:/root:/bin/sh\n"),
    ):
        p = tree / rel
        p.write_text(content, encoding="utf-8")
        if rel.startswith(("usr/bin/", "bin/")):
            p.chmod(0o755)

    img = wmrootfs.image(tree, 16)
    assert img == tmp_path / "root.ext4"
    assert img.is_file()
    assert img.stat().st_size == 16 * 1024 * 1024

    debugfs = shutil.which("debugfs") or "/usr/sbin/debugfs"
    ls_bin = subprocess.run([debugfs, "-R", "ls -l /usr/bin", str(img)], capture_output=True, text=True, check=True)
    assert "gcc" in ls_bin.stdout
    assert "make" in ls_bin.stdout

    ls_etc = subprocess.run([debugfs, "-R", "ls -l /etc", str(img)], capture_output=True, text=True, check=True)
    assert "hostname" in ls_etc.stdout
    assert "passwd" in ls_etc.stdout

    stat_gcc = subprocess.run([debugfs, "-R", "stat /usr/bin/gcc", str(img)], capture_output=True, text=True, check=True)
    assert re.search(r"User:\s+0\b", stat_gcc.stdout), stat_gcc.stdout
    assert re.search(r"Group:\s+0\b", stat_gcc.stdout), stat_gcc.stdout

    # Input validation checks.
    with pytest.raises(ValueError):
        wmrootfs.image(tree, 0)
    with pytest.raises(FileNotFoundError):
        wmrootfs.image(tmp_path / "no_such_root", 16)


def test_etc_files_minimal():
    """Verifies: etc_files | Design: DES-ROOTFS-103 | MRD SELF-04

    Behaviour checked: → /etc/passwd, group, shadow (root with no password, as the initramfs), fstab, hostname, apt/sources.list.d/local.list
    Command: python3 -m pytest tests/os/test_rootfs.py::test_etc_files_minimal
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmrootfs

    expected_keys = {
        "etc/passwd",
        "etc/group",
        "etc/shadow",
        "etc/fstab",
        "etc/hostname",
        "etc/apt/sources.list.d/local.list",
    }
    for machine in ("bwm", "twm"):
        files = wmrootfs.etc_files(machine)
        assert set(files) == expected_keys
        assert files["etc/passwd"] == "root::0:0:root:/root:/bin/sh\n"
        assert files["etc/group"] == "root:x:0:\n"
        assert files["etc/shadow"].startswith("root::0:")
        assert "/dev/vda / ext4" in files["etc/fstab"]
        assert "proc /proc proc" in files["etc/fstab"]
        assert "sysfs /sys sysfs" in files["etc/fstab"]
        assert "devtmpfs /dev devtmpfs" in files["etc/fstab"]
        assert files["etc/hostname"] == f"{machine}\n"
        local_list = files["etc/apt/sources.list.d/local.list"]
        assert "deb [trusted=yes]" in local_list
        assert "deb-src [trusted=yes]" in local_list


def test_main_runs_steps_in_order(tmp_path, monkeypatch, capsys):
    """Verifies: (the element) | Design: DES-ROOTFS-104 | MRD SELF-02

    Behaviour checked: as above for the root filesystem
    Command: python3 -m pytest tests/os/test_rootfs.py::test_main_runs_steps_in_order
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmrootfs

    monkeypatch.setattr(wmrootfs, "ROOT", tmp_path)

    selfhost_stage = tmp_path / ".cache/wmselfhost/bwm/stage"
    (selfhost_stage / "usr/bin").mkdir(parents=True)
    (selfhost_stage / "usr/bin/gcc").write_text("gcc\n", encoding="utf-8")

    extra_stage = tmp_path / "extra"
    (extra_stage / "bin").mkdir(parents=True)
    (extra_stage / "bin/busybox").write_text("busybox\n", encoding="utf-8")

    order = []
    real_etc = wmrootfs.etc_files
    real_merge = wmrootfs.merge
    real_image = wmrootfs.image

    def track_etc(m):
        order.append("etc")
        return real_etc(m)

    def track_merge(stages, out):
        order.append("merge")
        return real_merge(stages, out)

    def track_image(root_dir, size_mib):
        order.append(("image", size_mib))
        return real_image(root_dir, size_mib)

    monkeypatch.setattr(wmrootfs, "etc_files", track_etc)
    monkeypatch.setattr(wmrootfs, "merge", track_merge)
    monkeypatch.setattr(wmrootfs, "image", track_image)

    rc = wmrootfs.main(["bwm", "--step", "all", "--size-mib", "16", "--stage", str(extra_stage)])
    assert rc == 0
    assert order == ["etc", "merge", ("image", 16)]
    assert (tmp_path / ".cache/wmrootfs/bwm/root.ext4").is_file()
    assert (tmp_path / ".cache/wmrootfs/bwm/root/etc/hostname").read_text(encoding="utf-8") == "bwm\n"
    assert (tmp_path / ".cache/wmrootfs/bwm/root/bin/busybox").is_file()

    # Failure in merge exits 1, names the step on stderr, and stops before image.
    order.clear()
    rc_fail = wmrootfs.main(["twm", "--step", "all", "--size-mib", "16"])
    captured = capsys.readouterr()
    assert rc_fail == 1
    assert order == ["etc", "merge"]
    assert "merge:" in captured.err
