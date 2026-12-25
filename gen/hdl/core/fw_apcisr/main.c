/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
 * SPDX-License-Identifier: GPL-3.0-only
 * RC5: Devanagari through APCISR's own acii2cisr() at firmware level on the PicoRV32 soft core (WP-D1).
 * APCISR's source (hindawiai/chintamani APCISR/acii2csr.c, exported, never edited) is compiled for rv32 with the
 * generated tables of the script lane (gen/script/headers/apcisr_devanagari/apcisr.h) and APCISR's own cisr2asc.h.
 * The firmware renders a fixed ACII sample and writes the three rows (urdha, madhya, nimna) as hexadecimal bytes to
 * the output port, one row per line, in the probe's format, so the result is compared byte for byte with the
 * native probe (lanes/script/apcisr_probe.c). No operating system, no heap use by this file. */
#include "acii2csr.h"

cisr retval;

#define OUT (*(volatile unsigned *) 0x10000000u)
static void putc_port (char c) { OUT = (unsigned) (unsigned char) c; }
static void puts_port (const char *s) { while (*s) putc_port (*s++); }
static void hexrow (const char *s)
{
  static const char hx[] = "0123456789abcdef";
  const unsigned char *p = (const unsigned char *) s;
  if (!*p) { puts_port (" -"); return; }
  putc_port (' ');
  for (; *p; p++) { putc_port (hx[*p >> 4]); putc_port (hx[*p & 15]); }
}

/* the sample: an ACII string supplied at build time (build.py writes sample.h from Romenagri's uni2acii output) */
#include "sample.h"

int main (void)
{
  cisr r = acii2cisr ((unsigned char *) SAMPLE, 1);
  puts_port ("R");
  hexrow (r.urdha);
  hexrow (r.madhya);
  hexrow (r.nimna);
  putc_port ('\n');
  return 0;
}
