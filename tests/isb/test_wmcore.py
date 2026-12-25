# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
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
    subprocess.run(["verilator", "--cc", "--exe", "--build", "--public-flat-rw", "-j", "3", "-Wno-fatal", "-Wno-lint", "--top-module", f"{n}_soc", "--Mdir", str(d / "obj"),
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
    def _require_qemu_and_images(self, machines: tuple[str, ...]) -> None:
        missing: list[str] = []
        for n in machines:
            qbin = ROOT / ".cache/isb/qemu-build" / f"qemu-system-{n}"
            if not qbin.is_file():
                missing.append(f".cache/isb/qemu-build/qemu-system-{n} absent")
            images = sorted((ROOT / "gen/isb/targets" / n).glob("**/*.bin"))
            if not images:
                images = sorted((ROOT / ".cache/isb/images" / n).glob("*.bin"))
            if not images:
                missing.append(f"QEMU vector images absent under gen/isb/targets/{n} or .cache/isb/images/{n}")
        if missing:
            self.skipTest("missing precondition(s): " + "; ".join(missing))

    def check(self, n: str, core_text=None) -> bool:
        images = sorted((ROOT / "gen/isb/targets" / n).glob("**/*.bin"))
        if not images:
            images = sorted((ROOT / ".cache/isb/images" / n).glob("*.bin"))
        self.assertTrue(images, f"no images for {n}")
        with tempfile.TemporaryDirectory() as d:
            sim = build_model(n, Path(d), core_text)
            for img in images:
                r = subprocess.run([str(sim), str(img)], capture_output=True, text=True, errors="replace", timeout=600)
                want, code = qemu_trace(n, img)
                if r.stderr.split("\n")[:len(want)] != want or r.returncode != code:
                    return False
        return True

    def test_trace_equals_qemu(self):
        self._require_qemu_and_images(MACHINES)
        for n in MACHINES:
            self.assertTrue(self.check(n), n)

    def test_planted_swap_is_caught(self):
        self._require_qemu_and_images(("bwm",))
        g = gen_wmcore.CoreGen(isa.derive("bwm"))
        text = g.emit_core().replace("assign r_add = a + b;", "assign r_add = a - b;")
        self.assertFalse(self.check("bwm", text))


if __name__ == "__main__":
    unittest.main(verbosity=2)


def _limb_vectors(width: int, limb_bits: int) -> list[tuple[int, int]]:
    mask = (1 << width) - 1
    sign = 1 << (width - 1)
    limb_max = (1 << limb_bits) - 1
    edge = [
        0,
        1,
        mask,
        sign,
        sign - 1,
        limb_max,
        (1 << limb_bits) & mask,
        ((1 << limb_bits) - 1) | (((1 << limb_bits) - 1) << limb_bits) & mask,
        int("a" * (width // 4), 16) & mask,
        int("5" * (width // 4), 16) & mask,
        (limb_bits - 1) & mask,
        limb_bits & mask,
        (width - 1) & mask,
        width & mask,
    ]
    pairs = []
    for a in edge[:10]:
        for b in edge:
            pairs.append((a & mask, b & mask))
    # Deterministic pseudorandom vectors covering cross-limb carries and products.
    state = 0x5EED123456789ABC ^ (width << 8) ^ limb_bits
    for _ in range(48):
        a = 0
        b = 0
        for shift in range(0, width, 32):
            state = (state * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
            a |= ((state >> 32) & 0xFFFFFFFF) << shift
            state = (state * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
            b |= ((state >> 32) & 0xFFFFFFFF) << shift
        pairs.append((a & mask, b & mask))
    return pairs


def _ref_limb_ops(width: int, a: int, b: int) -> dict[str, int]:
    mask = (1 << width) - 1
    sign = 1 << (width - 1)
    sa = a - (1 << width) if (a & sign) else a
    sb = b - (1 << width) if (b & sign) else b
    sh = b & (width - 1)
    return {
        "add": (a + b) & mask,
        "sub": (a - b) & mask,
        "neg": (-a) & mask,
        "mul": (a * b) & mask,
        "shl": (a << sh) & mask,
        "shr": (sa >> sh) & mask,
        "cmp": mask if sa < sb else (0 if a == b else 1),
    }


def _words32(val: int, nwords: int) -> str:
    return "{" + ", ".join(f"0x{(val >> (32 * i)) & 0xFFFFFFFF:08x}u" for i in range(nwords)) + "}"


def test_limb_datapath_vectors():
    """Verifies: datapath_limbs | Design: DES-WM-RTL-103 | MRD REP-02, HDL-09

    Behaviour checked: the datapath for instances whose word is wider than the RTL's native width, as limbs with carries.
    Command: python3 -m pytest tests/isb/test_wmcore.py::test_limb_datapath_vectors
    """
    import hostlayout
    import pytest

    assert shutil.which("verilator"), "verilator is required to verify limb datapath RTL"

    # Fast-path binary instances keep native operators and omit limb modules.
    bwm_core = gen_wmcore.CoreGen(isa.derive("bwm")).emit_core()
    assert "_add_limbs" not in bwm_core

    # Ternary instances wider than one host word are rejected explicitly.
    twm41 = isa.derive("twm41")
    with pytest.raises(ValueError, match="ternary"):
        gen_wmcore.CoreGen(twm41).datapath_limbs(hostlayout.HostLayout(**twm41["host"]))

    # Simulate the emitted limb modules for both wm128 (2 x 64-bit limbs) and wm32l7 (5 x 7-bit limbs).
    for name in ("wm128", "wm32l7"):
        m = isa.derive(name)
        lay = hostlayout.HostLayout(**m["host"])
        g = gen_wmcore.CoreGen(m)
        sv_limbs = g.datapath_limbs(lay)
        assert f"module {name}_add_limbs" in sv_limbs
        assert f"module {name}_mul_limbs" in sv_limbs
        # Core emission wires the limb modules automatically when fast_path is false.
        core_sv = g.emit_core()
        assert f"{name}_add_limbs u_add" in core_sv

        W = lay.value_bits
        nwords = (W + 31) // 32
        top_sv = f"""module {name}_limb_tb (
  input  logic [{W - 1}:0] a,
  input  logic [{W - 1}:0] b,
  output logic [{W - 1}:0] r_add,
  output logic [{W - 1}:0] r_sub,
  output logic [{W - 1}:0] r_neg,
  output logic [{W - 1}:0] r_mul,
  output logic [{W - 1}:0] r_shl,
  output logic [{W - 1}:0] r_shr,
  output logic [{W - 1}:0] r_cmp
);
  {name}_add_limbs u_add (.a(a), .b(b), .r(r_add));
  {name}_sub_limbs u_sub (.a(a), .b(b), .r(r_sub));
  {name}_neg_limbs u_neg (.a(a), .r(r_neg));
  {name}_mul_limbs u_mul (.a(a), .b(b), .r(r_mul));
  {name}_shl_limbs u_shl (.a(a), .b(b), .r(r_shl));
  {name}_shr_limbs u_shr (.a(a), .b(b), .r(r_shr));
  {name}_cmp_limbs u_cmp (.a(a), .b(b), .r(r_cmp));
endmodule
"""
        vectors = _limb_vectors(W, lay.limb_bits)
        rows = []
        for a, b in vectors:
            exp = _ref_limb_ops(W, a, b)
            if nwords == 1:
                rows.append(
                    f"  {{0x{a:08x}u, 0x{b:08x}u, 0x{exp['add']:08x}u, 0x{exp['sub']:08x}u, "
                    f"0x{exp['neg']:08x}u, 0x{exp['mul']:08x}u, 0x{exp['shl']:08x}u, "
                    f"0x{exp['shr']:08x}u, 0x{exp['cmp']:08x}u}},"
                )
            else:
                rows.append(
                    f"  {{{_words32(a, nwords)}, {_words32(b, nwords)}, "
                    f"{_words32(exp['add'], nwords)}, {_words32(exp['sub'], nwords)}, "
                    f"{_words32(exp['neg'], nwords)}, {_words32(exp['mul'], nwords)}, "
                    f"{_words32(exp['shl'], nwords)}, {_words32(exp['shr'], nwords)}, "
                    f"{_words32(exp['cmp'], nwords)}}},"
                )
        if nwords == 1:
            tb_cpp = f"""#include "V{name}_limb_tb.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>

struct Vec {{ uint32_t a, b, add, sub, neg, mul, shl, shr, cmp; }};
static const Vec VECS[] = {{
{chr(10).join(rows)}
}};

int main(int argc, char **argv) {{
  Verilated::commandArgs(argc, argv);
  V{name}_limb_tb dut;
  for (size_t i = 0; i < sizeof(VECS) / sizeof(VECS[0]); ++i) {{
    dut.a = VECS[i].a;
    dut.b = VECS[i].b;
    dut.eval();
    if (dut.r_add != VECS[i].add || dut.r_sub != VECS[i].sub || dut.r_neg != VECS[i].neg ||
        dut.r_mul != VECS[i].mul || dut.r_shl != VECS[i].shl || dut.r_shr != VECS[i].shr ||
        dut.r_cmp != VECS[i].cmp) {{
      fprintf(stderr, "mismatch at vec %zu (a=%08x b=%08x)\\n", i, VECS[i].a, VECS[i].b);
      return 1;
    }}
  }}
  return 0;
}}
"""
        else:
            tb_cpp = f"""#include "V{name}_limb_tb.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>

struct Vec {{
  uint32_t a[{nwords}], b[{nwords}], add[{nwords}], sub[{nwords}], neg[{nwords}], mul[{nwords}], shl[{nwords}], shr[{nwords}], cmp[{nwords}];
}};
static const Vec VECS[] = {{
{chr(10).join(rows)}
}};

static bool eq_wide(const VlWide<{nwords}> &got, const uint32_t want[{nwords}]) {{
  for (int k = 0; k < {nwords}; ++k) {{
    if (got[k] != want[k]) return false;
  }}
  return true;
}}

int main(int argc, char **argv) {{
  Verilated::commandArgs(argc, argv);
  V{name}_limb_tb dut;
  for (size_t i = 0; i < sizeof(VECS) / sizeof(VECS[0]); ++i) {{
    for (int k = 0; k < {nwords}; ++k) {{
      dut.a[k] = VECS[i].a[k];
      dut.b[k] = VECS[i].b[k];
    }}
    dut.eval();
    if (!eq_wide(dut.r_add, VECS[i].add) || !eq_wide(dut.r_sub, VECS[i].sub) ||
        !eq_wide(dut.r_neg, VECS[i].neg) || !eq_wide(dut.r_mul, VECS[i].mul) ||
        !eq_wide(dut.r_shl, VECS[i].shl) || !eq_wide(dut.r_shr, VECS[i].shr) ||
        !eq_wide(dut.r_cmp, VECS[i].cmp)) {{
      fprintf(stderr, "mismatch at vec %zu\\n", i);
      return 1;
    }}
  }}
  return 0;
}}
"""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / f"{name}_limbs.sv").write_text(sv_limbs + "\n" + top_sv)
            (d / "tb.cpp").write_text(tb_cpp)
            subprocess.run(
                [
                    "verilator", "--cc", "--exe", "--build", "-j", "3",
                    "-Wno-fatal", "-Wno-lint",
                    "--top-module", f"{name}_limb_tb",
                    "--Mdir", str(d / "obj"),
                    str(d / f"{name}_limbs.sv"), str(d / "tb.cpp"),
                    "-o", "sim",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            run = subprocess.run([str(d / "obj" / "sim")], capture_output=True, text=True, timeout=60)
            assert run.returncode == 0, f"{name} limb simulation failed: {run.stderr}"
