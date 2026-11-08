/* © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
 * SPDX-License-Identifier: GPL-3.0-or-later
 * btblas: BLAS-shaped kernels over balanced ternary words (WP-C5), on the xayebt instructions.
 * Element type: bt_t, one 32-trit balanced ternary word in the active encoding (pair) in a 64-bit register.
 * Arithmetic wraps modulo 3^32 exactly as the specification's add and mul do. OpenBLAS has no ternary type, so
 * these keep BLAS names and argument order (n, x, incx, ...) with the bt_ prefix rather than entering OpenBLAS. */
#ifndef BTBLAS_H
#define BTBLAS_H
#include <stddef.h>
typedef unsigned long bt_t;
bt_t bt_dot (size_t n, const bt_t *x, size_t incx, const bt_t *y, size_t incy);
void bt_axpy (size_t n, bt_t alpha, const bt_t *x, size_t incx, bt_t *y, size_t incy);
/* C = A B + C, row-major, A is m x k, B is k x n, C is m x n */
void bt_gemm (size_t m, size_t n, size_t k, const bt_t *a, const bt_t *b, bt_t *c);
#endif
