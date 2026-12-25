/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: MIT
 * G4: machine timer through the CLINT of the RC2 draft (mtime and mtimecmp as memory-mapped 64-bit registers).
 * timer_arm(interval) sets the next interrupt interval cycles from now. Self-contained: the two addresses are the
 * only machine facts it uses (from gen/os/contract.py devices.mtime and devices.mtimecmp). */
/* Traces: MRD WMS-04 | Design: DES-OS-XV6-011
   Tested by: tests/os/xv6/test_timer_devintr.c */
#include "types.h"
#define CLINT_MTIME    0x0200BFF8UL
#define CLINT_MTIMECMP 0x02004000UL
void timer_arm (uint64 interval)
{
  volatile uint64 *mtime = (volatile uint64 *) CLINT_MTIME;
  volatile uint64 *cmp = (volatile uint64 *) CLINT_MTIMECMP;
  *cmp = *mtime + interval;
}
