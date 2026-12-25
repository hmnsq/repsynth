/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: MIT
 * G4: start() for a word machine with M and U modes only (RC2 draft). xv6-riscv's start.c drops from M to S mode;
 * here the kernel stays in M mode: set the trap vector, enable the timer interrupt, arm the first tick, run main. */
/* Traces: MRD WMS-04 | Design: DES-OS-XV6-010
   Tested by: tests/isb/test_xv6_kernel_c.py */
#include "types.h"
#include "param.h"
#include "memlayout.h"
#include "riscv.h"
#include "defs.h"
void main (void);
void timer_arm (uint64 interval);
extern void kernelvec (void);
__attribute__ ((aligned (16))) char stack0[4096 * NCPU];
void start (void)
{
  w_stvec ((uint64) kernelvec);       /* tvec */
  w_satp (0);                         /* paging off until kvminit */
  w_sie (r_sie () | SIE_STIE);        /* ie.MTIE */
  timer_arm (1000000);
  intr_on ();
  main ();
}
