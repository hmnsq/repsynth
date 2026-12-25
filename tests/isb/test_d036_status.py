# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: verification of D-036 (ratified D6) across C wordlib, Python wordlib, ISS, QEMU, and RTL.

Verifies:
  1. C wordlib (gen/isb/wordlib.py): ALU functions return 0 on valid operands and non-zero bitmask
     (1=invalid a, 2=invalid b, 3=both invalid) on invalid operands, including radix 2^b (wr2p70x2) with
     invalid padding bits where old code returned void and wrote valid 0.
  2. Python wordlib.alu_eval: raises InvalidOperandError naming the invalid operand(s).
  3. ISS (gen/isb/iss.py): raises Fault (architectural trap) when an ALU instruction sees an invalid operand.
  4. QEMU (gen/isb/gen_qemu.py): positional radix targets check non-zero status and invoke <n>_fault(...).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import gen_qemu  # noqa: E402
import isa  # noqa: E402
import iss  # noqa: E402
import representation as R  # noqa: E402
import wordlib as W  # noqa: E402


@pytest.mark.parametrize("rep,L", [
    (R.Representation(2 ** 70, 2), 64),                    # wr2p70x2: radix 2^b, invalid via padding bit
    (R.Representation(6, 11, -2, "positional"), 64),       # wr6o11: asymmetric offset, invalid digit + padding
    (R.Representation(5, 13, -2, "positional"), 64),       # wr5b13: balanced radix 5
    (R.Representation(7, 23, -3, "positional"), 64),       # wr7b23: balanced radix 7
    (R.Representation(10, 20), 64),                        # wr10c20: ten's complement
])
def test_d036_c_out_of_band_status(rep, L, tmp_path):
    """Verifies: emit_word_h, emit_word_c | Design: DES-REPR-106, DES-REPR-107, D6 (D-036)"""
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("no C compiler")
    pl = W.placement(rep, L)
    (tmp_path / "wm_word.h").write_text(W.emit_word_h(rep, pl), encoding="utf-8")
    (tmp_path / "wm_word.c").write_text(W.emit_word_c(rep, pl), encoding="utf-8")

    valid_limbs = W.to_limbs(rep, pl, rep.encode(1))
    # Construct guaranteed invalid limbs (non-zero padding bit if any, else invalid digit code)
    inv_limbs = list(valid_limbs)
    pad_idx = [i for i, u in enumerate(pl.used) if u != (1 << L) - 1]
    if pad_idx:
        inv_limbs[pad_idx[0]] |= ((1 << L) - 1) & ~pl.used[pad_idx[0]]
    else:
        inv_limbs[0] = (1 << rep.digit_bits) - 1

    valid_init = ", ".join(f"0x{x:x}ULL" for x in valid_limbs)
    inv_init = ", ".join(f"0x{x:x}ULL" for x in inv_limbs)
    drv = f"""
#include <assert.h>
#include <stdio.h>
#include "wm_word.h"
int main(void) {{
    wm_word_t v = {{{{ {valid_init} }}}};
    wm_word_t bad = {{{{ {inv_init} }}}};
    wm_word_t r;
    int32_t c = 99;
    assert(wm_valid(&v));
    assert(!wm_valid(&bad));
    assert(wm_add(&r, &v, &v) == WM_OK);
    assert(wm_add(&r, &bad, &v) == WM_ERR_INVALID_A);
    assert(wm_add(&r, &v, &bad) == WM_ERR_INVALID_B);
    assert(wm_add(&r, &bad, &bad) == WM_ERR_INVALID_AB);
    assert(wm_sub(&r, &bad, &v) == WM_ERR_INVALID_A);
    assert(wm_mul(&r, &v, &bad) == WM_ERR_INVALID_B);
    assert(wm_neg(&r, &bad) == WM_ERR_INVALID_A);
    assert(wm_shl(&r, &bad, 1U) == WM_ERR_INVALID_A);
    assert(wm_shr(&r, &bad, 1U) == WM_ERR_INVALID_A);
    assert(wm_to_int(&r, &bad) == WM_ERR_INVALID_A);
    assert(wm_cmp(&c, &v, &v) == WM_OK && c == 0);
    assert(wm_cmp(&c, &bad, &v) == WM_ERR_INVALID_A && c == 0);
    assert(wm_cmp(&c, &v, &bad) == WM_ERR_INVALID_B && c == 0);
    assert(wm_cmp(&c, &bad, &bad) == WM_ERR_INVALID_AB && c == 0);
    assert(wm_alu_cmp(&r, &bad, &v) == WM_ERR_INVALID_A);
    uint64_t u_out = 123ULL;
    uint32_t k_out = 99U;
    assert(wm_to_u64_checked(&u_out, &v) == WM_OK && u_out == 1ULL);
    assert(wm_to_u64_checked(&u_out, &bad) == WM_ERR_INVALID_A && u_out == 0ULL);
    assert(wm_shift_count_checked(&k_out, &v) == WM_OK && k_out == 1U);
    assert(wm_shift_count_checked(&k_out, &bad) == WM_ERR_INVALID_A && k_out == 0U);
    printf("D036_OK\\n");
    return 0;
}}
"""
    (tmp_path / "drv.c").write_text(drv, encoding="utf-8")
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-c",
                    "-o", str(tmp_path / "wm_word.o"), str(tmp_path / "wm_word.c")], check=True)
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1",
                    "-o", str(tmp_path / "drv"), str(tmp_path / "drv.c"), str(tmp_path / "wm_word.o")], check=True)
    out = subprocess.run([str(tmp_path / "drv")], capture_output=True, text=True, check=True)
    assert "D036_OK" in out.stdout


def test_d036_python_raises_exception():
    """Verifies: wordlib.alu_eval, InvalidOperandError | Design: D6 (D-036)"""
    rep = R.Representation(2 ** 70, 2)
    pl = W.placement(rep, 64)
    v = W.to_limbs(rep, pl, rep.encode(1))
    bad = list(v)
    bad[1] |= 0x100
    assert W.alu_eval(rep, pl, "add", v, v) == W.to_limbs(rep, pl, rep.encode(2))
    with pytest.raises(W.InvalidOperandError, match="operand a"):
        W.alu_eval(rep, pl, "add", bad, v)
    with pytest.raises(W.InvalidOperandError, match="operand b"):
        W.alu_eval(rep, pl, "add", v, bad)
    with pytest.raises(W.InvalidOperandError, match="operands a and b"):
        W.alu_eval(rep, pl, "add", bad, bad)


def test_d036_iss_traps_on_invalid_operand():
    """Verifies: iss.Machine._get_valid | Design: D6 (D-036)"""
    m = isa.derive("wr7b23")
    mach = iss.Machine(m, 1 << 16)
    img, _ = iss.assemble(m, "add r3, r1, r2\n")
    iss.load(mach, img)
    mach.reg[1] = mach.vmax + 1          # corrupt register with out-of-range invalid value
    with pytest.raises(iss.Fault, match="D-036"):
        mach.step()


def test_d036_qemu_maps_nonzero_status_to_fault():
    """Verifies: gen_qemu._limb_op_helper_c | Design: D6 (D-036)"""
    files = gen_qemu.render()
    for n in sorted(isa.radix_instances()):
        op_h = files[f"gen/isb/targets/{n}/qemu/target/{n}/op_helper.c"]
        assert f'{n}_fault(env_cpu(env), 0, "invalid ALU operand (D-036)")' in op_h
        assert f'{n}_fault(env_cpu(env), 0, "invalid compare operand (D-036)")' in op_h
        assert "wm_cmp(&c," in op_h


def test_d036_sentinel_free_wr10c20_int64_min_and_shift_count(tmp_path):
    """DA2-F03: wm_to_u64_checked and wm_shift_count_checked eliminate in-band sentinel collisions."""
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        pytest.skip("no C compiler")
    rep = R.Representation(10, 20)  # wr10c20
    pl = W.placement(rep, 64)
    (tmp_path / "wm_word.h").write_text(W.emit_word_h(rep, pl), encoding="utf-8")
    (tmp_path / "wm_word.c").write_text(W.emit_word_c(rep, pl), encoding="utf-8")

    valid_min_limbs = W.to_limbs(rep, pl, rep.encode(-(1 << 63)))
    valid_digits_limbs = W.to_limbs(rep, pl, rep.encode(rep.digits))
    bad_limbs = list(valid_min_limbs)
    bad_limbs[0] = (bad_limbs[0] & ~0xF) | 0xF  # invalid decimal digit code 15

    fmt_l = lambda xs: ", ".join(f"0x{x:x}ULL" for x in xs)
    drv = f"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "wm_word.h"

int main(void) {{
    wm_word_t valid_min = {{{{ {fmt_l(valid_min_limbs)} }}}};
    wm_word_t valid_dig = {{{{ {fmt_l(valid_digits_limbs)} }}}};
    wm_word_t bad = {{{{ {fmt_l(bad_limbs)} }}}};
    uint64_t u = 0xDEADBEEFULL;
    uint32_t k = 99U;

    assert(wm_valid(&valid_min));
    assert(wm_valid(&valid_dig));
    assert(!wm_valid(&bad));

    /* Planted-fault baseline: legacy unchecked functions collide in-band */
    assert(wm_to_u64(&valid_min) == 0x8000000000000000ULL);
    assert(wm_to_u64(&bad) == 0x8000000000000000ULL);
    assert(wm_shift_count(&valid_dig) == WM_DIGITS);
    assert(wm_shift_count(&bad) == WM_DIGITS);

    /* Sentinel-free checked API distinguishes valid boundary values from invalid words */
    assert(wm_to_u64_checked(&u, &valid_min) == WM_OK);
    assert(u == 0x8000000000000000ULL);
    assert(wm_to_u64_checked(&u, &bad) == WM_ERR_INVALID_A);
    assert(u == 0ULL);

    assert(wm_shift_count_checked(&k, &valid_dig) == WM_OK);
    assert(k == WM_DIGITS);
    assert(wm_shift_count_checked(&k, &bad) == WM_ERR_INVALID_A);
    assert(k == 0U);

    printf("DA2_F03_OK\\n");
    return 0;
}}
"""
    (tmp_path / "drv.c").write_text(drv, encoding="utf-8")
    san = ["-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g",
           "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
    subprocess.run([cc, *san, "-c", "-o", str(tmp_path / "wm_word.o"), str(tmp_path / "wm_word.c")], check=True)
    subprocess.run([cc, *san, "-o", str(tmp_path / "drv"), str(tmp_path / "drv.c"), str(tmp_path / "wm_word.o")], check=True)
    out = subprocess.run([str(tmp_path / "drv")], capture_output=True, text=True, check=True)
    assert "DA2_F03_OK" in out.stdout


@pytest.mark.parametrize("asm_src", [
    "shl r3, r1, r2\n",
    "shr r3, r1, r2\n",
    "beq r1, r2, 1f\n1:\nli r3, 0\n",
    "bne r1, r2, 1f\n1:\nli r3, 0\n",
    "blt r1, r2, 1f\n1:\nli r3, 0\n",
    "bge r1, r2, 1f\n1:\nli r3, 0\n",
])
@pytest.mark.parametrize("bad_reg,bad_val", [
    (1, None),
    (2, None),
    (1, "overflow"),
    (2, "overflow"),
])
def test_d036_iss_traps_on_shl_shr_and_branches(asm_src, bad_reg, bad_val):
    """DA2-F04: ISS raises Fault (D-036) on invalid operands in shl, shr, beq, bne, blt, bge."""
    m = isa.derive("wr7b23")
    mach = iss.Machine(m, 1 << 16)
    img, _ = iss.assemble(m, asm_src)
    iss.load(mach, img)
    mach.reg[1] = 1
    mach.reg[2] = 1
    mach.reg[bad_reg] = (mach.vmax + 1) if bad_val == "overflow" else bad_val
    with pytest.raises(iss.Fault, match="D-036"):
        mach.step()


def test_d036_qemu_no_unchecked_sentinels_or_bits_equal():
    """DA2-F02 + DA2-F03: positional QEMU helpers use wm_cmp, wm_to_u64_checked, wm_shift_count_checked, and wm_valid."""
    files = gen_qemu.render()
    for n in sorted(isa.radix_instances()):
        op_h = files[f"gen/isb/targets/{n}/qemu/target/{n}/op_helper.c"]
        assert "wm_bits_equal(" not in op_h
        assert "wm_to_u64(" not in op_h
        assert "wm_shift_count(" not in op_h
        assert "wm_to_u64_checked(" in op_h
        assert "wm_shift_count_checked(" in op_h
        assert "if (!wm_valid(rr(env, rs)))" in op_h
        assert op_h.count("wm_cmp(&c, rr(env, ra), rr(env, rb))") == 4
