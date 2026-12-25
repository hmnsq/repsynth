# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of DES-SELFHOST, written in phase 4 as skeletons that refuse, filled in phase 5, and run by the testers, never by the implementer (BUILD_PROTOCOL.md section 5).

Why this resolution: one test file per component module, as the design names it.
"""


def test_recipes_complete():
    """Verifies: (the element) | Design: DES-SELFHOST-101 | MRD SELF-02

    Behaviour checked: C-PKGRECIPE: name, version, URL, SHA-256, configure flags, cache variables for cross builds, files to install, dpkg control fields
    Command: python3 -m pytest tests/os/test_selfhost.py::test_recipes_complete
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import re
    import sys
    from pathlib import Path
    import yaml

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmselfhost

    pins = {p["name"]: p for p in yaml.safe_load((root / "tools/pins.yaml").read_text(encoding="utf-8"))["pins"]}
    hex64 = re.compile(r"^[0-9a-f]{64}$")
    required_ctrl = ("Package", "Version", "Architecture", "Maintainer", "Section", "Priority", "Description")

    # Every D.5 package in PACKAGES must load through _recipe().
    for pkg in wmselfhost.PACKAGES:
        rec = wmselfhost._recipe(pkg)
        assert rec["name"] == pkg
        assert rec["pin"] in pins

    recipe_files = sorted((root / "spec/packages").glob("*.yaml"))
    assert len(recipe_files) >= len(wmselfhost.PACKAGES)

    for rf in recipe_files:
        rec = wmselfhost._recipe(rf.stem)
        assert isinstance(rec, dict), rf.name
        assert isinstance(rec.get("name"), str) and rec["name"], rf.name
        assert str(rec.get("version", "")).strip(), rf.name

        # Source URL and SHA-256 come either from tools/pins.yaml or directly on the recipe.
        if "pin" in rec:
            pin = pins.get(rec["pin"])
            assert pin is not None, f"{rf.name}: unknown pin {rec['pin']!r}"
            assert str(pin.get("url", "")).startswith(("http://", "https://")), rf.name
            assert hex64.match(str(pin.get("sha256", ""))), rf.name
        else:
            assert str(rec.get("url", "")).strip(), rf.name
            assert str(rec.get("sha256", "")).strip(), rf.name

        # Configure flags, cache variables, and install specification.
        if "configure" in rec:
            assert isinstance(rec["configure"], list), rf.name
        if "configure_flags" in rec:
            assert isinstance(rec["configure_flags"], list), rf.name
        cache = rec.get("cache", rec.get("cache_vars"))
        assert isinstance(cache, dict), rf.name
        install = rec.get("install", rec.get("install_files"))
        assert isinstance(install, list) and len(install) >= 1, rf.name

        # Debian control fields.
        ctrl = rec.get("control")
        assert isinstance(ctrl, dict), rf.name
        for field in required_ctrl:
            assert isinstance(ctrl.get(field), str) and ctrl[field].strip(), f"{rf.name}: missing control.{field}"


def test_config_sub_recognises_triple(tmp_path, monkeypatch):
    r"""Checks: config_sub | Design: DES-SELFHOST-102 | MRD SELF-01, SELF-02

    Behaviour checked: config_sub patches a fixture config.sub containing `| moxie \` so that
    `sh config.sub <m>-linux-gnu` recognises <m>-linux-gnu; refuses a config.sub without the moxie anchor.
    Command: python3 -m pytest tests/os/test_selfhost.py::test_config_sub_recognises_triple
    """
    import subprocess
    import sys
    from pathlib import Path
    import pytest

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmselfhost

    fake_binutils = tmp_path / "binutils"
    fake_binutils.mkdir()
    orig_sub = fake_binutils / "config.sub"
    orig_sub.write_text(
        "#!/bin/sh\n"
        "triple=\"$1\"\n"
        "cpu=\"${triple%%-*}\"\n"
        "rest=\"${triple#*-}\"\n"
        "case \"$cpu\" in\n"
        "\tarm \\\n"
        "\t\t\t| moxie \\\n"
        "\t\t\t| riscv64 )\n"
        "\t\techo \"${cpu}-unknown-${rest}\"\n"
        "\t\texit 0\n"
        "\t\t;;\n"
        "\t*)\n"
        "\t\techo \"Invalid configuration '$triple': machine '$cpu' not recognized\" >&2\n"
        "\t\texit 1\n"
        "\t\t;;\n"
        "esac\n",
        encoding="utf-8",
    )
    orig_sub.chmod(0o755)

    # Unpatched fixture must reject bwm-linux-gnu.
    pre = subprocess.run(["sh", str(orig_sub), "bwm-linux-gnu"], capture_output=True, text=True)
    assert pre.returncode != 0

    monkeypatch.setattr(wmselfhost, "W", tmp_path / "wmselfhost")
    monkeypatch.setattr(wmselfhost, "_pinned", lambda name: fake_binutils if name == "binutils" else tmp_path / name)

    for m in ("bwm", "twm"):
        patched = wmselfhost.config_sub(m)
        assert patched.is_file()
        assert patched.stat().st_mode & 0o111
        res = subprocess.run(["sh", str(patched), f"{m}-linux-gnu"], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        assert res.stdout.strip() == f"{m}-unknown-linux-gnu"

    # Negative check: missing moxie anchor must raise RuntimeError.
    orig_sub.write_text("#!/bin/sh\necho no-anchor\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="moxie"):
        wmselfhost.config_sub("bwm")


def test_replace_keeps_original(tmp_path):
    """Verifies: replace_config_sub | Design: DES-SELFHOST-103 | MRD SELF-02

    Behaviour checked: → every config.sub in a package tree replaced by ours
    Command: python3 -m pytest tests/os/test_selfhost.py::test_replace_keeps_original
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmselfhost

    tree = tmp_path / "pkg"
    (tree / "build-aux").mkdir(parents=True)
    (tree / "link-dir").mkdir(parents=True)
    top_sub = tree / "config.sub"
    aux_sub = tree / "build-aux/config.sub"
    sym_sub = tree / "link-dir/config.sub"

    top_sub.write_text("#!/bin/sh\necho top-orig\n", encoding="utf-8")
    aux_sub.write_text("#!/bin/sh\necho aux-orig\n", encoding="utf-8")
    sym_sub.symlink_to(top_sub)

    replacement = tmp_path / "our_config.sub"
    replacement.write_text("#!/bin/sh\necho bwm-linux-gnu\n", encoding="utf-8")
    replacement.chmod(0o755)

    done = wmselfhost.replace_config_sub(tree, replacement)
    assert done == sorted([top_sub, aux_sub])
    assert top_sub.read_text(encoding="utf-8") == "#!/bin/sh\necho bwm-linux-gnu\n"
    assert aux_sub.read_text(encoding="utf-8") == "#!/bin/sh\necho bwm-linux-gnu\n"
    assert (tree / "config.sub.orig").read_text(encoding="utf-8") == "#!/bin/sh\necho top-orig\n"
    assert (tree / "build-aux/config.sub.orig").read_text(encoding="utf-8") == "#!/bin/sh\necho aux-orig\n"
    assert sym_sub.is_symlink()
    assert not (tree / "link-dir/config.sub.orig").exists()

    # Re-running replacement must preserve the original upstream .orig files unchanged.
    replacement2 = tmp_path / "our_config_v2.sub"
    replacement2.write_text("#!/bin/sh\necho twm-linux-gnu\n", encoding="utf-8")
    wmselfhost.replace_config_sub(tree, replacement2)
    assert top_sub.read_text(encoding="utf-8") == "#!/bin/sh\necho twm-linux-gnu\n"
    assert (tree / "config.sub.orig").read_text(encoding="utf-8") == "#!/bin/sh\necho top-orig\n"
    assert (tree / "build-aux/config.sub.orig").read_text(encoding="utf-8") == "#!/bin/sh\necho aux-orig\n"


def test_cross_build_make():
    """Verifies: cross_build | Design: DES-SELFHOST-104 | MRD SELF-02

    Behaviour checked: a recipe → its files installed under stage with DESTDIR
    Command: python3 -m pytest tests/os/test_selfhost.py::test_cross_build_make
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    raise NotImplementedError("DES-SELFHOST-104: phase 4 test skeleton")


def test_native_as_runs_on_machine():
    """Verifies: native_binutils | Design: DES-SELFHOST-105 | MRD SELF-01

    Behaviour checked: → binutils with build x86-64, host and target <m>-linux-gnu, installed under stage
    Command: python3 -m pytest tests/os/test_selfhost.py::test_native_as_runs_on_machine
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    raise NotImplementedError("DES-SELFHOST-105: phase 4 test skeleton")


def test_native_gcc_compiles_hello():
    """Verifies: native_gcc | Design: DES-SELFHOST-106 | MRD SELF-01, SELF-03

    Behaviour checked: → GCC (C and C++) the same way, with --with-build-sysroot and --with-sysroot=/
    Command: python3 -m pytest tests/os/test_selfhost.py::test_native_gcc_compiles_hello
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    raise NotImplementedError("DES-SELFHOST-106: phase 4 test skeleton")


def test_stage_root_layout(tmp_path, monkeypatch):
    """Verifies: stage_root | Design: DES-SELFHOST-107 | MRD SELF-02

    Behaviour checked: → the staging root holding everything above, for ARC-ROOTFS
    Command: python3 -m pytest tests/os/test_selfhost.py::test_stage_root_layout
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmselfhost

    monkeypatch.setattr(wmselfhost, "W", tmp_path / "wmselfhost")

    st_bwm = wmselfhost.stage_root("bwm")
    st_twm = wmselfhost.stage_root("twm")
    assert st_bwm == tmp_path / "wmselfhost/bwm/stage"
    assert st_twm == tmp_path / "wmselfhost/twm/stage"
    assert st_bwm.is_dir() and st_twm.is_dir()
    assert st_bwm != st_twm

    # Calling stage_root again preserves staged content.
    marker = st_bwm / "usr/bin/make"
    marker.parent.mkdir(parents=True)
    marker.write_text("make\n", encoding="utf-8")
    assert wmselfhost.stage_root("bwm") == st_bwm
    assert marker.read_text(encoding="utf-8") == "make\n"


def test_main_runs_steps_in_order(tmp_path, monkeypatch):
    """Verifies: (the element) | Design: DES-SELFHOST-108 | MRD SELF-01, SELF-02

    Behaviour checked: the lane's command → its steps in order
    Command: python3 -m pytest tests/os/test_selfhost.py::test_main_runs_steps_in_order
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "lanes"))
    import wmselfhost

    monkeypatch.setattr(wmselfhost, "W", tmp_path / "wmselfhost")
    events = []

    def fake_binutils(m, stage):
        events.append(("binutils", m, stage))
        return stage / "usr/bin"

    def fake_gcc(m, stage):
        events.append(("gcc", m, stage))
        return stage / "usr/bin"

    def fake_cross(recipe, m, sysroot, stage):
        events.append(("package", recipe["name"], m, stage))
        return stage

    monkeypatch.setattr(wmselfhost, "native_binutils", fake_binutils)
    monkeypatch.setattr(wmselfhost, "native_gcc", fake_gcc)
    monkeypatch.setattr(wmselfhost, "cross_build", fake_cross)

    rc = wmselfhost.main(["bwm", "--step", "all"])
    assert rc == 0
    expected_stage = tmp_path / "wmselfhost/bwm/stage"
    assert events[0] == ("binutils", "bwm", expected_stage)
    assert events[1] == ("gcc", "bwm", expected_stage)
    pkg_events = events[2:]
    assert [e[1] for e in pkg_events] == list(wmselfhost.PACKAGES)
    assert all(e[2] == "bwm" and e[3] == expected_stage for e in pkg_events)

    # Single-step execution runs only the requested step.
    events.clear()
    rc_gcc = wmselfhost.main(["twm", "--step", "gcc"])
    assert rc_gcc == 0
    assert events == [("gcc", "twm", tmp_path / "wmselfhost/twm/stage")]
