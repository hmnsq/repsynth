# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-E1: the generated Huffman decoder (Verilator) decodes every reference-encoded random instruction exactly."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(shutil.which("verilator"), "verilator absent")
class Huffman(unittest.TestCase):
    def test_decoder(self):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/huffman/gen_huffman.py"), "--machine", "twm", "--cases", "400"], check=True)
        out = ROOT / "gen/isb/huffman/out/twm"
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["verilator", "--cc", "--exe", "--build", "-Wno-fatal", "-Wno-lint", "--top-module", "twm_huff_decode",
                            "--Mdir", d, str(out / "decoder.sv"), str(out / "tb.cpp"), "-o", "t"], check=True, capture_output=True)
            r = subprocess.run([str(Path(d) / "t"), str(out / "vectors.txt")], capture_output=True, text=True)
        print(r.stdout)
        self.assertIn("400 instructions, 0 mismatches", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
