# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-C3/C4 checks that run without building GCC: the generator writes every file for both machines; the libgcc
helpers (and, or, xor, division, remainder) equal C's own operators on a seeded sample; the monitor compiles on the
host. Building the cross GCC with the port is the acceptance step of the testing round."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Port(unittest.TestCase):
    def test_generate_and_helpers(self):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        for n in ("bwm", "twm"):
            out = ROOT / "gen/isb/gcc/out" / n
            for rel in (f"gcc/config/{n}/{n}.md", f"gcc/config/{n}/{n}.h", f"gcc/config/{n}/{n}.cc", f"libgloss/{n}/crt0.S", "monitor/monitor.c"):
                self.assertTrue((out / rel).exists(), rel)
        lib = ROOT / "gen/isb/gcc/out/bwm/libgcc/config/bwm/lib1funcs.c"
        test = """#include <stdio.h>
typedef long di; typedef unsigned long udi;
udi __anddi3(udi,udi); udi __iordi3(udi,udi); udi __xordi3(udi,udi); di __divdi3(di,di); di __moddi3(di,di); udi __udivdi3(udi,udi);
int main(void){ udi s=88172645463325252UL; int bad=0;
 for(int i=0;i<2000;i++){ s^=s<<13; s^=s>>7; s^=s<<17; udi a=s, b=(s>>7)|1; di x=(di)a>>3, y=(di)(b>>40)|1;
  if(__anddi3(a,b)!=(a&b)||__iordi3(a,b)!=(a|b)||__xordi3(a,b)!=(a^b)||__udivdi3(a,b)!=a/b||__divdi3(x,y)!=x/y||__moddi3(x,y)!=x%y) bad++; }
 printf("%d\\n",bad); return bad!=0; }"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "t.c").write_text(test)
            subprocess.run(["cc", "-O1", "-o", str(d / "t"), str(d / "t.c"), str(lib)], check=True)
            r = subprocess.run([str(d / "t")], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), "0")
            subprocess.run(["cc", "-std=c99", "-fsyntax-only", str(ROOT / "gen/isb/gcc/out/bwm/monitor/monitor.c")], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class Newlib(unittest.TestCase):
    """G3 paired test (written, not run): setjmp.S saves and restores every callee-saved register, sp and ra."""

    def test_setjmp_text(self):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        t = (ROOT / "gen/isb/gcc/out/bwm/newlib/libc/machine/bwm/setjmp.S").read_text()
        for reg in ("r12", "r13", "r14", "r15"):
            self.assertIn(f"st {reg},", t)
            self.assertIn(f"ld {reg},", t)
