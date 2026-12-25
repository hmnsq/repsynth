# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: end-to-end verification of Class N6 (redundant balanced even-radix normalisation, ticket B-11)
across Python oracle (gen/isb/representation.py), C11 wordlib with ASan+UBSan (gen/isb/wordlib.py), and SV-2012 Q-B4
RTL with Verilator, Yosys, and Icarus (gen/isb/core/gen_radix_rtl.py).

Covers:
  - r = 4 ([-2..2], d = 4 exhaustive all 5^4 = 625 digit vectors),
  - r = 6 ([-3..3]), r = 8 ([-4..4]), r = 10 ([-5..5]) with 10,000 seeded random vectors each,
  - odd radix rejections for alphabet_size == r + 1 and alphabet="n6",
  - redundant-representation equivalence and idempotence norm(norm(x)) == norm(x),
  - C11 wordlib wm_normalise + wm_add/sub/mul/neg/cmp compiled with -fsanitize=address,undefined,
  - SV-2012 Q-B4 bounded-loop norm_radix + canonical cmp_radix + ALU units,
  - planted fault (breaking canonical cmp to raw lexicographic digit compare) caught immediately.
"""
from __future__ import annotations

import itertools
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "gen/isb/core"))
import gen_radix_rtl as G  # noqa: E402
import isa  # noqa: E402
import representation as R  # noqa: E402
import wordlib as W  # noqa: E402


N6_CASES = (
    ("n6r4d4", 4, 4),
    ("n6r6d6", 6, 6),
    ("n6r8d6", 8, 6),
    ("n6r10d6", 10, 6),
)

N6_CORE_CASES = (
    ("n6r4d12", 4, 12),
    ("n6r6d11", 6, 11),
    ("n6r8d8", 8, 8),
    ("n6r10d8", 10, 8),
)


def _derive_inline(name: str, par: dict) -> dict:
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        (tdp / "spec/reps/machine/params/radix").mkdir(parents=True)
        for p in (isa.ROOT / "spec").iterdir():
            if p.name != "reps":
                (tdp / "spec" / p.name).symlink_to(p)
        for p in (isa.ROOT / "spec/reps").iterdir():
            if p.name != "machine":
                (tdp / "spec/reps" / p.name).symlink_to(p)
        for p in (isa.ROOT / "spec/reps/machine").iterdir():
            if p.name != "params":
                (tdp / "spec/reps/machine" / p.name).symlink_to(p)
        for p in (isa.ROOT / "spec/reps/machine/params").iterdir():
            if p.name != "radix":
                (tdp / "spec/reps/machine/params" / p.name).symlink_to(p)
        (tdp / "spec/reps/machine/params/radix" / f"{name}.yaml").write_text(
            yaml.safe_dump({"id": name, "parameters": par}), encoding="utf-8"
        )
        return isa.derive(name, tdp)


def _n6_core_model(name: str, r: int, d: int) -> dict:
    return _derive_inline(name, {
        "numeric": "positional",
        "radix": r,
        "digits": d,
        "alphabet": "n6",
        "interpretation": "positional",
        "storage_encoding": "residue",
        "address_bits": 32,
        "limb_bits": 64,
    })


def _n6_unit_model(name: str, r: int, d: int) -> dict:
    rep = R.from_params({"numeric": "positional", "radix": r, "digits": d, "alphabet": "n6"})
    W_bits = max(64, ((rep.pattern_bits + 63) // 64) * 64)
    return {
        "name": name,
        "register_bits": W_bits,
        "params": {
            "numeric": "positional",
            "radix": r,
            "digits": d,
            "alphabet": "n6",
            "interpretation": "positional",
            "storage_encoding": "residue",
        },
        "storage_encoding": "residue",
    }


def _make_redundant_twin(rep: R.Representation, ds: list[int]) -> list[int] | None:
    """Construct a distinct N6 digit vector with the exact same integer value as ds, if possible."""
    r = rep.radix
    lo, hi = rep.lo, rep.hi
    for i in range(rep.digits - 1):
        # Try ds[i] -= r, ds[i+1] += 1
        if ds[i] - r >= lo and ds[i + 1] + 1 <= hi:
            twin = list(ds)
            twin[i] -= r
            twin[i + 1] += 1
            return twin
        # Try ds[i] += r, ds[i+1] -= 1
        if ds[i] + r <= hi and ds[i + 1] - 1 >= lo:
            twin = list(ds)
            twin[i] += r
            twin[i + 1] -= 1
            return twin
    return None


def _limbs_str(rep: R.Representation, pl: W.Placement, pattern: int) -> str:
    return " ".join("%x" % x for x in W.to_limbs(rep, pl, pattern))


# ── 1. Schema acceptance and rejection ────────────────────────────────────────────────────────────────────────────

def test_n6_schema_accepts_even_and_rejects_odd():
    """Class N6 accepts even r >= 2 via alphabet='n6' or alphabet_size == r + 1, and rejects odd r."""
    for r in (2, 4, 6, 8, 10):
        rep1 = R.from_params({"numeric": "positional", "radix": r, "digits": 4, "alphabet": "n6"})
        rep2 = R.Representation(r, 4, -(r // 2), "positional", "residue", alphabet_size=r + 1)
        rep3 = R.Representation.n6(r, 4)
        assert rep1 == rep2 == rep3
        assert rep1.is_n6 and rep1.is_redundant
        assert rep1.lo == -(r // 2) and rep1.hi == r // 2
        assert rep1.alphabet_size == r + 1
        assert rep1.canonical_vmin == -(r ** 4 // 2)
        assert rep1.canonical_vmax == (r ** 4 // 2) - 1
        assert rep1.decode(0) == 0

    for r_odd in (3, 5, 7, 9, 11):
        with pytest.raises(R.ReprError):
            R.Representation(r_odd, 4, -(r_odd // 2), "positional", "residue", alphabet_size=r_odd + 1)
        with pytest.raises(R.ReprError):
            R.from_params({"numeric": "positional", "radix": r_odd, "digits": 4, "alphabet": "n6"})
        with pytest.raises(R.ReprError):
            R.Representation.n6(r_odd, 4)

    # Wrong lo or wrong interpretation for N6 must be refused
    with pytest.raises(R.ReprError):
        R.Representation(4, 4, -1, "positional", "residue", alphabet_size=5)
    with pytest.raises(R.ReprError):
        R.Representation(4, 4, -2, "complement", "residue", alphabet_size=5)
    with pytest.raises(R.ReprError):
        R.Representation(4, 4, -2, "positional", "residue", alphabet_size=6)


# ── 2. Exhaustive Python oracle on r=4, d=4 (all 5^4 = 625 digit vectors) ─────────────────────────────────────────

def test_n6_oracle_exhaustive_r4_d4():
    """Exhaustive verification of all 625 digit vectors on r=4, d=4 ([-2..2]^4)."""
    rep = R.from_params({"numeric": "positional", "radix": 4, "digits": 4, "alphabet": "n6"})
    M = 4 ** 4  # 256
    half_m = M // 2  # 128

    by_canon: dict[int, list[list[int]]] = {}
    all_vecs = [list(ds) for ds in itertools.product(range(-2, 3), repeat=4)]
    assert len(all_vecs) == 625

    for ds in all_vecs:
        v = rep.from_digits(ds)
        assert v == ds[0] + 4 * ds[1] + 16 * ds[2] + 64 * ds[3]
        canon_v = ((v + half_m) % M) - half_m
        assert -128 <= canon_v <= 127

        # Digit-vector normalisation & idempotence
        nds = rep.normalise(ds)
        assert rep.from_digits(nds) == canon_v
        assert rep.normalise(nds) == nds
        assert rep.normalise(v) == canon_v
        assert rep.normalise(canon_v) == canon_v

        # Pattern round-trip & pattern normalisation idempotence
        p = rep.encode_digits(ds)
        assert rep.decode_digits(p) == ds
        assert rep.decode(p) == v
        np = rep.normalise_pattern(p)
        assert np == rep.encode(canon_v)
        assert rep.normalise_pattern(np) == np

        # neg, to_int, from_int
        assert rep.neg(v) == (((-v) + half_m) % M) - half_m
        assert rep.to_int(v) == canon_v
        assert rep.from_int(v) == canon_v

        by_canon.setdefault(canon_v, []).append(ds)

    # Every canonical value in [-128, 127] is hit, and redundant equivalents normalise identically & cmp == 0
    assert len(by_canon) == 256
    redundant_pairs = 0
    for cv, group in by_canon.items():
        ref_nds = rep.normalise(group[0])
        for ds in group:
            assert rep.normalise(ds) == ref_nds
            v_a = rep.from_digits(group[0])
            v_b = rep.from_digits(ds)
            assert rep.cmp(v_a, v_b) == 0
            if ds != group[0]:
                redundant_pairs += 1
    assert redundant_pairs > 300

    # Explicit arithmetic check on axis points and redundant values
    axis = [-170, -128, -127, -86, -2, -1, 0, 1, 2, 85, 127, 128, 170]
    for a in axis:
        for b in axis:
            ca = ((a + half_m) % M) - half_m
            cb = ((b + half_m) % M) - half_m
            assert rep.add(a, b) == (((a + b) + half_m) % M) - half_m
            assert rep.sub(a, b) == (((a - b) + half_m) % M) - half_m
            assert rep.mul(a, b) == (((a * b) + half_m) % M) - half_m
            assert rep.cmp(a, b) == ((ca > cb) - (ca < cb))


# ── 3. 10,000 seeded random vectors on r=6, 8, 10 ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("r,d", [(6, 6), (8, 6), (10, 6)], ids=["r6-d6", "r8-d6", "r10-d6"])
def test_n6_oracle_10k_seeded_random(r, d):
    """10,000 seeded random N6 vectors on r=6, 8, 10: normalise, idempotence, equivalence, arithmetic."""
    rep = R.from_params({"numeric": "positional", "radix": r, "digits": d, "alphabet": "n6"})
    M = r ** d
    half_m = M // 2
    rnd = random.Random(20261126 + r * 1000 + d)
    twin_checks = 0

    for _ in range(10_000):
        da = [rnd.randint(rep.lo, rep.hi) for _ in range(d)]
        db = [rnd.randint(rep.lo, rep.hi) for _ in range(d)]
        va = rep.from_digits(da)
        vb = rep.from_digits(db)
        ca = ((va + half_m) % M) - half_m
        cb = ((vb + half_m) % M) - half_m

        # Normalisation & idempotence
        nda = rep.normalise(da)
        assert rep.from_digits(nda) == ca
        assert rep.normalise(nda) == nda
        pa = rep.encode_digits(da)
        assert rep.decode(pa) == va
        assert rep.normalise_pattern(pa) == rep.encode(ca)

        # Redundant-representation equivalence via explicit twin construction
        twin = _make_redundant_twin(rep, da)
        if twin is not None:
            assert twin != da
            assert rep.from_digits(twin) == va
            assert rep.normalise(twin) == nda
            assert rep.cmp(rep.from_digits(twin), va) == 0
            twin_checks += 1

        # Operations on canonicalised values
        assert rep.add(va, vb) == (((va + vb) + half_m) % M) - half_m
        assert rep.sub(va, vb) == (((va - vb) + half_m) % M) - half_m
        assert rep.mul(va, vb) == (((va * vb) + half_m) % M) - half_m
        assert rep.neg(va) == (((-va) + half_m) % M) - half_m
        assert rep.cmp(va, vb) == ((ca > cb) - (ca < cb))
        assert rep.to_int(va) == ca
        assert rep.from_int(ca) == ca

    assert twin_checks > 5_000


# ── 4. C11 wordlib with ASan + UBSan across r=4, 6, 8, 10 ─────────────────────────────────────────────────────────

C_DRIVER = r"""
#include <inttypes.h>
#include <stdio.h>
#include "wm_word.h"

static void read_w(wm_word_t *w)
{
    for (uint32_t i = 0; i < WM_LIMBS; i++) {
        unsigned long long x = 0;
        if (scanf("%llx", &x) != 1) {
            return;
        }
        w->l[i] = x;
    }
}

static void print_w(const wm_word_t *w)
{
    for (uint32_t i = 0; i < WM_LIMBS; i++) {
        printf("%s%llx", i ? " " : "", (unsigned long long)w->l[i]);
    }
    putchar('\n');
}

int main(void)
{
    char op;
    while (scanf(" %c", &op) == 1) {
        wm_word_t a, b, r;
        int32_t st = 0, c = 0;
        if (op == 'Z') {
            read_w(&a);
            st = wm_normalise(&r, &a);
            printf("%d ", st);
            print_w(&r);
        } else if (op == 'Y') {
            /* aliasing check: r == a */
            read_w(&a);
            st = wm_normalise(&a, &a);
            printf("%d ", st);
            print_w(&a);
        } else if (op == 'A' || op == 'S' || op == 'M') {
            read_w(&a);
            read_w(&b);
            st = (op == 'A') ? wm_add(&r, &a, &b) : (op == 'S') ? wm_sub(&r, &a, &b) : wm_mul(&r, &a, &b);
            printf("%d ", st);
            print_w(&r);
        } else if (op == 'N') {
            read_w(&a);
            st = wm_neg(&r, &a);
            printf("%d ", st);
            print_w(&r);
        } else if (op == 'C') {
            read_w(&a);
            read_w(&b);
            st = wm_cmp(&c, &a, &b);
            printf("%d %d\n", st, c);
        } else if (op == 'K') {
            read_w(&a);
            read_w(&b);
            st = wm_alu_cmp(&r, &a, &b);
            printf("%d ", st);
            print_w(&r);
        } else if (op == 'T') {
            int64_t v = 0;
            read_w(&a);
            bool ok = wm_to_i64(&v, &a);
            printf("%d %" PRId64 "\n", ok ? 1 : 0, v);
        } else if (op == 'I') {
            long long v = 0;
            if (scanf("%lld", &v) != 1) {
                return 1;
            }
            wm_from_i64(&r, (int64_t)v);
            printf("0 ");
            print_w(&r);
        } else if (op == 'V') {
            read_w(&a);
            printf("%d\n", wm_valid(&a) ? 1 : 0);
        }
    }
    return 0;
}
"""


@pytest.mark.parametrize("name,r,d", N6_CASES, ids=[c[0] for c in N6_CASES])
def test_n6_wordlib_c11_asan_ubsan(name, r, d, tmp_path):
    """C11 wordlib wm_normalise + wm_add/sub/mul/neg/cmp for N6, compiled with -fsanitize=address,undefined."""
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("no C compiler")
    rep = R.from_params({"numeric": "positional", "radix": r, "digits": d, "alphabet": "n6"})
    pl = W.placement(rep, 64)
    (tmp_path / "wm_word.h").write_text(W.emit_word_h(rep, pl), encoding="utf-8")
    (tmp_path / "wm_word.c").write_text(W.emit_word_c(rep, pl), encoding="utf-8")
    (tmp_path / "drv.c").write_text(C_DRIVER, encoding="utf-8")

    san_flags = ["-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g",
                 "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
    subprocess.run([cc, *san_flags, "-c", "-o", str(tmp_path / "wm_word.o"), str(tmp_path / "wm_word.c")], check=True)
    subprocess.run([cc, "-std=c11", "-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                    "-o", str(tmp_path / "drv"), str(tmp_path / "drv.c"), str(tmp_path / "wm_word.o")], check=True)

    rnd = random.Random(20261126 + r * 31 + d)
    if r == 4 and d == 4:
        vecs = [list(ds) for ds in itertools.product(range(-2, 3), repeat=4)]
    else:
        vecs = [[0] * d, [rep.hi] * d, [rep.lo] * d, [rep.hi] + [0] * (d - 1), [rep.lo, 1] + [0] * (d - 2)]
        vecs += [[rnd.randint(rep.lo, rep.hi) for _ in range(d)] for _ in range(400)]

    lines, exp = [], []
    for ds in vecs:
        va = rep.from_digits(ds)
        pa = rep.encode_digits(ds)
        la = _limbs_str(rep, pl, pa)
        canon_p = rep.encode(rep.wrap(va))
        canon_l = _limbs_str(rep, pl, canon_p)

        # Normalise + aliasing normalise + idempotence
        lines.append(f"Z {la}")
        exp.append(f"0 {canon_l}")
        lines.append(f"Y {la}")
        exp.append(f"0 {canon_l}")
        lines.append(f"Z {canon_l}")
        exp.append(f"0 {canon_l}")

        # Neg, to_i64, from_i64
        lines.append(f"N {la}")
        exp.append(f"0 {_limbs_str(rep, pl, rep.encode(rep.neg(va)))}")
        lines.append(f"T {la}")
        exp.append(f"1 {rep.to_int(va)}")
        lines.append(f"I {va}")
        exp.append(f"0 {canon_l}")

        # Binary ops with a second redundant vector
        ds_b = rnd.choice(vecs)
        vb = rep.from_digits(ds_b)
        lb = _limbs_str(rep, pl, rep.encode_digits(ds_b))
        for code, fn in (("A", rep.add), ("S", rep.sub), ("M", rep.mul)):
            lines.append(f"{code} {la} {lb}")
            exp.append(f"0 {_limbs_str(rep, pl, rep.encode(fn(va, vb)))}")
        c_val = rep.cmp(va, vb)
        lines.append(f"C {la} {lb}")
        exp.append(f"0 {c_val}")
        lines.append(f"K {la} {lb}")
        exp.append(f"0 {_limbs_str(rep, pl, rep.encode(rep.wrap(c_val)))}")

        # Redundant twin equivalence in C11
        twin = _make_redundant_twin(rep, ds)
        if twin is not None:
            lt = _limbs_str(rep, pl, rep.encode_digits(twin))
            lines.append(f"C {la} {lt}")
            exp.append("0 0")
            lines.append(f"Z {lt}")
            exp.append(f"0 {canon_l}")

    # Invalid digit code (>= r + 1) must be refused with status != 0
    inv_pat = rep.alphabet_size  # digit 0 = r + 1 (invalid)
    inv_l = _limbs_str(rep, pl, inv_pat)
    zero_l = _limbs_str(rep, pl, 0)
    lines += [f"V {inv_l}", f"Z {inv_l}", f"C {inv_l} {zero_l}", f"C {zero_l} {inv_l}"]
    exp += ["0", None, "1 0", "2 0"]

    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0:halt_on_error=1", UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    proc = subprocess.run([str(tmp_path / "drv")], input="\n".join(lines) + "\n",
                          capture_output=True, text=True, check=True, env=env)
    out = proc.stdout.strip().split("\n")
    assert len(out) == len(exp)
    for idx, (got, want) in enumerate(zip(out, exp)):
        if want is None:
            assert not got.startswith("0 "), f"line {idx}: expected invalid status, got {got!r}"
        else:
            assert got == want, f"{name} line {idx}: got {got!r}, want {want!r}"


# ── 5. SV-2012 Q-B4 RTL: Verilator + Yosys + Icarus differential ──────────────────────────────────────────────────

@pytest.mark.parametrize("name,r,d", N6_CORE_CASES, ids=[c[0] for c in N6_CORE_CASES])
def test_n6_rtl_lint_yosys_iverilog(name, r, d, tmp_path):
    """SV-2012 Q-B4: bounded-loop N6 normaliser + canonical cmp + core pass Verilator -Wall, Yosys, and Icarus -g2012."""
    m = _n6_core_model(name, r, d)
    core_sv = G.emit_core_sv(m)
    units_sv = G.emit_radix_units(m)
    assert "while (" not in core_sv and "while(" not in core_sv
    assert "while (" not in units_sv and "while(" not in units_sv
    assert f"module {name}_norm_radix" in units_sv

    core_f = tmp_path / f"{name}_core.sv"
    units_f = tmp_path / f"{name}_norm_radix.sv"
    core_f.write_text(core_sv, encoding="utf-8")
    units_f.write_text(units_sv, encoding="utf-8")

    if shutil.which("verilator"):
        v1 = subprocess.run(["verilator", "--lint-only", "-Wall", "--top-module", f"{name}_core", str(core_f)],
                            capture_output=True, text=True)
        assert v1.returncode == 0, v1.stdout + v1.stderr
        v2 = subprocess.run(["verilator", "--lint-only", "-Wall", "--top-module", f"{name}_norm_radix", str(core_f)],
                            capture_output=True, text=True)
        assert v2.returncode == 0, v2.stdout + v2.stderr

    if shutil.which("yosys"):
        y1 = subprocess.run(["yosys", "-q", "-p", f"read_verilog -sv {core_f}; hierarchy -top {name}_core; proc"],
                            capture_output=True, text=True)
        assert y1.returncode == 0, y1.stdout + y1.stderr
        y2 = subprocess.run(["yosys", "-q", "-p", f"read_verilog -sv {units_f}; hierarchy -top {name}_norm_radix; proc"],
                            capture_output=True, text=True)
        assert y2.returncode == 0, y2.stdout + y2.stderr

    if shutil.which("iverilog"):
        iv = subprocess.run(["iverilog", "-g2012", "-o", str(tmp_path / f"{name}.vvp"), str(core_f)],
                            capture_output=True, text=True)
        assert iv.returncode == 0, iv.stdout + iv.stderr


@pytest.mark.parametrize("name,r,d", N6_CASES, ids=[c[0] for c in N6_CASES])
def test_n6_rtl_differential_against_oracle(name, r, d, tmp_path):
    """Icarus -g2012 differential simulation of N6 norm, cmp, neg, add, sub, mul, shl, shr, from_int, to_int."""
    if not shutil.which("iverilog") or not shutil.which("vvp"):
        pytest.skip("iverilog/vvp not available")
    m = _n6_unit_model(name, r, d)
    rep = isa.representation_of(m)
    W_bits = int(m["register_bits"])
    V_bits = rep.digits * rep.digit_bits
    units_sv = G.emit_radix_units(m)
    units_f = tmp_path / f"{name}_units.sv"
    units_f.write_text(units_sv, encoding="utf-8")

    rnd = random.Random(20261126 + r * 77 + d)
    if r == 4 and d == 4:
        vecs = [list(ds) for ds in itertools.product(range(-2, 3), repeat=4)]
    else:
        vecs = [[0] * d, [rep.hi] * d, [rep.lo] * d, [rep.hi] + [0] * (d - 1), [rep.lo, 1] + [0] * (d - 2)]
        vecs += [[rnd.randint(rep.lo, rep.hi) for _ in range(d)] for _ in range(120)]

    checks = []
    for ds_a in vecs:
        va = rep.from_digits(ds_a)
        pa = rep.encode_digits(ds_a)
        canon_pa = rep.encode(rep.wrap(va))
        checks.append(("norm", pa, 0, canon_pa, 0))
        checks.append(("norm", canon_pa, 0, canon_pa, 0))  # idempotence
        checks.append(("neg", pa, 0, rep.encode(rep.neg(va)), 0))
        checks.append(("to_int", pa, 0, rep.to_int(va) & ((1 << 64) - 1), 0))

        # Redundant twin equivalence on RTL norm and cmp
        twin = _make_redundant_twin(rep, ds_a)
        if twin is not None:
            pt = rep.encode_digits(twin)
            checks.append(("norm", pt, 0, canon_pa, 0))
            checks.append(("cmp", pa, pt, rep.encode(rep.wrap(0)), 0))

        ds_b = rnd.choice(vecs)
        vb = rep.from_digits(ds_b)
        pb = rep.encode_digits(ds_b)
        checks.append(("add", pa, pb, rep.encode(rep.add(va, vb)), 0))
        checks.append(("sub", pa, pb, rep.encode(rep.sub(va, vb)), 0))
        checks.append(("mul", pa, pb, rep.encode(rep.mul(va, vb)), 0))
        checks.append(("cmp", pa, pb, rep.encode(rep.wrap(rep.cmp(va, vb))), 0))

        k_val = rnd.choice([0, 1, 2, d - 1, d, -1])
        pk = rep.encode(k_val)
        k_eff = k_val if 0 <= k_val < d else d
        checks.append(("shl", pa, pk, rep.encode(rep.shl(va, k_eff)), 0))
        checks.append(("shr", pa, pk, rep.encode(rep.shr(va, k_eff)), 0))

        h = rnd.randint(-(1 << 63), (1 << 63) - 1)
        checks.append(("from_int", h & ((1 << 64) - 1), 0, rep.encode(rep.from_int(h)), 0))

    # Invalid digit code (>= r + 1) and padding bit fault checks
    inv_patterns = [rep.alphabet_size]
    if W_bits > V_bits:
        inv_patterns.append(1 << V_bits)
    for ip in inv_patterns:
        checks.append(("norm", ip, 0, 0, 1))
        checks.append(("cmp", ip, 0, 0, 1))
        checks.append(("add", ip, rep.encode(1), 0, 1))
        checks.append(("sub", rep.encode(1), ip, 0, 1))
        checks.append(("mul", ip, rep.encode(1), 0, 1))
        checks.append(("neg", ip, 0, 0, 1))
        checks.append(("to_int", ip, 0, 0, 1))

    op_lines = []
    for idx, (op, pa, pb, want_r, want_f) in enumerate(checks):
        op_lines.append(
            f"    a = {W_bits}'h{pa:x}; b = {W_bits}'h{pb:x}; #1;\n"
            f"    if (r_{op} !== {W_bits}'h{want_r:x} || f_{op} !== 1'b{want_f}) begin\n"
            f"      $display(\"FAIL idx={idx} op={op} a=%h b=%h got_r=%h want_r={want_r:x} got_f=%b want_f={want_f}\", a, b, r_{op}, f_{op});\n"
            f"      errors = errors + 1;\n"
            f"    end"
        )

    tb_sv = f"""module tb_{name};
  logic [{W_bits - 1}:0] a, b;
  logic [{W_bits - 1}:0] r_norm, r_neg, r_add, r_sub, r_mul, r_cmp, r_shl, r_shr, r_from_int, r_to_int;
  logic f_norm, f_neg, f_add, f_sub, f_mul, f_cmp, f_shl, f_shr, f_from_int, f_to_int;
  int errors;
  {name}_norm_radix     u_norm     (.a(a), .r(r_norm), .fault(f_norm));
  {name}_neg_radix      u_neg      (.a(a), .r(r_neg), .fault(f_neg));
  {name}_add_radix      u_add      (.a(a), .b(b), .r(r_add), .fault(f_add));
  {name}_sub_radix      u_sub      (.a(a), .b(b), .r(r_sub), .fault(f_sub));
  {name}_mul_radix      u_mul      (.a(a), .b(b), .r(r_mul), .fault(f_mul));
  {name}_cmp_radix      u_cmp      (.a(a), .b(b), .r(r_cmp), .fault(f_cmp));
  {name}_shl_radix      u_shl      (.a(a), .b(b), .r(r_shl), .fault(f_shl));
  {name}_shr_radix      u_shr      (.a(a), .b(b), .r(r_shr), .fault(f_shr));
  {name}_from_int_radix u_from_int (.a(a), .r(r_from_int), .fault(f_from_int));
  {name}_to_int_radix   u_to_int   (.a(a), .r(r_to_int), .fault(f_to_int));
  initial begin
    errors = 0;
{chr(10).join(op_lines)}
    $display("PASS_SUMMARY {name} checks={len(checks)} errors=%0d", errors);
    $finish;
  end
endmodule
"""
    tb_f = tmp_path / f"tb_{name}.sv"
    tb_f.write_text(tb_sv, encoding="utf-8")
    vvp = tmp_path / f"tb_{name}.vvp"
    subprocess.run(["iverilog", "-g2012", "-o", str(vvp), str(units_f), str(tb_f)], check=True)
    sim = subprocess.run(["vvp", str(vvp)], capture_output=True, text=True, check=True)
    assert f"PASS_SUMMARY {name} checks={len(checks)} errors=0" in sim.stdout, sim.stdout + sim.stderr


# ── 6. Planted fault CAUGHT test ──────────────────────────────────────────────────────────────────────────────────

def test_n6_planted_fault_raw_lex_cmp_caught(tmp_path):
    """Planted fault: break canonical cmp to raw lexicographic digit compare -> caught immediately."""
    if not shutil.which("iverilog") or not shutil.which("vvp"):
        pytest.skip("iverilog/vvp not available")
    name = "n6r4d4"
    m = _n6_unit_model(name, 4, 4)
    rep = isa.representation_of(m)
    W_bits = int(m["register_bits"])

    # Two distinct N6 digit vectors representing the exact same integer 2: [2, 0, 0, 0] vs [-2, 1, 0, 0]
    ds1 = [2, 0, 0, 0]
    ds2 = [-2, 1, 0, 0]
    assert rep.from_digits(ds1) == rep.from_digits(ds2) == 2
    p1 = rep.encode_digits(ds1)
    p2 = rep.encode_digits(ds2)
    assert p1 != p2

    # Planted fault in Python: raw lexicographic compare of MSB-first digits disagrees with canonical cmp
    def buggy_raw_lex_cmp(da: list[int], db: list[int]) -> int:
        for x, y in zip(reversed(da), reversed(db)):
            if x != y:
                return 1 if x > y else -1
        return 0

    assert rep.cmp(rep.from_digits(ds1), rep.from_digits(ds2)) == 0
    assert buggy_raw_lex_cmp(ds1, ds2) != 0  # CAUGHT in Python

    # Planted fault in SV-2012 RTL: replace canonical cmp_radix with raw lexicographic digit compare
    cmp_lt_lit = G._sv_hex(W_bits, rep.encode(rep.wrap(-1)))
    cmp_eq_lit = G._sv_hex(W_bits, rep.encode(rep.wrap(0)))
    cmp_gt_lit = G._sv_hex(W_bits, rep.encode(rep.wrap(1)))
    buggy_sv = f"""module {name}_cmp_radix_buggy (
  input  logic [{W_bits - 1}:0] a,
  input  logic [{W_bits - 1}:0] b,
  output logic [{W_bits - 1}:0] r,
  output logic fault
);
  logic lt, gt;
  logic [2:0] da, db;
  logic signed [5:0] sa, sb;
  always_comb begin
    lt = 1'b0; gt = 1'b0;
    da = '0; db = '0; sa = '0; sb = '0;
    for (int i = 0; i < 4; i = i + 1) begin
      da = a[i*3 +: 3];
      db = b[i*3 +: 3];
      sa = (da <= 3'd2) ? $signed({{3'b0, da}}) : ($signed({{3'b0, da}}) - 6'sd5);
      sb = (db <= 3'd2) ? $signed({{3'b0, db}}) : ($signed({{3'b0, db}}) - 6'sd5);
      if (sa < sb) begin lt = 1'b1; gt = 1'b0; end
      else if (sa > sb) begin lt = 1'b0; gt = 1'b1; end
    end
    fault = 1'b0;
    r = lt ? {cmp_lt_lit} : (gt ? {cmp_gt_lit} : {cmp_eq_lit});
  end
endmodule
module tb_fault;
  logic [{W_bits - 1}:0] a, b, r;
  logic f;
  {name}_cmp_radix_buggy u (.a(a), .b(b), .r(r), .fault(f));
  initial begin
    a = {W_bits}'h{p1:x}; b = {W_bits}'h{p2:x}; #1;
    if (r !== {cmp_eq_lit}) $display("FAULT_CAUGHT got=%h want={cmp_eq_lit}", r);
    $finish;
  end
endmodule
"""
    bf = tmp_path / "planted_fault.sv"
    bf.write_text(buggy_sv, encoding="utf-8")
    vvp = tmp_path / "planted_fault.vvp"
    subprocess.run(["iverilog", "-g2012", "-o", str(vvp), str(bf)], check=True)
    sim = subprocess.run(["vvp", str(vvp)], capture_output=True, text=True, check=True)
    assert "FAULT_CAUGHT" in sim.stdout, sim.stdout + sim.stderr


# ── 7. DA2-F01 & DA2-F02 regression tests (ISS N6 load/cmp/branches + QEMU beq/bne) ──────────────────────────────

def test_n6_iss_redundant_ld_cmp_and_branches():
    """DA2-F01: ISS canonicalises N6 redundant loads and routes cmp/beq/bne/blt/bge through rep.cmp."""
    import iss

    m = _n6_core_model("n6r4d12_test", 4, 12)
    rep = isa.representation_of(m)
    half_m = rep.modulus // 2  # 8388608
    # +half_m = [0,...,0,+2] is congruent mod 4^12 to canonical -half_m = [0,...,0,-2]
    pat_pos = rep.encode_digits([0] * 11 + [2])
    pat_neg = rep.encode_digits([0] * 11 + [-2])
    assert rep.decode(pat_pos) == half_m
    assert rep.decode(pat_neg) == -half_m
    assert pat_pos != pat_neg

    asm = """
        li r1, 0x200
        ld r2, 0(r1)
        ld r3, 8(r1)
        cmp r4, r2, r3
        li r5, 1
        beq r2, r3, eq_ok
        li r5, 99
    eq_ok:
        li r6, 0
        bne r2, r3, ne_bad
        li r6, 1
    ne_bad:
        li r7, 0
        blt r3, r2, lt_bad
        li r7, 1
    lt_bad:
        li r8, 0
        bge r3, r2, ge_ok
        li r8, 99
    ge_ok:
        li r9, 1
    """
    mach = iss.Machine(m, 1 << 16)
    img, _ = iss.assemble(m, asm)
    iss.load(mach, img)
    wb = mach.word_bytes
    mach.mem[0x200:0x200 + wb] = pat_pos.to_bytes(wb, "little")
    mach.mem[0x208:0x208 + wb] = pat_neg.to_bytes(wb, "little")

    while mach.pc < len(img):
        mach.step()

    assert mach.reg[2] == -half_m
    assert mach.reg[3] == -half_m
    assert mach.reg[4] == 0
    assert mach.reg[5] == 1
    assert mach.reg[6] == 1
    assert mach.reg[7] == 1
    assert mach.reg[8] == 0
    assert mach.reg[9] == 1

    # Even if uncanonicalised redundant values are placed directly in registers, cmp and all 4 branches agree
    for mn, want_taken in (("beq", True), ("bne", False), ("blt", False), ("bge", True)):
        mach2 = iss.Machine(m, 1 << 16)
        img2, _ = iss.assemble(m, f"{mn} r1, r2, 1f\nli r3, 0\n1:\nli r4, 1\n")
        iss.load(mach2, img2)
        mach2.reg[1] = half_m
        mach2.reg[2] = -half_m
        mach2.step()
        assert (mach2.pc == 8) is want_taken

    mach3 = iss.Machine(m, 1 << 16)
    img3, _ = iss.assemble(m, "cmp r3, r1, r2\n")
    iss.load(mach3, img3)
    mach3.reg[1] = half_m
    mach3.reg[2] = -half_m
    mach3.step()
    assert mach3.reg[3] == 0


def test_n6_qemu_beq_bne_uses_wm_cmp_not_bits_equal(tmp_path):
    """DA2-F02: QEMU HELPER(beq)/HELPER(bne) for N6 use wm_cmp (value equality + D-036), not wm_bits_equal."""
    import gen_qemu

    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("no C compiler")

    m = _n6_core_model("n6r4d12_qemu", 4, 12)
    files = gen_qemu.files_for(m)
    op_h = next(v for k, v in files.items() if k.endswith("/op_helper.c"))
    assert "wm_bits_equal(" not in op_h
    assert op_h.count("wm_cmp(&c, rr(env, ra), rr(env, rb))") == 4

    rep = isa.representation_of(m)
    pl = W.placement(rep, 64)
    (tmp_path / "wm_word.h").write_text(W.emit_word_h(rep, pl), encoding="utf-8")
    (tmp_path / "wm_word.c").write_text(W.emit_word_c(rep, pl), encoding="utf-8")

    # Distinct bit patterns with identical canonical value: [2,0,...] vs [-2,1,0,...] (=2) and [0,...,2] vs [0,...,-2]
    la1 = ", ".join(f"0x{x:x}ULL" for x in W.to_limbs(rep, pl, rep.encode_digits([2] + [0] * 11)))
    la2 = ", ".join(f"0x{x:x}ULL" for x in W.to_limbs(rep, pl, rep.encode_digits([-2, 1] + [0] * 10)))
    lb1 = ", ".join(f"0x{x:x}ULL" for x in W.to_limbs(rep, pl, rep.encode_digits([0] * 11 + [2])))
    lb2 = ", ".join(f"0x{x:x}ULL" for x in W.to_limbs(rep, pl, rep.encode_digits([0] * 11 + [-2])))
    lbad = ", ".join(f"0x{x:x}ULL" for x in W.to_limbs(rep, pl, rep.alphabet_size))

    drv = f"""
#include <assert.h>
#include <stdio.h>
#include "wm_word.h"

int main(void) {{
    wm_word_t a1 = {{{{ {la1} }}}};
    wm_word_t a2 = {{{{ {la2} }}}};
    wm_word_t b1 = {{{{ {lb1} }}}};
    wm_word_t b2 = {{{{ {lb2} }}}};
    wm_word_t bad = {{{{ {lbad} }}}};
    int32_t c = 99;

    /* Planted-fault baseline: raw wm_bits_equal returns false on equivalent redundant words */
    assert(!wm_bits_equal(&a1, &a2));
    assert(!wm_bits_equal(&b1, &b2));

    /* Fixed HELPER(beq)/HELPER(bne) semantics via wm_cmp: equal canonical values give c == 0 */
    assert(wm_cmp(&c, &a1, &a2) == WM_OK && c == 0);
    assert(wm_cmp(&c, &b1, &b2) == WM_OK && c == 0);
    assert(wm_cmp(&c, &bad, &a1) == WM_ERR_INVALID_A);
    assert(wm_cmp(&c, &a1, &bad) == WM_ERR_INVALID_B);

    printf("DA2_F02_OK\\n");
    return 0;
}}
"""
    (tmp_path / "drv.c").write_text(drv, encoding="utf-8")
    san = ["-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g",
           "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
    subprocess.run([cc, *san, "-c", "-o", str(tmp_path / "wm_word.o"), str(tmp_path / "wm_word.c")], check=True)
    subprocess.run([cc, *san, "-o", str(tmp_path / "drv"), str(tmp_path / "drv.c"), str(tmp_path / "wm_word.o")], check=True)
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0:halt_on_error=1", UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1")
    out = subprocess.run([str(tmp_path / "drv")], capture_output=True, text=True, check=True, env=env)
    assert "DA2_F02_OK" in out.stdout
