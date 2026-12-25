# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the acceptance tests for the built word-machine toolchain plus isolated tests of pinned GCC preparation.

The first three acceptance tests require the built toolchain and QEMU image.
They are opt-in because Q-030 assigns heavy build/test lanes to the author's
laptop, not GitHub-hosted runners. The final two tests isolate preparation
logic with temporary trees."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "lanes"))
import isa  # noqa: E402
import wmtools  # noqa: E402

RUN_HEAVY = os.environ.get("REPSYNTH_RUN_HEAVY_TESTS") == "1"

PROGRAM = r"""
#include <stdio.h>
long fib (long n) { return n < 2 ? n : fib (n - 1) + fib (n - 2); }
int main (void) { char s[4] = "abc"; s[1] = 'Z';
  printf ("%ld %ld %ld %ld %s\n", fib (20), 1000003L * 999983L, -7L / 2, 0x5aL & 0x3cL, s); return 0; }
"""
WANT = "6765 1000085999949 -3 24 aZc"


class Tools(unittest.TestCase):
    def tool(self, m, t):
        return str(wmtools.W / f"{m}-prefix/bin/{m}-elf-{t}")

    @unittest.skipUnless(RUN_HEAVY, "requires author-laptop toolchain and QEMU; set REPSYNTH_RUN_HEAVY_TESTS=1")
    def test_assembler_round_trip(self):
        for m in ("bwm", "twm"):
            mach = isa.derive(m)
            with tempfile.TemporaryDirectory() as d:
                d = Path(d)
                src = []
                for ins in mach["instructions"]:
                    line = ins["syntax"].replace("rd", "r3").replace("ra", "r5").replace("rb", "r9").replace("imm", "8").replace("target", ".")
                    src.append(line)
                (d / "a.s").write_text("\n".join(src) + "\n")
                subprocess.run([self.tool(m, "as"), "-o", str(d / "a.o"), str(d / "a.s")], check=True)
                dis = subprocess.run([self.tool(m, "objdump"), "-d", str(d / "a.o")], capture_output=True, text=True, check=True).stdout
                for ins in mach["instructions"]:
                    self.assertIn(ins["name"], dis)

    @unittest.skipUnless(RUN_HEAVY, "requires author-laptop toolchain and QEMU; set REPSYNTH_RUN_HEAVY_TESTS=1")
    def test_compiled_program(self):
        for m in ("bwm", "twm"):
            with tempfile.TemporaryDirectory() as d:
                d = Path(d)
                (d / "p.c").write_text(PROGRAM)
                gen = ROOT / "gen/isb/gcc/out" / m
                subprocess.run([self.tool(m, "gcc"), "-O2", "-T", str(gen / f"libgloss/{m}/{m}.ld"), str(gen / f"libgloss/{m}/crt0.S"), str(d / "p.c"),
                                str(gen / f"libgloss/{m}/syscalls.c"), "-o", str(d / "p.elf")], check=True)
                self.assertIn(WANT, wmtools.run_on_qemu(m, d / "p.elf", []))

    @unittest.skipUnless(RUN_HEAVY, "requires author-laptop toolchain and QEMU; set REPSYNTH_RUN_HEAVY_TESTS=1")
    def test_monitor(self):
        for m in ("bwm", "twm"):
            out = wmtools.run_on_qemu(m, wmtools.monitor(m), ["add 2 3", "mul -4 6", "exit"])
            self.assertIn("5\n", out)
            self.assertIn("-24\n", out)


def test_fetch_uses_pins(monkeypatch, tmp_path):
    """Verifies: Stage.fetch | Design: DES-LANE-TOOLS-101 | MRD TCH-02"""
    pinned = tmp_path / "verified-upstream/gcc-14.2.0"
    pinned.mkdir(parents=True)
    monkeypatch.setattr(wmtools, "W", tmp_path / "work")
    monkeypatch.setitem(sys.modules, "upstream", SimpleNamespace(tree=lambda name: pinned))
    stage = wmtools.Stage("gcc", "bwm")
    stage.fetch()
    assert stage.src.is_symlink()
    assert stage.src.resolve() == pinned.resolve()


def test_prepare_gcc_tree_applies_port(monkeypatch, tmp_path):
    """Verifies: prepare_gcc_tree | Design: DES-LANE-TOOLS-103 | MRD TCH-02, ISB-04"""
    root = tmp_path / "repo"
    monkeypatch.setattr(wmtools, "ROOT", root)
    monkeypatch.setattr(wmtools, "W", tmp_path / "work")
    generated = root / "gen/isb/gcc/out/bwm/gcc"
    generated.mkdir(parents=True)
    (generated / "config.gcc.snippet").write_text(
        "bwm-*-elf*:\n  tm_file= bwm/bwm.md\n# In libgcc/config.host:\nbwm-*-elf*:\n  tmake_file= bwm/t-bwm\n"
    )

    def export(stage):
        stage.tree.mkdir(parents=True)
        (stage.tree / "gcc").mkdir()
        (stage.tree / "libgcc").mkdir()
        (stage.tree / "gcc/config.gcc").write_text("moxie-*-elf*:\n  ;;\n")
        (stage.tree / "libgcc/config.host").write_text("moxie-*-elf*:\n  ;;\n")
        config_sub = ("case $cpu in\n" + "            | moxie " + chr(92) + "\n"
                      + "                ;;\nesac\n")
        (stage.tree / "config.sub").write_text(config_sub)

    monkeypatch.setattr(wmtools.Stage, "fetch", lambda self: None)
    monkeypatch.setattr(wmtools.Stage, "export", export)
    monkeypatch.setattr(wmtools.Stage, "apply", lambda self, files_root, insertions: [])
    stage = wmtools.prepare_gcc_tree("bwm")
    gcc = (stage.tree / "gcc/config.gcc").read_text()
    libgcc = (stage.tree / "libgcc/config.host").read_text()
    config_sub = (stage.tree / "config.sub").read_text()
    assert "bwm-*-elf*" in gcc
    assert "bwm-*-elf*" in libgcc
    assert "| bwm " + chr(92) in config_sub
