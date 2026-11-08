# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC3 paired tests (written, not run in the design round; need about 6 GB and 2 hours per machine).
Run after: python3 lanes/wmtools.py <m> all.   Then: python3 -m unittest tests/isb/test_wmtools.py -v"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "lanes"))
import isa  # noqa: E402
import wmtools  # noqa: E402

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

    def test_compiled_program(self):
        for m in ("bwm", "twm"):
            with tempfile.TemporaryDirectory() as d:
                d = Path(d)
                (d / "p.c").write_text(PROGRAM)
                gen = ROOT / "gen/isb/gcc/out" / m
                subprocess.run([self.tool(m, "gcc"), "-O2", "-T", str(gen / f"libgloss/{m}/{m}.ld"), str(gen / f"libgloss/{m}/crt0.S"), str(d / "p.c"),
                                str(gen / f"libgloss/{m}/syscalls.c"), "-o", str(d / "p.elf")], check=True)
                self.assertIn(WANT, wmtools.run_on_qemu(m, d / "p.elf", []))

    def test_monitor(self):
        for m in ("bwm", "twm"):
            out = wmtools.run_on_qemu(m, wmtools.monitor(m), ["add 2 3", "mul -4 6", "exit"])
            self.assertIn("5\n", out)
            self.assertIn("-24\n", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
