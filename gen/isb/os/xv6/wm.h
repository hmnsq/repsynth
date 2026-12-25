/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: MIT
 * RC4: replacement for xv6-riscv's kernel/riscv.h on a word machine with the RC2 privileged extension (draft).
 * It keeps xv6's function names, so the portable kernel code is unchanged. xv6-riscv runs its kernel in S mode;
 * the extension has M and U only, so every S-mode register name maps to the M-mode CSR of the extension. */
/* Traces: MRD WMS-04 | Design: DES-OS-XV6-013
   Tested by: tests/isb/test_xv6_kernel_c.py */
#ifndef WM_H
#define WM_H
#ifndef __ASSEMBLER__
typedef unsigned long uint64;
#define CSR_STATUS 0x300
#define CSR_IE 0x304
#define CSR_TVEC 0x305
#define CSR_SCRATCH 0x340
#define CSR_EPC 0x341
#define CSR_CAUSE 0x342
#define CSR_TVAL 0x343
#define CSR_IP 0x344
#define CSR_SATP 0x180
#define CSR_READ(n) ({ uint64 v_; asm volatile ("csrrs %0, r0, " #n : "=r" (v_)); v_; })
#define CSR_WRITE(n, x) asm volatile ("csrrw r0, %0, " #n : : "r" ((uint64) (x)))
static inline uint64 r_sstatus (void) { return CSR_READ (0x300); }
static inline void w_sstatus (uint64 x) { CSR_WRITE (0x300, x); }
static inline uint64 r_sie (void) { return CSR_READ (0x304); }
static inline void w_sie (uint64 x) { CSR_WRITE (0x304, x); }
static inline void w_stvec (uint64 x) { CSR_WRITE (0x305, x); }
static inline uint64 r_stvec (void) { return CSR_READ (0x305); }
static inline void w_sscratch (uint64 x) { CSR_WRITE (0x340, x); }
static inline uint64 r_sepc (void) { return CSR_READ (0x341); }
static inline void w_sepc (uint64 x) { CSR_WRITE (0x341, x); }
static inline uint64 r_scause (void) { return CSR_READ (0x342); }
static inline uint64 r_stval (void) { return CSR_READ (0x343); }
static inline uint64 r_sip (void) { return CSR_READ (0x344); }
static inline void w_sip (uint64 x) { CSR_WRITE (0x344, x); }
static inline uint64 r_satp (void) { return CSR_READ (0x180); }
static inline void w_satp (uint64 x) { CSR_WRITE (0x180, x); }
static inline uint64 r_tp (void) { return 0; }            /* one hart */
static inline uint64 r_time (void) { return *(volatile uint64 *) 0x0200BFF8UL; }
static inline void sfence_vma (void) { asm volatile ("sfence"); }
#define SSTATUS_SPP (3UL << 11)                            /* MPP */
#define SSTATUS_SPIE (1UL << 7)                            /* MPIE */
#define SSTATUS_SIE (1UL << 3)                             /* MIE */
#define SIE_STIE (1UL << 7)
static inline void intr_on (void) { w_sstatus (r_sstatus () | SSTATUS_SIE); }
static inline void intr_off (void) { w_sstatus (r_sstatus () & ~SSTATUS_SIE); }
static inline int intr_get (void) { return (r_sstatus () & SSTATUS_SIE) != 0; }
typedef uint64 pte_t;
typedef uint64 *pagetable_t;
#endif
#define PGSIZE 4096
#define PGSHIFT 12
#define PGROUNDUP(sz) (((sz) + PGSIZE - 1) & ~(PGSIZE - 1))
#define PGROUNDDOWN(a) (((a)) & ~(PGSIZE - 1))
#define PTE_V (1L << 0)
#define PTE_R (1L << 1)
#define PTE_W (1L << 2)
#define PTE_X (1L << 3)
#define PTE_U (1L << 4)
#define PA2PTE(pa) ((((uint64) pa) >> 12) << 10)
#define PTE2PA(pte) (((pte) >> 10) << 12)
#define PTE_FLAGS(pte) ((pte) & 0x3FF)
#define PXMASK 0x1FF
#define PXSHIFT(level) (PGSHIFT + (9 * (level)))
#define PX(level, va) ((((uint64) (va)) >> PXSHIFT (level)) & PXMASK)
#define MAXVA (1L << (9 + 9 + 9 + 12 - 1))
#define SATP_SV39 (8L << 60)
#define MAKE_SATP(pagetable) (SATP_SV39 | (((uint64) pagetable) >> 12))
#endif
