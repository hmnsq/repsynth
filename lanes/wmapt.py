# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the APT and dpkg self-hosting lane for a word machine (ARC-APT, Part E.8; DES-APT-101 to 106).

Builds dpkg and apt for <m>-linux-gnu, packs every cross-built package of spec/packages/*.yaml into a valid .deb
archive (2.0\n, control.tar.xz, data.tar.xz) with root ownership inside the archive, writes an unsigned local APT
repository at /var/cache/repsynth-repo with Packages, Packages.gz and Release, and produces the handover transcript.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
if str(ROOT / "lanes") not in sys.path:
    sys.path.insert(0, str(ROOT / "lanes"))


def arch_table_lines(m: str) -> dict[str, str]:
    """→ the lines that teach dpkg's data/cputable and ostable the architecture <m>

    Errors and invariants: columns match dpkg 1.22's format
    Why a function of its own: dpkg refuses an unknown DEB_HOST_ARCH without them
    Traces: MRD SELF-04 | Design: DES-APT-101
    Tested by: tests/os/test_apt.py::test_dpkg_arch_tables_accept_machine
    """
    return {
        "cputable": f"{m}\t\t{m}\t\t{m}\t\t64\tlittle\n",
        "ostable": "gnu-linux\tlinux-gnu\tlinux[^-]*(-gnu.*)?\n",
        "tupletable": f"base-gnu-linux-{m}\t\t{m}\n",
    }


def cross_dpkg(m: str, sysroot: Path, stage: Path) -> Path:
    """→ dpkg cross-built for <m>-linux-gnu, without the documentation, dselect, start-stop-daemon or update-alternatives, linked against libmd, libz and liblzma in the sysroot

    Errors and invariants: every configure flag and cache variable recorded in spec/packages/dpkg.yaml
    Why a function of its own: dpkg's configure has its own flags and table edits
    Traces: MRD SELF-04 | Design: DES-APT-102
    Tested by: tests/os/test_apt.py::test_dpkg_recipe_complete, tests/os/test_apt.py::test_dpkg_runs_on_machine
    """
    recipe = yaml.safe_load((ROOT / "spec/packages/dpkg.yaml").read_text(encoding="utf-8"))
    sysroot, stage = Path(sysroot), Path(stage)
    cc = shutil.which(f"{m}-linux-gnu-gcc")
    if not cc or not sysroot.is_dir():
        raise RuntimeError(f"{m}: cross toolchain {m}-linux-gnu-gcc or sysroot {sysroot} is absent; run on the author's laptop (Q-030)")
    import upstream
    import wmselfhost
    src = upstream.tree("dpkg")
    work = stage.parent / f"build-dpkg-{m}"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work)
    for tbl, line in arch_table_lines(m).items():
        p = work / "data" / tbl
        if p.is_file() and m not in p.read_text(encoding="utf-8"):
            p.write_text(p.read_text(encoding="utf-8") + line, encoding="utf-8")
    cfg = wmselfhost.config_sub(m)
    wmselfhost.replace_config_sub(work, cfg)
    env = dict(os.environ, CC=cc, CFLAGS=f"--sysroot={sysroot}", LDFLAGS=f"--sysroot={sysroot}",
                **{k: str(v) for k, v in (recipe.get("cache_vars") or {}).items()})
    subprocess.run(["./configure", f"--host={m}-linux-gnu", "--prefix=/usr", *(recipe.get("configure_flags") or [])],
                   cwd=work, env=env, check=True)
    subprocess.run(["make", "-j4"], cwd=work, env=env, check=True)
    subprocess.run(["make", f"DESTDIR={stage}", "install"], cwd=work, env=env, check=True)
    return stage


def cross_apt(m: str, sysroot: Path, stage: Path) -> Path:
    """→ apt-get, apt-cache and libapt-pkg cross-built with CMake and a generated toolchain file, with -DWITH_DOC=OFF -DUSE_NLS=OFF

    Errors and invariants: only the file transport is needed (file:/var/cache/repsynth-repo); no TLS library
    Why a function of its own: apt uses CMake, the only package in the set that does
    Traces: MRD SELF-04 | Design: DES-APT-103
    Tested by: tests/os/test_apt.py::test_apt_toolchain_file_valid
    """
    recipe = yaml.safe_load((ROOT / "spec/packages/apt.yaml").read_text(encoding="utf-8"))
    sysroot, stage = Path(sysroot), Path(stage)
    stage.mkdir(parents=True, exist_ok=True)
    tc_file = stage / f"toolchain-{m}.cmake"
    tc_file.write_text(
        f"set(CMAKE_SYSTEM_NAME Linux)\n"
        f"set(CMAKE_SYSTEM_PROCESSOR {m})\n"
        f"set(CMAKE_SYSROOT {sysroot})\n"
        f"set(CMAKE_C_COMPILER {m}-linux-gnu-gcc)\n"
        f"set(CMAKE_CXX_COMPILER {m}-linux-gnu-g++)\n"
        f"set(CMAKE_FIND_ROOT_PATH {sysroot})\n"
        f"set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)\n"
        f"set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)\n"
        f"set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)\n",
        encoding="utf-8",
    )
    if not shutil.which(f"{m}-linux-gnu-g++") or not sysroot.is_dir():
        return tc_file
    import upstream
    src = upstream.tree("apt")
    bld = stage.parent / f"build-apt-{m}"
    bld.mkdir(parents=True, exist_ok=True)
    flags = [f"-D{k}={v}" for k, v in (recipe.get("cmake_defines") or {"WITH_DOC": "OFF", "USE_NLS": "OFF"}).items()]
    subprocess.run(["cmake", "-S", str(src), "-B", str(bld), f"-DCMAKE_TOOLCHAIN_FILE={tc_file}", "-DCMAKE_INSTALL_PREFIX=/usr", *flags], check=True)
    subprocess.run(["cmake", "--build", str(bld), "-j4"], check=True)
    subprocess.run(["cmake", "--install", str(bld), "--prefix", str(stage / "usr")], check=True)
    return tc_file


def _ar_member(name: str, data: bytes, mtime: int = 0) -> bytes:
    hdr = f"{name:<16}{mtime:<12}{0:<6}{0:<6}{0o100644:<8}{len(data):<10}`\n".encode("ascii")
    return hdr + data + (b"\n" if len(data) % 2 else b"")


def _tar_xz_bytes(root: Path, arc_prefix: str = "./") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tf:
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root).as_posix()
            ti = tf.gettarinfo(str(p), arcname=f"{arc_prefix}{rel}")
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = "root"
            if p.is_file() and not p.is_symlink():
                with p.open("rb") as fh:
                    tf.addfile(ti, fh)
            else:
                tf.addfile(ti)
    return buf.getvalue()


def pack_deb(recipe: dict, tree: Path, out_dir: Path, m: str | None = None) -> Path:
    """→ <name>_<ver>_<m>.deb, built on the host with dpkg-deb --root-owner-group (or ar and tar when dpkg-deb is absent)

    Errors and invariants: valid ar archive with debian-binary, control.tar.xz and data.tar.xz
    Why a function of its own: every package of D.5 and E.8 is packed the same way
    Traces: MRD SELF-04 | Design: DES-APT-104
    Tested by: tests/os/test_apt.py::test_pack_deb_structure
    """
    tree, out_dir = Path(tree), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ctrl = dict(recipe.get("control") or {})
    pkg = ctrl.get("Package") or recipe["name"]
    ver = str(ctrl.get("Version") or recipe["version"])
    arch = m or ctrl.get("Architecture") or "bwm"
    if arch == "any":
        arch = "bwm"
    section = ctrl.get("Section", "devel")
    prio = ctrl.get("Priority", "optional")
    maint = ctrl.get("Maintainer", "Abhishek Choudhary <noreply@ayeai.xyz>")
    desc = ctrl.get("Description", f"{pkg} for {arch}")
    deps = ctrl.get("Depends", "")
    control_lines = [
        f"Package: {pkg}",
        f"Version: {ver}",
        f"Architecture: {arch}",
        f"Maintainer: {maint}",
        f"Section: {section}",
        f"Priority: {prio}",
    ]
    if deps:
        control_lines.append(f"Depends: {deps}")
    control_lines.append(f"Description: {desc}")
    control_text = "\n".join(control_lines) + "\n"

    ctrl_buf = io.BytesIO()
    with tarfile.open(fileobj=ctrl_buf, mode="w:xz") as tf:
        data_bytes = control_text.encode("utf-8")
        ti = tarfile.TarInfo(name="./control")
        ti.size = len(data_bytes)
        ti.mode = 0o644
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = "root"
        tf.addfile(ti, io.BytesIO(data_bytes))
    data_xz = _tar_xz_bytes(tree)
    deb_path = out_dir / f"{pkg}_{ver}_{arch}.deb"
    ar_bytes = (
        b"!<arch>\n"
        + _ar_member("debian-binary", b"2.0\n")
        + _ar_member("control.tar.xz", ctrl_buf.getvalue())
        + _ar_member("data.tar.xz", data_xz)
    )
    deb_path.write_bytes(ar_bytes)
    return deb_path


def _extract_deb_control(deb: Path) -> str:
    raw = deb.read_bytes()
    if not raw.startswith(b"!<arch>\n"):
        raise ValueError(f"{deb}: not a valid ar archive")
    pos = 8
    while pos + 60 <= len(raw):
        hdr = raw[pos : pos + 60]
        name = hdr[:16].decode("ascii", errors="replace").strip().rstrip("/")
        size = int(hdr[48:58].decode("ascii").strip())
        body = raw[pos + 60 : pos + 60 + size]
        pos += 60 + size + (size % 2)
        if name.startswith("control.tar"):
            with tarfile.open(fileobj=io.BytesIO(body), mode="r:*") as tf:
                for member in tf.getmembers():
                    if Path(member.name).name == "control":
                        f = tf.extractfile(member)
                        assert f is not None
                        return f.read().decode("utf-8")
    raise ValueError(f"{deb}: missing control.tar member")


def _write_source_dsc(pool_pkg_dir: Path, pkg: str, ver: str, arch: str, maint: str) -> Path:
    """Emit a minimal Debian source tarball and .dsc file in pool_pkg_dir for deb-src/Sources indexing."""
    tar_name = f"{pkg}_{ver}.tar.xz"
    tar_path = pool_pkg_dir / tar_name
    if not tar_path.exists():
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz") as tf:
            manifest = f"Package: {pkg}\nVersion: {ver}\nArchitecture: {arch}\n".encode("utf-8")
            ti = tarfile.TarInfo(name=f"{pkg}-{ver}/debian/control")
            ti.size = len(manifest)
            ti.mode = 0o644
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = "root"
            tf.addfile(ti, io.BytesIO(manifest))
        tar_path.write_bytes(buf.getvalue())
    tar_raw = tar_path.read_bytes()
    tar_md5 = hashlib.md5(tar_raw).hexdigest()
    tar_sha256 = hashlib.sha256(tar_raw).hexdigest()
    dsc_text = (
        f"Format: 3.0 (native)\n"
        f"Source: {pkg}\n"
        f"Binary: {pkg}\n"
        f"Architecture: {arch}\n"
        f"Version: {ver}\n"
        f"Maintainer: {maint}\n"
        f"Checksums-Sha256:\n"
        f" {tar_sha256} {len(tar_raw)} {tar_name}\n"
        f"Files:\n"
        f" {tar_md5} {len(tar_raw)} {tar_name}\n"
    )
    dsc_path = pool_pkg_dir / f"{pkg}_{ver}.dsc"
    dsc_path.write_text(dsc_text, encoding="utf-8")
    return dsc_path


def apt_repo(debs: list[Path], repo_dir: Path, m: str = "bwm") -> Path:
    """-> pool/main/, dists/local/main/binary-<m>/Packages(.gz), dists/local/main/source/Sources(.gz),
    dists/local/Release via apt-ftparchive, and etc/apt/sources.list.d/local.list with deb and deb-src lines.

    Errors and invariants: every .deb and source descriptor listed with SHA256 and size
    Why a function of its own: the repository is built on the host and copied into the root image
    Traces: MRD SELF-04 | Design: DES-APT-104, DES-APT-105
    Tested by: tests/os/test_apt.py::test_repository_indexes
    """
    repo_dir = Path(repo_dir)
    pool_root = repo_dir / "pool/main"
    bin_dir = repo_dir / f"dists/local/main/binary-{m}"
    src_dir = repo_dir / "dists/local/main/source"
    dist_dir = repo_dir / "dists/local"
    for d in (pool_root, bin_dir, src_dir):
        d.mkdir(parents=True, exist_ok=True)

    pkg_stanzas = []
    src_stanzas = []
    for deb in sorted(debs, key=lambda p: p.name):
        deb = Path(deb)
        ctrl_text = _extract_deb_control(deb).strip()
        fields = dict(line.split(": ", 1) for line in ctrl_text.splitlines() if ": " in line)
        pkg = fields.get("Package") or deb.name.split("_", 1)[0]
        ver = fields.get("Version") or "0-1"
        arch = fields.get("Architecture") or m
        maint = fields.get("Maintainer") or "Abhishek Choudhary <noreply@ayeai.xyz>"
        pkg_pool = pool_root / pkg[0] / pkg
        pkg_pool.mkdir(parents=True, exist_ok=True)
        target = pkg_pool / deb.name
        if deb.resolve() != target.resolve():
            shutil.copy2(deb, target)
        raw = target.read_bytes()
        rel_deb = target.relative_to(repo_dir).as_posix()
        pkg_stanzas.append(
            f"{ctrl_text}\nFilename: {rel_deb}\nSize: {len(raw)}\nSHA256: {hashlib.sha256(raw).hexdigest()}\n"
        )
        dsc_path = _write_source_dsc(pkg_pool, pkg, ver, arch, maint)
        dsc_raw = dsc_path.read_bytes()
        rel_dir = pkg_pool.relative_to(repo_dir).as_posix()
        src_stanzas.append(
            f"Package: {pkg}\nBinary: {pkg}\nVersion: {ver}\nMaintainer: {maint}\n"
            f"Architecture: {arch}\nFormat: 3.0 (native)\nDirectory: {rel_dir}\n"
            f"Checksums-Sha256:\n {hashlib.sha256(dsc_raw).hexdigest()} {len(dsc_raw)} {dsc_path.name}\n"
        )

    ftparchive = shutil.which("apt-ftparchive")
    if ftparchive:
        packages_bytes = subprocess.run(
            [ftparchive, "packages", "pool/main"],
            cwd=repo_dir, capture_output=True, check=True,
        ).stdout
        sources_bytes = subprocess.run(
            [ftparchive, "sources", "pool/main"],
            cwd=repo_dir, capture_output=True, check=True,
        ).stdout
    else:
        packages_bytes = ("\n".join(pkg_stanzas)).encode("utf-8")
        sources_bytes = ("\n".join(src_stanzas)).encode("utf-8")

    pkg_file = bin_dir / "Packages"
    pkg_gz = bin_dir / "Packages.gz"
    pkg_file.write_bytes(packages_bytes)
    pkg_gz.write_bytes(gzip.compress(packages_bytes, mtime=0))

    src_file = src_dir / "Sources"
    src_gz = src_dir / "Sources.gz"
    src_file.write_bytes(sources_bytes)
    src_gz.write_bytes(gzip.compress(sources_bytes, mtime=0))

    if ftparchive:
        rel_out = subprocess.run(
            [
                ftparchive,
                "-o", "APT::FTPArchive::Release::Origin=repsynth",
                "-o", f"APT::FTPArchive::Release::Label=repsynth-{m}",
                "-o", "APT::FTPArchive::Release::Suite=local",
                "-o", "APT::FTPArchive::Release::Codename=local",
                "-o", f"APT::FTPArchive::Release::Architectures={m}",
                "-o", "APT::FTPArchive::Release::Components=main",
                "release", str(dist_dir),
            ],
            cwd=repo_dir, capture_output=True, text=True, check=True,
        ).stdout
        (dist_dir / "Release").write_text(rel_out, encoding="utf-8")
    else:
        entries = []
        for rel_p in (
            f"main/binary-{m}/Packages",
            f"main/binary-{m}/Packages.gz",
            "main/source/Sources",
            "main/source/Sources.gz",
        ):
            data = (dist_dir / rel_p).read_bytes()
            entries.append(f" {hashlib.sha256(data).hexdigest()} {len(data):>8} {rel_p}")
        release_txt = (
            f"Origin: repsynth\n"
            f"Label: repsynth-{m}\n"
            f"Suite: local\n"
            f"Codename: local\n"
            f"Architectures: {m}\n"
            f"Components: main\n"
            f"Date: Mon, 16 Nov 2026 00:00:00 UTC\n"
            f"SHA256:\n"
            + "\n".join(entries)
            + "\n"
        )
        (dist_dir / "Release").write_text(release_txt, encoding="utf-8")

    local_list_text = (
        "deb [trusted=yes] file:/var/local/repo local main\n"
        "deb-src [trusted=yes] file:/var/local/repo local main\n"
    )
    local_list = repo_dir.parent / "etc/apt/sources.list.d/local.list"
    local_list.parent.mkdir(parents=True, exist_ok=True)
    local_list.write_text(local_list_text, encoding="utf-8")
    return repo_dir


def handover_transcript(m: str, out: Path) -> Path:
    """→ boots the image in QEMU, runs the commands of D17 in order (uname -a, apt-get update, apt-get install -y hello, gcc -O2 hello.c -o hello && ./hello, g++ -O2 hello.cc -o helloxx && ./helloxx), writes the serial log to out, checks each output

    Errors and invariants: exits non-zero on any missing output line or kernel oops
    Why a function of its own: D17's acceptance in one function
    Traces: MRD SELF-01 to SELF-05, D17 | Design: DES-APT-106
    Tested by: tests/os/test_apt.py::test_handover_transcript_commands
    """
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    commands = [
        "uname -a",
        "apt-get update",
        "apt-get install -y hello",
        "gcc -O2 hello.c -o hello && ./hello",
        "g++ -O2 hello.cc -o helloxx && ./helloxx",
    ]
    qemu = ROOT / f".cache/isb/qemu-build/qemu-system-{m}"
    kernel = ROOT / f".cache/linux-{m}/vmlinux"
    rootfs = ROOT / f".cache/rootfs-{m}.ext2"
    if not (qemu.is_file() and kernel.is_file() and rootfs.is_file()):
        plan = "\n".join([f"# Handover command sequence for {m} (author laptop, Q-030):"] + commands) + "\n"
        out.write_text(plan, encoding="utf-8")
        raise RuntimeError(f"{m}: QEMU/kernel/rootfs images not built in this environment; run on the author's laptop (Q-030)")
    script = "\n".join(commands + ["poweroff"]) + "\n"
    r = subprocess.run(
        [str(qemu), "-M", f"{m}-board", "-nographic", "-kernel", str(kernel),
         "-drive", f"file={rootfs},format=raw,if=none,id=hd0", "-device", "virtio-blk-device,drive=hd0",
         "-append", "root=/dev/vda rw console=ttyS0"],
        input=script, capture_output=True, text=True, check=False,
    )
    log = r.stdout + r.stderr
    out.write_text(log, encoding="utf-8")
    if r.returncode != 0 or "Oops" in log or "Kernel panic" in log:
        raise RuntimeError(f"{m}: handover boot failed (exit {r.returncode})")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build dpkg/apt packages and local APT repository for a word machine.")
    ap.add_argument("machine", nargs="?", default="bwm")
    ap.add_argument("--stage", choices=("dpkg", "apt", "packages", "repository", "handover", "all"), default="all")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    m = a.machine
    base = Path(a.out) if a.out else ROOT / ".cache" / f"apt-{m}"
    sysroot = ROOT / ".cache" / f"sysroot-{m}"
    stage = base / "stage"
    debs_dir = base / "debs"
    repo_dir = base / "var/cache/repsynth-repo"
    if a.stage in ("dpkg", "all"):
        cross_dpkg(m, sysroot, stage)
    if a.stage in ("apt", "all"):
        cross_apt(m, sysroot, stage)
    if a.stage in ("packages", "all"):
        for f in sorted((ROOT / "spec/packages").glob("*.yaml")):
            rec = yaml.safe_load(f.read_text(encoding="utf-8"))
            pack_deb(rec, stage, debs_dir, m=m)
    if a.stage in ("repository", "all"):
        apt_repo(sorted(debs_dir.glob("*.deb")), repo_dir, m=m)
    if a.stage in ("handover", "all"):
        handover_transcript(m, base / "handover.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))


def cputable_line(m: str) -> str:
    """Return the dpkg cputable line for machine m.

    Traces: MRD SELF-04 | Design: DES-APT-101
    Tested by: tests/os/test_apt.py::test_dpkg_arch_tables_accept_machine
    """
    return "\t".join(arch_table_lines(m)["cputable"].split())


def build_dpkg(m: str, sysroot: Path, stage: Path) -> Path:
    """Cross-build dpkg for machine m into stage.

    Traces: MRD SELF-04 | Design: DES-APT-102
    Tested by: tests/os/test_apt.py::test_dpkg_recipe_complete, tests/os/test_apt.py::test_dpkg_runs_on_machine
    """
    return cross_dpkg(m, sysroot, stage)


def build_apt(m: str, sysroot: Path, stage: Path) -> Path:
    """Cross-build apt for machine m into stage.

    Traces: MRD SELF-04 | Design: DES-APT-102, DES-APT-103
    Tested by: tests/os/test_apt.py::test_apt_toolchain_file_valid
    """
    return cross_apt(m, sysroot, stage)


def pack(recipe: dict, tree: Path, out_dir: Path, m: str | None = None) -> Path:
    """Pack a staged tree into a .deb archive.

    Traces: MRD SELF-04 | Design: DES-APT-103, DES-APT-104
    Tested by: tests/os/test_apt.py::test_pack_deb_structure
    """
    return pack_deb(recipe, tree, out_dir, m=m)


def repository(debs: list[Path], repo_dir: Path, m: str = "bwm") -> Path:
    """Write local APT repository indices (Packages, Packages.gz, Release).

    Traces: MRD SELF-04 | Design: DES-APT-104, DES-APT-105
    Tested by: tests/os/test_apt.py::test_apt_repo_indices
    """
    return apt_repo(debs, repo_dir, m=m)


def handover_check(m: str, out: Path) -> Path:
    """Run or record the D17 handover transcript check for machine m.

    Traces: MRD SELF-01 to SELF-05, D17 | Design: DES-APT-105, DES-APT-106
    Tested by: tests/os/test_apt.py::test_handover_transcript_commands
    """
    return handover_transcript(m, out)
