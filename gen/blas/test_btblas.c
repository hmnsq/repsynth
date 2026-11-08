/* © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
 * SPDX-License-Identifier: GPL-3.0-or-later
 * WP-C5 acceptance: dot, axpy and gemm on the new instructions equal the same computations through the
 * specification's reference functions (spec/ref/balanced_ternary), on seeded operands converted with from_int. */
#include <stdio.h>
#include <stdint.h>
#include "btblas.h"
#include "balanced_ternary.h"
static uint64_t s = 20261108u;
static long rnd (void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (long) (s % 2001) - 1000; }
static bt_t bt (long v) { return bt_from_int32 ((uint64_t) v, 0); }
#define N 37
int main (void)
{
  static bt_t x[N], y[N], y2[N], a[N * 13], b[13 * 11], c[N * 11], c2[N * 11];
  int bad = 0;
  for (int i = 0; i < N; i++) { x[i] = bt (rnd ()); y[i] = y2[i] = bt (rnd ()); }
  bt_t ref = 0;
  for (int i = 0; i < N; i++) ref = bt_add32 (ref, bt_mul32 (x[i], y[i]));
  bad += bt_dot (N, x, 1, y, 1) != ref;
  bt_t alpha = bt (-7);
  bt_axpy (N, alpha, x, 1, y, 1);
  for (int i = 0; i < N; i++) bad += y[i] != bt_add32 (y2[i], bt_mul32 (alpha, x[i]));
  for (int i = 0; i < N * 13; i++) a[i] = bt (rnd ());
  for (int i = 0; i < 13 * 11; i++) b[i] = bt (rnd ());
  for (int i = 0; i < N * 11; i++) c[i] = c2[i] = bt (rnd ());
  bt_gemm (N, 11, 13, a, b, c);
  for (int i = 0; i < N; i++)
    for (int j = 0; j < 11; j++)
      {
        bt_t r = c2[i * 11 + j];
        for (int p = 0; p < 13; p++) r = bt_add32 (r, bt_mul32 (a[i * 13 + p], b[p * 11 + j]));
        bad += c[i * 11 + j] != r;
      }
  printf ("btblas: dot 1, axpy %d, gemm %dx%dx%d: %d mismatches\n", N, N, 11, 13, bad);
  return bad != 0;
}
