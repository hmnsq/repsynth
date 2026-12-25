# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of pinned upstream acquisition, pin completeness, script integration and CLI behaviour.

Network and source-tree boundaries are replaced with deterministic fixtures.
No upstream source is fetched, unpacked or built by these tests."""

from io import BytesIO
from pathlib import Path
import re
import urllib.request

from tools import upstream


def test_checksum_mismatch_refused(monkeypatch, tmp_path):
    """Verifies: tree | Design: DES-PRC-STATIC-111 | MRD PRC-06, TCH-02"""
    payload = b"fixture archive with the wrong digest"
    monkeypatch.setattr(upstream, "pins", lambda: {
        "fixture": {
            "name": "fixture",
            "version": "1",
            "url": "https://example.invalid/fixture.tar.xz",
            "sha256": "0" * 64,
            "folder": "fixture-1",
        }
    })
    monkeypatch.setenv("REPSYNTH_UPSTREAM_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(urllib.request, "urlopen", lambda url: BytesIO(payload))

    try:
        upstream.tree("fixture")
    except ValueError as exc:
        assert "SHA-256" in str(exc)
    else:
        raise AssertionError("a checksum mismatch must be refused")

    tar_dir = tmp_path / "cache/tar"
    rejected = list(tar_dir.glob("*.rejected"))
    assert len(rejected) == 1
    assert rejected[0].read_bytes() == payload
    assert not (tmp_path / "cache/src/fixture-1").exists()


def test_pins_complete():
    """Verifies: pins | Design: DES-PRC-STATIC-112 | MRD TCH-02"""
    entries = upstream.pins()
    assert entries
    assert len(entries) == len(set(entries))
    for name, pin in entries.items():
        assert pin["name"] == name
        assert pin["version"]
        assert pin["url"].startswith(("https://", "http://"))
        assert re.fullmatch(r"[0-9a-f]{64}", pin["sha256"])
        assert pin["folder"]


def test_scripts_read_pins():
    """Verifies: upstream.tree | Design: DES-PRC-STATIC-113 | MRD PRC-06"""
    root = Path(__file__).resolve().parents[2]
    qemu = (root / "tools/qemu_syntax.sh").read_text(encoding="utf-8")
    linux_prepare = (root / "tools/linux_prepare.sh").read_text(encoding="utf-8")
    linux_writer = (root / "tools/linux_arch_write.py").read_text(encoding="utf-8")
    linux_files = (root / "tools/linux_files.sh").read_text(encoding="utf-8")
    gcc_check = (root / "tools/gcc_check.sh").read_text(encoding="utf-8")
    wmtools = (root / "lanes/wmtools.py").read_text(encoding="utf-8")
    linux_lane = (root / "lanes/wmlinux.py").read_text(encoding="utf-8")
    binutils = (root / "tools/binutils_syntax.py").read_text(encoding="utf-8")

    assert 'upstream.py" qemu' in qemu
    assert "linux_arch_write.py" in linux_prepare
    assert "wmlinux.kernel_tree" in linux_writer
    assert "wmlinux.W" in linux_files
    assert "upstream.tree(name)" in linux_lane
    assert "wmtools.prepare_gcc_tree" in gcc_check
    assert "upstream.tree(self.name)" in wmtools
    assert 'upstream.tree("binutils")' in binutils


def test_main_prints_tree(monkeypatch, capsys, tmp_path):
    """Verifies: main | Design: DES-PRC-STATIC-118 | MRD PRC-06"""
    monkeypatch.setattr(upstream, "tree", lambda name: tmp_path / f"{name}-tree")
    assert upstream.main(["qemu"]) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "qemu-tree")


def test_main_refuses_unknown_name(capsys):
    """Verifies: main | Design: DES-PRC-STATIC-118 | MRD PRC-06"""
    assert upstream.main(["not-pinned"]) == 1
    assert "not pinned" in capsys.readouterr().err
