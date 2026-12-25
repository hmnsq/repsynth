/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: MIT
 * G4: trap handling for a word machine (RC2 draft cause numbers). Replaces xv6-riscv kernel/trap.c's
 * machine-dependent parts; the scheduling and system-call logic is xv6's own and unchanged. */
/* Traces: MRD WMS-04 | Design: DES-OS-XV6-012
   Tested by: tests/os/xv6/test_timer_devintr.c */
#include "types.h"
#include "param.h"
#include "memlayout.h"
#include "riscv.h"
#include "spinlock.h"
#include "proc.h"
#include "defs.h"
#define CAUSE_INTERRUPT   (1UL << 63)
#define CAUSE_TIMER       7
#define CAUSE_ECALL_U     8
#define TIMER_INTERVAL    1000000
void timer_arm (uint64 interval);
extern void kernelvec (void);
extern char trampoline[], uservec[], userret[];
struct spinlock tickslock;
uint ticks;

/* 2 for the timer interrupt (re-armed here), 0 for anything else: interrupts other than the timer do not exist
   in the RC2 draft (external interrupts are reserved). */
int devintr (void)
{
  uint64 c = r_scause ();
  if ((c & CAUSE_INTERRUPT) && (c & 0xff) == CAUSE_TIMER)
    {
      acquire (&tickslock);
      ticks++;
      wakeup (&ticks);
      release (&tickslock);
      timer_arm (TIMER_INTERVAL);
      return 2;
    }
  return 0;
}

void usertrap (void)
{
  int which = 0;
  struct proc *p = myproc ();
  w_stvec ((uint64) kernelvec);
  p->trapframe->epc = r_sepc ();
  if (r_scause () == CAUSE_ECALL_U)
    {
      if (killed (p))
        exit (-1);
      p->trapframe->epc += 4;
      intr_on ();
      syscall ();
    }
  else if ((which = devintr ()) == 0)
    {
      printf ("usertrap(): cause %lx pid=%d epc=%lx tval=%lx\n", r_scause (), p->pid, r_sepc (), r_stval ());
      setkilled (p);
    }
  if (killed (p))
    exit (-1);
  if (which == 2)
    yield ();
  usertrapret ();
}

void kerneltrap (void)
{
  uint64 epc = r_sepc (), status = r_sstatus ();
  int which = devintr ();
  if (which == 0)
    {
      printf ("kerneltrap: cause %lx epc %lx tval %lx\n", r_scause (), epc, r_stval ());
      panic ("kerneltrap");
    }
  if (which == 2 && myproc () != 0)
    yield ();
  w_sepc (epc);
  w_sstatus (status);
}
