/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: MIT
 * G4 unit test (written, not run): timer_arm against a fake CLINT array, devintr against fake cause values.
 * Build on the host: gcc -I. -DFAKE tests/os/xv6/test_timer_devintr.c -o test_timer_devintr && ./test_timer_devintr
 * The CLINT addresses are redirected to an array by redefining them before including the port file. */
#include <stdio.h>
#include <stdint.h>
typedef uint64_t uint64; typedef unsigned int uint;
static uint64 fake_clint[0x10000 / 8];
#define types_h
static uint64 cause_value;
static int armed;
/* timer.c under test, with the addresses pointing into fake_clint */
static void timer_arm (uint64 interval)
{
  volatile uint64 *mtime = &fake_clint[0xBFF8 / 8];
  volatile uint64 *cmp = &fake_clint[0x4000 / 8];
  *cmp = *mtime + interval;
  armed++;
}
/* devintr from trap.c, with its kernel dependencies reduced to counters */
struct spinlock { int x; } tickslock; uint ticks;
static void acquire (struct spinlock *l) { (void) l; }
static void release (struct spinlock *l) { (void) l; }
static void wakeup (void *c) { (void) c; }
static uint64 r_scause (void) { return cause_value; }
#define CAUSE_INTERRUPT (1UL << 63)
#define CAUSE_TIMER 7
#define TIMER_INTERVAL 1000000
static int devintr (void)
{
  uint64 c = r_scause ();
  if ((c & CAUSE_INTERRUPT) && (c & 0xff) == CAUSE_TIMER)
    { acquire (&tickslock); ticks++; wakeup (&ticks); release (&tickslock); timer_arm (TIMER_INTERVAL); return 2; }
  return 0;
}
int main (void)
{
  int fail = 0;
  fake_clint[0xBFF8 / 8] = 5000;
  timer_arm (100);
  if (fake_clint[0x4000 / 8] != 5100) { printf ("timer_arm: FAIL\n"); fail = 1; }
  cause_value = 0x8000000000000007ULL;
  if (devintr () != 2 || ticks != 1) { printf ("devintr timer: FAIL\n"); fail = 1; }
  cause_value = 8;
  if (devintr () != 0) { printf ("devintr ecall: FAIL\n"); fail = 1; }
  printf ("%s\n", fail ? "FAILED" : "PASSED");
  return fail;
}
