/* © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
 * SPDX-License-Identifier: GPL-3.0-or-later
 * btblas kernels on the xayebt intrinsics (gen/insn/out/balanced_ternary/xayebt.h). With the patched GCC, the
 * builtins __builtin_riscv_aye_bt_add/mul give the same instructions (P4.10). The gemm kernel works in 4x4 blocks
 * so the accumulators stay in registers. */
#include "btblas.h"
#include "xayebt.h"

bt_t bt_dot (size_t n, const bt_t *x, size_t incx, const bt_t *y, size_t incy)
{
  bt_t acc = 0;   /* the all-zero word is the ternary zero in the pair encoding */
  for (size_t i = 0; i < n; i++)
    acc = xayebt_add (acc, xayebt_mul (x[i * incx], y[i * incy]));
  return acc;
}

void bt_axpy (size_t n, bt_t alpha, const bt_t *x, size_t incx, bt_t *y, size_t incy)
{
  for (size_t i = 0; i < n; i++)
    y[i * incy] = xayebt_add (y[i * incy], xayebt_mul (alpha, x[i * incx]));
}

void bt_gemm (size_t m, size_t n, size_t k, const bt_t *a, const bt_t *b, bt_t *c)
{
  for (size_t i0 = 0; i0 < m; i0 += 4)
    for (size_t j0 = 0; j0 < n; j0 += 4)
      {
        bt_t acc[4][4];
        for (size_t i = 0; i < 4; i++)
          for (size_t j = 0; j < 4; j++)
            acc[i][j] = (i0 + i < m && j0 + j < n) ? c[(i0 + i) * n + j0 + j] : 0;
        for (size_t p = 0; p < k; p++)
          for (size_t i = 0; i < 4 && i0 + i < m; i++)
            {
              bt_t av = a[(i0 + i) * k + p];
              for (size_t j = 0; j < 4 && j0 + j < n; j++)
                acc[i][j] = xayebt_add (acc[i][j], xayebt_mul (av, b[p * n + j0 + j]));
            }
        for (size_t i = 0; i < 4 && i0 + i < m; i++)
          for (size_t j = 0; j < 4 && j0 + j < n; j++)
            c[(i0 + i) * n + j0 + j] = acc[i][j];
      }
}
