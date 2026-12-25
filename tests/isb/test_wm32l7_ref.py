# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Compiled C11 edge-case test suite for spec/ref/machine_wm32l7/wm32l7.c (DA-R3 MIN-01, MIN-02)."""
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_wm32l7_ref_c11_edge_cases():
    """Compile wm32l7.c and binary_integer.c with -std=c11 -Wall -Wextra -Werror and assert
    sign-extension, masking, overflow/wrapping, shifts, and bin_cmp32 edge cases."""
    cc = shutil.which("gcc") or shutil.which("cc")
    assert cc, "host C compiler is required"

    wm32l7_dir = ROOT / "spec/ref/machine_wm32l7"
    bin_dir = ROOT / "spec/ref/binary_integer"
    wm32l7_c = wm32l7_dir / "wm32l7.c"
    bin_c = bin_dir / "binary_integer.c"
    assert wm32l7_c.is_file() and bin_c.is_file()

    harness = r"""#include <assert.h>
#include <stdint.h>
#include "wm32l7.h"
#include "binary_integer.h"

int main(void) {
    /* 1. Sign extension (wm32l7_val32), including dirty upper 32 bits. */
    assert(wm32l7_val32(0x0ULL, 0) == 0x0ULL);
    assert(wm32l7_val32(0x7fffffffULL, 0) == 0x000000007fffffffULL);
    assert(wm32l7_val32(0x80000000ULL, 0) == 0xffffffff80000000ULL);
    assert(wm32l7_val32(0xffffffffULL, 0) == 0xffffffffffffffffULL);
    assert(wm32l7_val32(0xdeadbeef00000001ULL, 0) == 0x0000000000000001ULL);
    assert(wm32l7_val32(0xdeadbeef7fffffffULL, 0) == 0x000000007fffffffULL);
    assert(wm32l7_val32(0x1234567880000000ULL, 0) == 0xffffffff80000000ULL);
    assert(wm32l7_val32(0xffffffff00000000ULL, 0) == 0x0ULL);

    /* 2. Masking (wm32l7_word32, wm32l7_imm32, wm32l7_beq32, wm32l7_bne32). */
    assert(wm32l7_word32(0xdeadbeef12345678ULL, 0) == 0x12345678ULL);
    assert(wm32l7_imm32(0xfeedfacecafebabeULL, 0) == 0xcafebabeULL);
    assert(wm32l7_beq32(0x1111111100000042ULL, 0x2222222200000042ULL) == 1u);
    assert(wm32l7_bne32(0x1111111100000042ULL, 0x2222222200000042ULL) == 0u);
    assert(wm32l7_beq32(0x0000000000000042ULL, 0x0000000000000043ULL) == 0u);
    assert(wm32l7_bne32(0x0000000000000042ULL, 0x0000000000000043ULL) == 1u);

    /* 3. Overflow and wrapping (neg, add, sub, mul, ea). */
    assert(wm32l7_neg32(0x80000000ULL, 0) == 0x80000000ULL);
    assert(wm32l7_neg32(0x0ULL, 0) == 0x0ULL);
    assert(wm32l7_neg32(0x1ULL, 0) == 0xffffffffULL);
    assert(wm32l7_add32(0x7fffffffULL, 1ULL) == 0x80000000ULL);
    assert(wm32l7_add32(0xffffffffULL, 1ULL) == 0x0ULL);
    assert(wm32l7_sub32(0x80000000ULL, 1ULL) == 0x7fffffffULL);
    assert(wm32l7_sub32(0x0ULL, 1ULL) == 0xffffffffULL);
    assert(wm32l7_mul32(0x80000000ULL, 2ULL) == 0x0ULL);
    assert(wm32l7_mul32(0xffffffffULL, 0xffffffffULL) == 0x1ULL);
    assert(wm32l7_ea32(0xffffffffULL, 1ULL) == 0x0ULL);
    assert(wm32l7_ea32(0x80000000ULL, 0x80000000ULL) == 0x0ULL);
    assert(wm32l7_ea32(0x1000ULL, (uint64_t)(int64_t)-16) == 0xff0ULL);

    /* 4. Shifts (shl, shr: count masked modulo 32, arithmetic sign fill on negative). */
    assert(wm32l7_shl32(1ULL, 32ULL) == 1ULL);
    assert(wm32l7_shl32(1ULL, 31ULL) == 0x80000000ULL);
    assert(wm32l7_shr32(0x80000000ULL, 32ULL) == 0x80000000ULL);
    assert(wm32l7_shr32(0x80000000ULL, 1ULL) == 0xc0000000ULL);
    assert(wm32l7_shr32(0x80000000ULL, 31ULL) == 0xffffffffULL);
    assert(wm32l7_shr32(0x7fffffffULL, 1ULL) == 0x3fffffffULL);

    /* 5. Signed comparison (bin_cmp32, wm32l7_cmp32, wm32l7_blt32, wm32l7_bge32). */
    assert(bin_cmp32(0x80000000ULL, 0x7fffffffULL) == 0xffffffffu);
    assert(wm32l7_cmp32(0x80000000ULL, 0x7fffffffULL) == 0xffffffffu);
    assert(wm32l7_blt32(0x80000000ULL, 0x7fffffffULL) == 1u);
    assert(wm32l7_bge32(0x80000000ULL, 0x7fffffffULL) == 0u);
    assert(bin_cmp32(0xffffffffULL, 0x0ULL) == 0xffffffffu);
    assert(wm32l7_blt32(0xffffffffULL, 0x0ULL) == 1u);
    assert(wm32l7_bge32(0xffffffffULL, 0x0ULL) == 0u);
    assert(bin_cmp32(0x7fffffffULL, 0x80000000ULL) == 1u);
    assert(wm32l7_blt32(0x7fffffffULL, 0x80000000ULL) == 0u);
    assert(wm32l7_bge32(0x7fffffffULL, 0x80000000ULL) == 1u);
    assert(bin_cmp32(0xaaaa00000005ULL, 0xbbbb00000005ULL) == 0u);
    assert(wm32l7_blt32(0xaaaa00000005ULL, 0xbbbb00000005ULL) == 0u);
    assert(wm32l7_bge32(0xaaaa00000005ULL, 0xbbbb00000005ULL) == 1u);

    return 0;
}
"""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        src = d / "wm32l7_edge_test.c"
        exe = d / "wm32l7_edge_test"
        src.write_text(harness, encoding="utf-8")
        subprocess.run(
            [
                cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                f"-I{wm32l7_dir}", f"-I{bin_dir}",
                str(src), str(wm32l7_c), str(bin_c),
                "-o", str(exe),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
        assert run.returncode == 0, run.stderr
