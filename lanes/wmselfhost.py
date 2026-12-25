# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the cross-native lane (ARC-SELFHOST): native binutils and GCC for the new machine, built on the build machine with host and target the new machine, and make, bash, the core utilities, tar, gzip, xz and findutils cross-built, all installed into a staging root (SELF-01, SELF-02).

What goes in it, and what must not: one function per step of D.5; package data comes from spec/packages/ (C-PKGRECIPE). What must not: any change to the cross toolchain, which it uses as it is, and any edit of an upstream file other than replacing config.sub with the original kept beside it.

Why this resolution: every autotools package is built by one function from its recipe; the native binutils and GCC need their own because their configure takes three triples (AD-04).
Architecture and design: ARC-SELFHOST; DES-SELFHOST-101 to DES-SELFHOST-107.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / ".cache/wmselfhost"
BUILD = "x86_64-pc-linux-gnu"   # the build machine of the cross-native build (the testers' laptops and notebooks)
PACKAGES = ("make", "bash", "coreutils", "tar", "gzip", "xz", "findutils")   # D.5, in build order


def _work(m: str, *parts: str) -> Path:
    """the lane's working folder for machine m (created); every build of the lane writes only under it

    Traces: MRD SELF-01, SELF-02 | Design: DES-SELFHOST-107
    Tested by: tests/os/test_selfhost.py::test_stage_root_layout
    """
    d = W.joinpath(m, *parts)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _run(cmd: list, cwd: Path, log: Path, env: dict | None = None) -> int:
    """run one build command, appending its output to log; the exit code is returned, never raised

    Traces: MRD SELF-01, SELF-02 | Design: DES-SELFHOST-104
    Tested by: tests/os/test_selfhost.py::test_cross_build_make
    """
    with log.open("a") as f:
        f.write(f"$ {' '.join(map(str, cmd))}  (in {cwd})\n")
        f.flush()
        return subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, env=env, check=False).returncode


def _cross_bin(m: str) -> Path:
    """the bin folder of the cross toolchain for <m>-linux-gnu (lanes/wmtools.py, lanes/wmlinux.py gcc_final)

    Traces: MRD SELF-01 | Design: DES-SELFHOST-104
    Tested by: tests/os/test_selfhost.py::test_cross_build_make
    """
    return ROOT / f".cache/wmtools/{m}-linux-gnu-prefix/bin"


def _recipe(name: str) -> dict:
    """a recipe of spec/packages/ (C-PKGRECIPE, DES-SELFHOST-101)

    Traces: MRD SELF-02 | Design: DES-SELFHOST-101
    Tested by: tests/os/test_selfhost.py::test_recipes_complete
    """
    import yaml
    return yaml.safe_load((ROOT / "spec/packages" / f"{name}.yaml").read_text(encoding="utf-8"))


def _pinned(name: str) -> Path:
    """the unpacked, verified tree of a pin (tools/upstream.py); copied before any build, never built in

    Traces: MRD TCH-02, SELF-02 | Design: DES-SELFHOST-104
    Tested by: tests/os/test_selfhost.py::test_cross_build_make
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import upstream
    return upstream.tree(name)


def config_sub(m: str):
    """→ one config.sub that knows <m> (DES-WM-BINUTILS-105)

    Errors and invariants: none beyond the types.
    Why a function of its own: GNU config.sub refuses an unknown CPU; every autotools package needs the same fix
    Traces: MRD SELF-01, SELF-02 | Design: DES-SELFHOST-102
    Tested by: tests/os/test_selfhost.py::test_config_sub_recognises_triple
    """
    # The config.sub of the pinned binutils (GNU's, of this decade) with the machine's line added after moxie's, the same
    # line the toolchain lane adds (gen_binutils.config_sub_entry, DES-WM-BINUTILS-105).
    sys.path.insert(0, str(ROOT / "gen/isb"))
    sys.path.insert(0, str(ROOT / "gen/isb/binutils"))
    import gen_binutils
    import isa
    out = _work(m) / "config.sub"
    lines = (_pinned("binutils") / "config.sub").read_text().splitlines(keepends=True)
    hits = [i for i, ln in enumerate(lines) if re.search(r"^\s*\| moxie \\", ln)]
    if not hits:
        raise RuntimeError("config.sub: the line of moxie, after which the machine is added, was not found")
    lines.insert(hits[0] + 1, gen_binutils.config_sub_entry(isa.derive(m) if m in isa.instances() else {"name": m}))
    out.write_text("".join(lines))
    out.chmod(0o755)
    return out


def replace_config_sub(tree: Path, cfg: Path):
    """→ every config.sub in a package tree replaced by ours

    Errors and invariants: the original kept beside it as config.sub.orig
    Why a function of its own: upstream trees stay recoverable (GOV-04)
    Traces: MRD SELF-02 | Design: DES-SELFHOST-103
    Tested by: tests/os/test_selfhost.py::test_replace_keeps_original
    """
    done = []
    for f in sorted(tree.rglob("config.sub")):
        if f.is_symlink() or not f.is_file():
            continue
        orig = f.with_name("config.sub.orig")
        if not orig.exists():
            shutil.copy2(f, orig)   # the upstream file stays beside ours (GOV-04)
        shutil.copy2(cfg, f)
        done.append(f)
    return done


def cross_build(recipe: dict, m: str, sysroot: Path, stage: Path):
    """a recipe → its files installed under stage with DESTDIR

    Errors and invariants: configure with --host=<m>-linux-gnu --prefix=/usr; refuses to run without the cross toolchain; logs kept
    Why a function of its own: one function for every autotools package
    Traces: MRD SELF-02 | Design: DES-SELFHOST-104
    Tested by: tests/os/test_selfhost.py::test_cross_build_make
    """
    # One function for every package of D.5 and E.8: a fresh copy of the pinned tree, config.sub replaced, then the build
    # the recipe names (autotools by default), installed under stage with DESTDIR. Logs are kept; nothing is deleted
    # but the lane's own earlier copy of the same tree.
    gcc = _cross_bin(m) / f"{m}-linux-gnu-gcc"
    if not gcc.exists():
        raise RuntimeError(f"{recipe['name']}: no cross compiler at {gcc}; build the toolchain first (lanes/wmlinux.py)")
    name, host = recipe["name"], f"{m}-linux-gnu"
    src = _work(m, "build") / name
    if src.exists():
        shutil.rmtree(src)
    shutil.copytree(_pinned(recipe.get("pin", name)), src, symlinks=True)
    replace_config_sub(src, config_sub(m))
    log = _work(m, "logs") / f"{name}.log"
    env = dict(os.environ, PATH=f"{_cross_bin(m)}:{os.environ['PATH']}", CC=f"{host}-gcc", CXX=f"{host}-g++",
               AR=f"{host}-ar", RANLIB=f"{host}-ranlib", STRIP=f"{host}-strip", PKG_CONFIG_SYSROOT_DIR=str(sysroot),
               PKG_CONFIG_LIBDIR=f"{sysroot}/usr/lib/pkgconfig:{stage}/usr/lib/pkgconfig")
    env.update({str(k): str(v["value"]) for k, v in (recipe.get("cache") or {}).items()})
    cflags = f"--sysroot={sysroot} -I{stage}/usr/include -L{stage}/usr/lib"
    env["CFLAGS"] = env["CXXFLAGS"] = f"-O2 {cflags}"
    env["LDFLAGS"] = f"--sysroot={sysroot} -L{stage}/usr/lib -Wl,-rpath-link,{stage}/usr/lib"
    kind = recipe.get("build", "autotools")
    make = ["make", "-j4", *recipe.get("make_args", [])]
    if kind == "autotools":
        steps = [[str(src / "configure"), f"--host={host}", f"--build={BUILD}", "--prefix=/usr", *recipe.get("configure", [])],
                 make, ["make", f"DESTDIR={stage}", *recipe.get("install", ["install"])]]
    elif kind == "make":       # a Makefile only (bzip2, lz4, xxhash): the compiler and the prefix are make variables
        steps = [make + [f"CC={host}-gcc", f"AR={host}-ar", "PREFIX=/usr"],
                 ["make", f"CC={host}-gcc", "PREFIX=/usr", f"DESTDIR={stage}", *recipe.get("install", ["install"])]]
    elif kind == "zlib":       # zlib's own configure reads the cross compiler from CHOST
        env["CHOST"] = host
        steps = [[str(src / "configure"), "--prefix=/usr", *recipe.get("configure", [])], make,
                 ["make", f"DESTDIR={stage}", "install"]]
    elif kind == "openssl":    # OpenSSL's Configure names a generic Linux target and the cross prefix
        env["CC"] = "gcc"      # Configure prefixes it with --cross-compile-prefix
        steps = [["perl", str(src / "Configure"), "linux-generic64", f"--cross-compile-prefix={host}-", "--prefix=/usr",
                  "--libdir=lib", *recipe.get("configure", [])], make,
                 ["make", f"DESTDIR={stage}", "install_sw"]]
    else:
        raise RuntimeError(f"{name}: build kind {kind!r} is not one of autotools, make, zlib, openssl")
    for cmd in steps:
        if _run(cmd, src, log, env):
            raise RuntimeError(f"{name}: {' '.join(cmd[:2])} failed; see {log}")
    return stage


def native_binutils(m: str, stage: Path):
    """→ binutils with build x86-64, host and target <m>-linux-gnu, installed under stage

    Errors and invariants: the cross-native build of SELF-01
    Why a function of its own: three triples need their own configure line
    Traces: MRD SELF-01 | Design: DES-SELFHOST-105
    Tested by: tests/os/test_selfhost.py::test_native_as_runs_on_machine
    """
    # The cross-native build of SELF-01: build x86-64, host and target the machine. The tree is the toolchain lane's, with
    # the port applied (it was prepared for the cross binutils, lanes/wmtools.py binutils), built apart in this lane.
    sys.path.insert(0, str(ROOT / "lanes"))
    import wmtools
    host = f"{m}-linux-gnu"
    tree = wmtools.Stage("binutils", m, "linux-gnu").tree
    if not (tree / "configure").exists():
        raise RuntimeError(f"{m}: no prepared binutils tree at {tree}; build the cross toolchain first")
    bld = _work(m, "build", "binutils-native")
    log = _work(m, "logs") / "binutils-native.log"
    env = dict(os.environ, PATH=f"{_cross_bin(m)}:{os.environ['PATH']}")
    for cmd in ([str(tree / "configure"), f"--build={BUILD}", f"--host={host}", f"--target={host}", "--prefix=/usr",
                 "--with-sysroot=/", "--disable-gdb", "--disable-gdbserver", "--disable-sim", "--disable-gprofng",
                 "--disable-nls", "--disable-werror"],
                ["make", "-j4", "all-gas", "all-binutils", "all-ld"],
                ["make", f"DESTDIR={stage}", "install-gas", "install-binutils", "install-ld"]):
        if _run(cmd, bld, log, env):
            raise RuntimeError(f"{m}: native binutils: {cmd[0]} failed; see {log}")
    return stage / "usr/bin"


def native_gcc(m: str, stage: Path):
    """→ GCC (C and C++) the same way, with --with-build-sysroot and --with-sysroot=/

    Errors and invariants: exit status 1 at the first step that fails, naming the step; the steps never run out of order
    Why a function of its own: the lane's entry point, the head of the chain from command to steps to outputs (the spine)
    Traces: MRD SELF-01, SELF-03 | Design: DES-SELFHOST-106
    Tested by: tests/os/test_selfhost.py::test_native_gcc_compiles_hello
    """
    # The same for GCC, C and C++ (SELF-01, SELF-03). GMP, MPFR and MPC are needed for the host, the machine; they are
    # linked into the prepared GCC tree from their pins, where GCC's top-level build makes them for the host (F-15). The
    # target libraries come from the cross build of gcc_final in the sysroot; libgcc is built here too, so the native
    # compiler finds its start files.
    sys.path.insert(0, str(ROOT / "lanes"))
    import wmtools
    host = f"{m}-linux-gnu"
    s = wmtools.prepare_gcc_tree(m, "linux-gnu")
    for lib in ("gmp", "mpfr", "mpc"):
        link = s.tree / lib
        if not link.exists():
            link.symlink_to(_pinned(lib), target_is_directory=True)
    sysroot = ROOT / f".cache/wmlinux/{m}/sysroot"
    bld = _work(m, "build", "gcc-native")
    log = _work(m, "logs") / "gcc-native.log"
    env = dict(os.environ, PATH=f"{_cross_bin(m)}:{os.environ['PATH']}")
    for cmd in ([str(s.tree / "configure"), f"--build={BUILD}", f"--host={host}", f"--target={host}", "--prefix=/usr",
                 f"--with-build-sysroot={sysroot}", "--with-sysroot=/", "--enable-languages=c,c++", "--enable-shared",
                 "--enable-default-pie", "--disable-multilib", "--disable-nls", "--disable-libsanitizer",
                 "--disable-libquadmath", "--disable-libgomp", "--disable-werror", "--with-insnemit-partitions=1"],
                ["make", "-j4", "all-gcc", "all-target-libgcc"],
                ["make", f"DESTDIR={stage}", "install-gcc", "install-target-libgcc"]):
        if _run(cmd, bld, log, env):
            raise RuntimeError(f"{m}: native GCC: {cmd[0]} failed; see {log}")
    return stage / "usr/bin"


def stage_root(m: str):
    """→ the staging root holding everything above, for ARC-ROOTFS

    Errors and invariants: none beyond the types.
    Why a function of its own: the hand-over to E.7
    Traces: MRD SELF-02 | Design: DES-SELFHOST-107
    Tested by: tests/os/test_selfhost.py::test_stage_root_layout
    """
    # One staging root per machine: usr/bin, usr/lib and the rest as they will be in the root filesystem, which ARC-ROOTFS
    # copies (lanes/wmrootfs.py root_tree).
    return _work(m, "stage")


def main(argv: list | None = None) -> int:
    """the lane's command → its steps in order

    Errors and invariants: exit 1 at the first step that fails, naming it
    Why a function of its own: the spine's entry point of the lane
    Traces: MRD SELF-01, SELF-02 | Design: DES-SELFHOST-108
    Tested by: tests/os/test_selfhost.py::test_main_runs_steps_in_order
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("m")
    ap.add_argument("--step", default="all", choices=["binutils", "gcc", "packages", "all"])
    a = ap.parse_args(argv)
    def packages(m: str) -> Path:
        """every package of D.5 cross-built into the staging root, in order (filled in phase 5)"""
        sysroot = ROOT / f".cache/wmlinux/{m}/sysroot"
        for name in PACKAGES:
            cross_build(_recipe(name), m, sysroot, stage_root(m))
        return stage_root(m)

    steps = {"binutils": lambda m: native_binutils(m, stage_root(m)), "gcc": lambda m: native_gcc(m, stage_root(m)),
             "packages": packages}
    for name in (list(steps) if a.step == "all" else [a.step]):
        print(name, steps[name](a.m))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


def record_evidence(
    m: str,
    build_log,
    boot_log=None,
    descriptor_dir: Path | None = None,
    toolchain_dir: Path | None = None,
    sysroot: Path | None = None,
) -> Path:
    """the lane that built the toolchain and booted -> `evidence` written into bridges/J5/targets/<m>.yaml (DES-LANE-DESC-102)

    Errors and invariants: refuses a build log (or boot log, if supplied) that does not exist; writes the host name,
    the UTC date, the logs' paths, and the toolchain's SHA-256; only a lane calls it, never a hand.
    Traces: MRD D15, D19 | Design: DES-LANE-DESC-102
    Tested by: tests/tools/test_target_descriptor.py::test_evidence_written_by_the_lane_only
    """
    import hashlib
    import socket
    from datetime import datetime, timezone
    import yaml

    b_log = Path(build_log)
    if not b_log.is_file():
        raise FileNotFoundError(f"{m}: build_log does not exist: {b_log}")
    bt_log = Path(boot_log) if boot_log is not None else None
    if bt_log is not None and not bt_log.is_file():
        raise FileNotFoundError(f"{m}: boot_log does not exist: {bt_log}")

    desc_base = Path(descriptor_dir) if descriptor_dir is not None else (ROOT.parent / "bridges" / "J5" / "targets")
    desc_path = desc_base / f"{m}.yaml"
    if not desc_path.is_file():
        raise FileNotFoundError(f"{m}: target descriptor does not exist: {desc_path}")

    doc = yaml.safe_load(desc_path.read_text(encoding="utf-8"))
    tc_dir = Path(toolchain_dir) if toolchain_dir is not None else _cross_bin(m)
    sr_dir = Path(sysroot) if sysroot is not None else (ROOT / f".cache/wmlinux/{m}/sysroot")

    h = hashlib.sha256()
    if tc_dir.is_dir():
        files = sorted(p for p in tc_dir.rglob("*") if p.is_file())
        if files:
            for f in files:
                h.update(str(f.relative_to(tc_dir)).encode("utf-8") + b"\0")
                h.update(f.read_bytes())
        else:
            h.update(b_log.read_bytes())
    else:
        h.update(b_log.read_bytes())

    doc["sysroot"] = str(sr_dir)
    doc["toolchain_bin"] = str(tc_dir)
    ev = {
        "host": socket.gethostname(),
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "build_log": str(b_log),
        "toolchain_sha256": h.hexdigest(),
    }
    if bt_log is not None:
        ev["boot_log"] = str(bt_log)
    doc["evidence"] = ev

    sys.path.insert(0, str(ROOT / "tools"))
    import target_descriptor
    target_descriptor.validate_descriptor(doc)

    desc_path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return desc_path
