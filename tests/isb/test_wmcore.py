# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""RC1 paired tests (written, not run in the design round). Run: python3 -m unittest tests/isb/test_wmcore.py -v

1. decode table: every instruction's row equals what isa.decode gives for a word encoded by isa.encode.
2. trace equality: the Verilator model of <m>_soc runs gen/isb/targets/<m>/roundtrip.bin and every workload image;
   the retired-instruction trace (pc, word, rd, value) and the exit code equal the QEMU target's for the same image.
3. planted defect: swapping two ALU bindings (add and sub) must make the trace comparison fail."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "gen/isb/core"))
import isa  # noqa: E402
import gen_wmcore  # noqa: E402

MACHINES = ("bwm", "twm")


def build_model(n: str, d: Path, core_text: str | None = None) -> Path:
    g = gen_wmcore.CoreGen(isa.derive(n))
    (d / f"{n}_core.sv").write_text(core_text or g.emit_core())
    (d / f"{n}_soc.sv").write_text(g.emit_soc())
    (d / "tb.cpp").write_text(g.emit_tb())
    m = isa.derive(n)
    units = [] if m["params"]["numeric"] == "binary_integer" else sorted(str(p) for p in (ROOT / "gen/hdl/units" / m["params"]["numeric"] / "sv").glob(f"*{m['digits']}.sv"))
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "3", "-Wno-fatal", "-Wno-lint", "--top-module", f"{n}_soc", "--Mdir", str(d / "obj"),
                    str(d / f"{n}_core.sv"), str(d / f"{n}_soc.sv"), *units, str(d / "tb.cpp"), "-o", "sim"], check=True, capture_output=True)
    return d / "obj" / "sim"


def qemu_trace(n: str, image: Path) -> tuple[list[str], int]:
    """Trace lines 'pc word rd value' from the word machine's QEMU target (-d in_asm,cpu parsed by the ISB lane)."""
    sys.path.insert(0, str(ROOT / "lanes"))
    import wmtrace
    return wmtrace.qemu_trace(n, image)


class Decode(unittest.TestCase):
    def test_decode_table_equals_reference(self):
        for n in MACHINES:
            m = isa.derive(n)
            for row in gen_wmcore.CoreGen(m).decode_table():
                fmt = m["formats"][row.fmt]
                fields = {f: 1 for f in ("rd", "ra", "rb") if f in fmt}
                if "imm" in fmt:
                    fields["imm"] = -3
                name, got = isa.decode(m, isa.encode(m, row.name, **fields))
                self.assertEqual(name, row.name)
                self.assertEqual((row.uses_rd, row.uses_ra, row.uses_rb, row.uses_imm), ("rd" in got, "ra" in got, "rb" in got, "imm" in got))


@unittest.skipUnless(shutil.which("verilator"), "verilator absent")
class Trace(unittest.TestCase):
    def check(self, n: str, core_text=None) -> bool:
        images = sorted((ROOT / "gen/isb/targets" / n).glob("**/*.bin"))
        self.assertTrue(images, f"no images for {n}")
        with tempfile.TemporaryDirectory() as d:
            sim = build_model(n, Path(d), core_text)
            for img in images:
                r = subprocess.run([str(sim), str(img)], capture_output=True, text=True, timeout=600)
                want, code = qemu_trace(n, img)
                if r.stderr.split("\n")[:len(want)] != want or r.returncode != code:
                    return False
        return True

    def test_trace_equals_qemu(self):
        for n in MACHINES:
            self.assertTrue(self.check(n), n)

    def test_planted_swap_is_caught(self):
        g = gen_wmcore.CoreGen(isa.derive("bwm"))
        text = g.emit_core().replace("assign r_add = a + b;", "assign r_add = a - b;")
        self.assertFalse(self.check("bwm", text))


if __name__ == "__main__":
    unittest.main(verbosity=2)
