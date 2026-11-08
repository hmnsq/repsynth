# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC3 WM-TOOLS: build <m>-elf binutils, GCC (stage 1 and libgcc) and newlib from the generated ports, then the
monitor (ARCHITECTURE_SPINE.md, RC3).

Usage: python3 lanes/wmtools.py <m> [binutils|gcc|newlib|monitor|all]

Each Stage exports a pinned upstream tree, copies the generated files, inserts registration lines after anchors read
from that tree (a missing anchor stops the stage with its name), configures for --target=<m>-elf and builds.
Known integration findings to resolve when this lane is first run (from the round-3 design review):
  F1  memory operands are written imm(ra) (family syntax); gas/config/tc-<m>.c parses operands by syntax tokens and
      needs an imm(ra) token (parse expression, then '(' register ')').
  F2  gcc/config/<m>/<m>.cc print_operand_address prints 'ra, off'; it must print 'off(ra)'."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / ".cache/wmtools"
# binutils: the same 2.47 release tarball as Tier A (repsynth/lanes/tiera.py), which the generator's anchors were read from
BINUTILS_TAR = ("http://archive.ubuntu.com/ubuntu/pool/main/b/binutils/binutils_2.47.orig.tar.xz",
                "154ab23b60070e8f27013c22977f1129425d67d1e8acd6e13010e617811e4cff", "binutils-2.47")
PINS = {"binutils": ("tar", "binutils-2.47"),
        "gcc": ("https://github.com/gcc-mirror/gcc.git", "releases/gcc-14.2.0"),
        "newlib": ("https://github.com/bminor/newlib.git", "newlib-4.4.0")}


@dataclass
class Stage:
    name: str
    m: str
    triple: str = "elf"          # "elf" (newlib, bare machine) or "linux-gnu" (glibc, Linux; G6)

    @property
    def src(self) -> Path:
        return W / f"{self.name}-src"

    @property
    def tree(self) -> Path:
        return W / f"{self.m}-{self.name}-tree" if self.triple == "elf" else W / f"{self.m}-{self.triple}-{self.name}-tree"

    @property
    def build(self) -> Path:
        return W / f"{self.m}-{self.name}-build" if self.triple == "elf" else W / f"{self.m}-{self.triple}-{self.name}-build"

    @property
    def prefix(self) -> Path:
        return W / f"{self.m}-prefix" if self.triple == "elf" else W / f"{self.m}-{self.triple}-prefix"

    def log(self) -> Path:
        return W / f"{self.m}-{self.name}.log"

    def sh(self, cmd, cwd) -> int:
        with open(self.log(), "a") as f:
            f.write(f"$ {cmd}\n")
            f.flush()
            return subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), stdout=f, stderr=subprocess.STDOUT).returncode

    def fetch(self) -> None:
        if PINS[self.name][0] == "tar":
            if self.src.exists():
                return
            W.mkdir(parents=True, exist_ok=True)
            url, sha, top = BINUTILS_TAR
            tar = ROOT / ".cache/binutils-dl" / url.rsplit("/", 1)[1]
            if not tar.exists():
                tar.parent.mkdir(parents=True, exist_ok=True)
                if self.sh(["curl", "-sSfL", "-o", str(tar), url], W):
                    raise RuntimeError(f"{self.name}: download failed, see {self.log()}")
            import hashlib
            if hashlib.sha256(tar.read_bytes()).hexdigest() != sha:
                raise RuntimeError(f"{self.name}: {tar} does not match the pinned SHA-256")
            if self.sh(["tar", "-xf", str(tar), "-C", str(W)], W):
                raise RuntimeError(f"{self.name}: unpack failed, see {self.log()}")
            (W / top).rename(self.src)
            return
        url, tag = PINS[self.name]
        if not self.src.exists():
            W.mkdir(parents=True, exist_ok=True)
            if self.sh(["git", "clone", "-q", "--depth", "1", "--branch", tag, url, str(self.src)], W):
                raise RuntimeError(f"{self.name}: clone failed, see {self.log()}")

    def export(self) -> None:
        if self.tree.exists():
            shutil.rmtree(self.tree)
        self.tree.mkdir(parents=True)
        if PINS[self.name][0] == "tar":
            shutil.copytree(self.src, self.tree, dirs_exist_ok=True, symlinks=True)
            return
        ar = subprocess.run(["git", "-C", str(self.src), "archive", "HEAD"], capture_output=True, check=True)
        subprocess.run(["tar", "-x", "-C", str(self.tree)], input=ar.stdout, check=True)

    def apply(self, files_root: Path, insertions: list[dict]) -> list[dict]:
        done = []
        for f in files_root.rglob("*"):
            rel = f.relative_to(files_root)
            if f.is_file() and rel.parts[0] in ("bfd", "opcodes", "gas", "ld", "include", "gcc", "libgcc", "libgloss", "newlib"):
                dst = self.tree / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst)
        for ins in insertions:
            p = self.tree / ins["file"]
            lines = p.read_text(errors="replace").splitlines(keepends=True)
            hits = [i for i, l in enumerate(lines) if re.search(ins["after"], l)]
            if not hits:
                raise RuntimeError(f"anchor /{ins['after']}/ not found in {ins['file']}: read the tree and update the generator")
            lines.insert(hits[0] + 1, ins["line"] + "\n")
            p.write_text("".join(lines))
            done.append({"file": ins["file"], "after_line": hits[0] + 1})
        return done

    def configure(self, args: list[str]) -> None:
        self.build.mkdir(parents=True, exist_ok=True)
        if self.sh([str(self.tree / "configure"), f"--target={self.m}-{self.triple}", f"--prefix={self.prefix}", "--disable-nls", "--disable-werror", *args], self.build):
            raise RuntimeError(f"{self.name}: configure failed, see {self.log()}")

    def make(self, *targets: str) -> None:
        if self.sh(["make", "-j3", *targets], self.build):
            raise RuntimeError(f"{self.name}: make {' '.join(targets)} failed, see {self.log()}")


def binutils(m: str, triple: str = "elf") -> Stage:
    s = Stage("binutils", m, triple)
    s.fetch()
    s.export()
    gen = ROOT / "gen/isb/binutils/out" / m
    s.apply(gen, json.loads((gen / "patches.json").read_text())["insertions"])
    for d in ("bfd", "opcodes", "gas", "ld"):
        s.sh("autoreconf -fi", s.tree / d)
    s.configure(["--disable-gdb", "--disable-sim", "--disable-gprofng"])
    s.make("all-gas", "all-binutils", "all-ld")
    s.make("install-gas", "install-binutils", "install-ld")
    return s


def gcc_stage1(m: str, triple: str = "elf", extra: list | None = None) -> Stage:
    s = Stage("gcc", m, triple)
    s.fetch()
    s.export()
    gen = ROOT / "gen/isb/gcc/out" / m
    s.apply(gen, [])
    snippet = (gen / "gcc/config.gcc.snippet").read_text().split("# In libgcc/config.host:")
    for path, text, anchor in (("gcc/config.gcc", snippet[0], r"^moxie-\*-elf"), ("libgcc/config.host", snippet[1], r"^moxie-\*-elf")):
        body = "\n".join(l for l in text.splitlines() if not l.startswith("#"))
        p = s.tree / path
        lines = p.read_text().splitlines(keepends=True)
        hits = [i for i, l in enumerate(lines) if re.search(anchor, l)]
        if not hits:
            raise RuntimeError(f"anchor {anchor} not found in {path}")
        lines.insert(hits[0], body + "\n")
        p.write_text("".join(lines))
    # config.sub must know the machine name, as in the binutils stage (found by configuring GCC 14.2 for bwm-elf)
    cs = s.tree / "config.sub"
    lines = cs.read_text().splitlines(keepends=True)
    hits = [i for i, l in enumerate(lines) if re.search(r"^\s*\| moxie \\", l)]
    if not hits:
        raise RuntimeError("anchor | moxie not found in config.sub")
    lines.insert(hits[0] + 1, f"\t\t\t| {m} \\\n")
    cs.write_text("".join(lines))
    s.configure(["--enable-languages=c", "--without-headers", "--with-newlib", "--disable-shared", "--disable-threads", "--disable-libssp",
                 "--with-insnemit-partitions=1",   # GCC 14 splits genemit output into 10 files by default; a small port yields fewer
                 *(extra or [])])
    s.make("all-gcc", "all-target-libgcc")
    s.make("install-gcc", "install-target-libgcc")
    return s


def newlib(m: str) -> Stage:
    s = Stage("newlib", m)
    s.fetch()
    s.export()
    s.apply(ROOT / "gen/isb/gcc/out" / m, [])
    s.configure(["--disable-newlib-supplied-syscalls"])
    s.make()
    s.make("install")
    return s


def monitor(m: str) -> Path:
    prefix = W / f"{m}-prefix"
    out = W / f"{m}-monitor.elf"
    gen = ROOT / "gen/isb/gcc/out" / m
    r = subprocess.run([str(prefix / "bin" / f"{m}-elf-gcc"), "-O2", "-T", str(gen / f"libgloss/{m}/{m}.ld"), str(gen / f"libgloss/{m}/crt0.S"),
                        str(gen / "monitor/monitor.c"), str(gen / f"libgloss/{m}/syscalls.c"), "-o", str(out)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-2000:])
    return out


def run_on_qemu(m: str, elf: Path, lines: list[str], timeout: int = 120) -> str:
    """Send the lines to the monitor on the word machine's QEMU target and return the serial transcript."""
    qemu = ROOT / f".cache/isb/qemu-build/qemu-system-{m}"
    r = subprocess.run([str(qemu), "-M", m, "-nographic", "-bios", "none", "-kernel", str(elf)], input="\n".join(lines) + "\n",
                       capture_output=True, text=True, timeout=timeout)
    return r.stdout


def main(argv) -> int:
    m, step = argv[0], (argv[1] if len(argv) > 1 else "all")
    steps = ["binutils", "gcc", "newlib", "monitor"] if step == "all" else [step]
    for s in steps:
        {"binutils": binutils, "gcc": gcc_stage1, "newlib": newlib, "monitor": monitor}[s](m)
        print(f"{m}: {s} done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
