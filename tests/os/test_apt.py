# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of DES-APT, written in phase 4 as skeletons that refuse, filled in phase 5, and run by the testers, never by the implementer (BUILD_PROTOCOL.md section 5).

Why this resolution: one test file per component module, as the design names it.
"""


def test_dpkg_architecture_knows_m():
    """Verifies: cputable_line | Design: DES-APT-101 | MRD SELF-04

    Behaviour checked: one sorted cputable entry for the machine, with the architecture name in all three
    leading fields, 64-bit word size and little-endian byte order.
    Command: python3 -m pytest tests/os/test_apt.py::test_dpkg_architecture_knows_m
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmapt

    for machine in ("bwm", "twm", "wm128"):
        assert wmapt.cputable_line(machine) == f"{machine}\t{machine}\t{machine}\t64\tlittle"


def test_dpkg_runs_on_machine():
    """Verifies: build_dpkg | Design: DES-APT-102 | MRD SELF-04

    Behaviour checked: → dpkg (with --disable-dselect, --without-libselinux) and apt (CMake, -DWITH_DOC=OFF, systemd and udev off) cross-built with D.5's toolchain
    Command: python3 -m pytest tests/os/test_apt.py::test_dpkg_runs_on_machine
    """
    raise NotImplementedError("DES-APT-102: phase 4 test skeleton")


def test_apt_runs_on_machine():
    """Verifies: build_dpkg | Design: DES-APT-102 | MRD SELF-04

    Behaviour checked: → dpkg (with --disable-dselect, --without-libselinux) and apt (CMake, -DWITH_DOC=OFF, systemd and udev off) cross-built with D.5's toolchain
    Command: python3 -m pytest tests/os/test_apt.py::test_apt_runs_on_machine
    """
    raise NotImplementedError("DES-APT-102: phase 4 test skeleton")


def test_pack_control_fields(tmp_path):
    """Verifies: pack | Design: DES-APT-103 | MRD SELF-04

    Behaviour checked: → <name>_<version>_<m>.deb by dpkg-deb --build on the build machine, with the recipe's control fields and Architecture: <m>
    Command: python3 -m pytest tests/os/test_apt.py::test_pack_control_fields
    """
    import io
    import shutil
    import subprocess
    import sys
    import tarfile
    from pathlib import Path
    import yaml

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmapt

    tree = tmp_path / "tree"
    (tree / "usr/bin").mkdir(parents=True)
    (tree / "usr/share/doc/make").mkdir(parents=True)
    (tree / "usr/bin/make").write_bytes(b"#!/bin/sh\necho make\n")
    (tree / "usr/bin/make").chmod(0o755)
    (tree / "usr/bin/gmake").symlink_to("make")
    (tree / "usr/share/doc/make/README").write_text("GNU make\n", encoding="utf-8")

    recipe = yaml.safe_load((root / "spec/packages/make.yaml").read_text(encoding="utf-8"))
    out_dir = tmp_path / "debs"

    for machine in ("bwm", "twm"):
        deb = wmapt.pack(recipe, tree, out_dir, m=machine)
        assert deb == out_dir / f"make_4.4.1-1_{machine}.deb"
        assert deb.is_file()

        raw = deb.read_bytes()
        assert raw.startswith(b"!<arch>\n")

        # Parse ar members and confirm Debian binary package layout.
        members = {}
        pos = 8
        while pos + 60 <= len(raw):
            hdr = raw[pos : pos + 60]
            name = hdr[:16].decode("ascii").strip().rstrip("/")
            size = int(hdr[48:58].decode("ascii").strip())
            members[name] = raw[pos + 60 : pos + 60 + size]
            pos += 60 + size + (size % 2)
        assert list(members) == ["debian-binary", "control.tar.xz", "data.tar.xz"]
        assert members["debian-binary"] == b"2.0\n"

        ctrl_text = wmapt._extract_deb_control(deb)
        fields = dict(line.split(": ", 1) for line in ctrl_text.strip().splitlines())
        assert fields["Package"] == "make"
        assert fields["Version"] == "4.4.1-1"
        assert fields["Architecture"] == machine
        assert fields["Maintainer"] == recipe["control"]["Maintainer"]
        assert fields["Section"] == recipe["control"]["Section"]
        assert fields["Priority"] == recipe["control"]["Priority"]
        assert fields["Description"] == recipe["control"]["Description"]

        # Confirm root ownership and payload entries inside data.tar.xz.
        with tarfile.open(fileobj=io.BytesIO(members["data.tar.xz"]), mode="r:xz") as tf:
            infos = {m.name: m for m in tf.getmembers()}
            assert "./usr/bin/make" in infos
            assert "./usr/bin/gmake" in infos
            assert infos["./usr/bin/gmake"].issym()
            assert infos["./usr/bin/gmake"].linkname == "make"
            assert "./usr/share/doc/make/README" in infos
            for ti in infos.values():
                assert ti.uid == 0 and ti.gid == 0
                assert ti.uname == "root" and ti.gname == "root"

        # Cross-check unconditionally with host dpkg-deb.
        dpkg_deb = shutil.which("dpkg-deb")
        assert dpkg_deb, "dpkg-deb must be present on the host to validate .deb archives"
        for key, expected in (("Package", "make"), ("Version", "4.4.1-1"), ("Architecture", machine)):
            r = subprocess.run([dpkg_deb, "--field", str(deb), key], capture_output=True, text=True, check=True)
            assert r.stdout.strip() == expected

    # Confirm Depends field is preserved when declared by a recipe.
    dep_recipe = yaml.safe_load((root / "spec/packages/ayedrive.yaml").read_text(encoding="utf-8"))
    dep_deb = wmapt.pack(dep_recipe, tree, out_dir, m="bwm")
    dep_ctrl = wmapt._extract_deb_control(dep_deb)
    assert f"Depends: {dep_recipe['control']['Depends']}" in dep_ctrl


def test_repository_indexes(tmp_path):
    """Verifies: repository | Design: DES-APT-104 | MRD SELF-04

    Behaviour checked: → pool/ and dists/local/main/binary-<m>/Packages and Release, by apt-ftparchive on the build machine; sources entries for "sources can be gathered"
    Command: python3 -m pytest tests/os/test_apt.py::test_repository_indexes
    """
    import gzip
    import hashlib
    import sys
    from pathlib import Path
    import yaml

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmapt

    tree = tmp_path / "stage"
    (tree / "usr/bin").mkdir(parents=True)
    (tree / "usr/bin/tool").write_bytes(b"binary-payload\n")

    debs_dir = tmp_path / "debs"
    debs = []
    for pkg_name in ("make", "gzip"):
        rec = yaml.safe_load((root / "spec/packages" / f"{pkg_name}.yaml").read_text(encoding="utf-8"))
        debs.append(wmapt.pack(rec, tree, debs_dir, m="bwm"))

    repo_dir = tmp_path / "repo"
    out = wmapt.repository(debs, repo_dir, m="bwm")
    assert out == repo_dir

    pkg_file = repo_dir / "dists/local/main/binary-bwm/Packages"
    pkg_gz = repo_dir / "dists/local/main/binary-bwm/Packages.gz"
    src_file = repo_dir / "dists/local/main/source/Sources"
    src_gz = repo_dir / "dists/local/main/source/Sources.gz"
    rel_file = repo_dir / "dists/local/Release"
    sources_list = tmp_path / "etc/apt/sources.list.d/local.list"
    for p in (pkg_file, pkg_gz, src_file, src_gz, rel_file, sources_list):
        assert p.is_file(), f"missing {p}"

    pkg_bytes = pkg_file.read_bytes()
    gz_bytes = pkg_gz.read_bytes()
    assert gzip.decompress(gz_bytes) == pkg_bytes

    src_bytes = src_file.read_bytes()
    src_gz_bytes = src_gz.read_bytes()
    assert gzip.decompress(src_gz_bytes) == src_bytes

    stanzas = [s for s in pkg_bytes.decode("utf-8").strip().split("\n\n") if s.strip()]
    assert len(stanzas) == 2
    by_pkg = {}
    for st in stanzas:
        fields = dict(line.split(": ", 1) for line in st.splitlines() if ": " in line)
        by_pkg[fields["Package"]] = fields

    assert sorted(by_pkg) == ["gzip", "make"]
    for deb in debs:
        pkg_name = deb.name.split("_", 1)[0]
        copied = repo_dir / "pool/main" / pkg_name[0] / pkg_name / deb.name
        assert copied.is_file()
        raw = copied.read_bytes()
        entry = by_pkg[pkg_name]
        assert entry["Architecture"] == "bwm"
        assert entry["Filename"] == f"pool/main/{pkg_name[0]}/{pkg_name}/{deb.name}"
        assert entry["Size"] == str(len(raw))
        assert entry["SHA256"] == hashlib.sha256(raw).hexdigest()

    src_stanzas = [s for s in src_bytes.decode("utf-8").strip().split("\n\n") if s.strip()]
    assert len(src_stanzas) == 2
    src_pkgs = sorted(
        dict(line.split(": ", 1) for line in st.splitlines() if ": " in line)["Package"]
        for st in src_stanzas
    )
    assert src_pkgs == ["gzip", "make"]

    release_txt = rel_file.read_text(encoding="utf-8")
    assert "Origin: repsynth\n" in release_txt
    assert "Label: repsynth-bwm\n" in release_txt
    assert "Suite: local\n" in release_txt
    assert "Codename: local\n" in release_txt
    assert "Architectures: bwm\n" in release_txt
    assert "Components: main\n" in release_txt
    for rel_entry, data in (
        ("main/binary-bwm/Packages", pkg_bytes),
        ("main/binary-bwm/Packages.gz", gz_bytes),
        ("main/source/Sources", src_bytes),
        ("main/source/Sources.gz", src_gz_bytes),
    ):
        assert hashlib.sha256(data).hexdigest() in release_txt
        assert rel_entry in release_txt

    sl_lines = sources_list.read_text(encoding="utf-8").strip().splitlines()
    assert sl_lines == [
        "deb [trusted=yes] file:/var/local/repo local main",
        "deb-src [trusted=yes] file:/var/local/repo local main",
    ]


def test_handover_transcript():
    """Verifies: handover_check | Design: DES-APT-105 | MRD D17, INT-15

    Behaviour checked: → the transcript on the booted machine of apt update, apt install <pkg>, apt source <pkg> from the local repository, and a native gcc hello.c && ./a.out
    Command: python3 -m pytest tests/os/test_apt.py::test_handover_transcript
    """
    raise NotImplementedError("DES-APT-105: phase 4 test skeleton")


def test_main_runs_steps_in_order(tmp_path, monkeypatch):
    """Verifies: (the element) | Design: DES-APT-106 | MRD SELF-04, D17

    Behaviour checked: as above for the package manager
    Command: python3 -m pytest tests/os/test_apt.py::test_main_runs_steps_in_order
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmapt

    events = []
    packed_recipes = []

    def fake_dpkg(m, sysroot, stage):
        events.append(("dpkg", m))
        return stage

    def fake_apt(m, sysroot, stage):
        events.append(("apt", m))
        return stage / f"toolchain-{m}.cmake"

    def fake_pack(rec, stage, debs_dir, m=None):
        if not packed_recipes:
            events.append(("packages", m))
        packed_recipes.append(rec["name"])
        debs_dir.mkdir(parents=True, exist_ok=True)
        p = debs_dir / f"{rec['name']}_{rec['version']}_{m}.deb"
        p.write_bytes(b"stub")
        return p

    def fake_repo(debs, repo_dir, m="bwm"):
        events.append(("repository", m, len(debs)))
        return repo_dir

    def fake_handover(m, out):
        events.append(("handover", m))
        return out

    monkeypatch.setattr(wmapt, "cross_dpkg", fake_dpkg)
    monkeypatch.setattr(wmapt, "cross_apt", fake_apt)
    monkeypatch.setattr(wmapt, "pack_deb", fake_pack)
    monkeypatch.setattr(wmapt, "apt_repo", fake_repo)
    monkeypatch.setattr(wmapt, "handover_transcript", fake_handover)

    expected_recipes = sorted(f.stem for f in (root / "spec/packages").glob("*.yaml"))
    rc = wmapt.main(["bwm", "--stage", "all", "--out", str(tmp_path)])
    assert rc == 0
    assert [e[0] for e in events] == ["dpkg", "apt", "packages", "repository", "handover"]
    assert all(e[1] == "bwm" for e in events)
    assert len(packed_recipes) == len(expected_recipes)
    assert events[3][2] == len(expected_recipes)

    # Confirm a single-stage invocation runs only that stage.
    events.clear()
    rc_single = wmapt.main(["twm", "--stage", "repository", "--out", str(tmp_path)])
    assert rc_single == 0
    assert [e[0] for e in events] == ["repository"]
    assert events[0][1] == "twm"
