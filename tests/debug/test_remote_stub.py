# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-B2 acceptance (stand-in): the Hindawi layer works through GDB's remote protocol, the protocol OpenOCD serves for
JTAG targets. A RISC-V program with Hindawi compile-level names runs under QEMU's GDB stub; gdb-multiarch attaches
remotely and hbt and hlocals show both name forms. The OpenOCD configuration itself needs a JTAG target (WP-D2)."""
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROM = os.environ.get("ROMENAGRI") or str(ROOT / ".cache/tiera/hindawi/work/.build/chintamani/Romenagri")
PROG = "int yoaga(int gina_tee, int ank)\n{\n  int jod = gina_tee + ank;\n  return jod;\n}\nint main(void) { return yoaga(2, 3) == 5 ? 0 : 1; }\n"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@unittest.skipUnless(all(shutil.which(t) for t in ("gdb-multiarch", "qemu-riscv64", "riscv64-linux-gnu-gcc")) and os.access(os.path.join(ROM, "rmn2acii"), os.X_OK),
                     "gdb-multiarch, qemu-riscv64, the cross compiler or a Romenagri build is absent")
class RemoteStub(unittest.TestCase):
    def test_both_forms_remote(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "p.c").write_text(PROG)
            subprocess.run(["riscv64-linux-gnu-gcc", "-g", "-O0", "-static", "-o", str(d / "p"), str(d / "p.c")], check=True)
            port = free_port()
            q = subprocess.Popen(["qemu-riscv64", "-g", str(port), str(d / "p")])
            try:
                time.sleep(0.5)
                r = subprocess.run(["gdb-multiarch", "-q", "-batch", "-nx", "-ex", f"source {ROOT / 'gen/debug/gdb_hindawi.py'}",
                                    "-ex", f"target remote localhost:{port}", "-ex", "break yoaga", "-ex", "continue", "-ex", "next",
                                    "-ex", "hbt", "-ex", "hlocals", "-ex", "kill", str(d / "p")],
                                   capture_output=True, text=True, env=dict(os.environ, ROMENAGRI=ROM), timeout=120)
            finally:
                q.kill()
            self.assertIn("yoaga [योग]", r.stdout, r.stdout + r.stderr)
            self.assertIn("gina_tee [गिनती] = 2", r.stdout, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
