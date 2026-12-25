<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# The 9-grid model as APCISR defines it (P6.1, SCR-01)

Read from hindawiai/chintamani (APCISR/) at commit `not established`, read only.

## What is read

- A rendition is three rows of text, urdha (above), madhya (the line) and nimna (below), and a cursor (`cisr`).
- Each chart entry (`grid9`) has a Romenagri key, an ACII byte string, a purna flag and nine cells: three rows
  (offsets `_urdha` 0, `_madhya` 3, `_nimna` 6) by three columns (`_matrik` 0, `_lipik` 1, `_purak` 2).
- Lookup takes the first entry whose ACII prefixes the input (chart order matters).
- Cell values are glyph numbers in a 256-glyph console font; `cisr2asc.h` maps each row's values to font codes.
- Dynamic rules in acii2csr.c rewrite cells for ISCII sequences (half forms, reph, nukta); they are code, not data.

## What is not assumed

No canonical form of a rendition, no meaning for cells beyond what the code does with them, and no rule for
scripts APCISR does not cover. Candidate tables for other scripts (P6.3) use only the cells and value ranges read here.

## Evidence (lines that define the grid)

| File | Line | Text |
|---|---:|---|
| APCISR/apcisr.h | 50 | `static int _urdha = 0;` |
| APCISR/apcisr.h | 51 | `static int _madhya = 3;` |
| APCISR/apcisr.h | 52 | `static int _nimna = 6;` |
| APCISR/apcisr.h | 54 | `static int _matrik = 0;` |
| APCISR/apcisr.h | 55 | `static int _lipik = 1;` |
| APCISR/apcisr.h | 56 | `static int _purak = 2;` |
| APCISR/apcisr.h | 63 | `int curpos;` |
| APCISR/apcisr.h | 70 | `int purna;` |
| APCISR/apcisr.h | 72 | `} grid9;` |
| APCISR/apcisr.h | 74 | `static grid9 apcisr_chrt[APCISR_LEN] = {` |
| APCISR/acii2csr.c | 98 | `ISCII after adjusting initial 'ref', curpos is a cursor into actmp` |
| APCISR/acii2csr.c | 101 | `int l_aci = 0, curpos = 0;` |
| APCISR/acii2csr.c | 111 | `Variable flag tells whether apcisr_chart entry has been found, purna` |
| APCISR/acii2csr.c | 112 | `gives the purna status, varna_purna tells whether last symbol completed` |
| APCISR/acii2csr.c | 116 | `last symbol was not found, lasttok is the previous index into apcisr_chrt,` |
| APCISR/acii2csr.c | 119 | `int flag = 0, purna = 2, varna_purna = 1, prev_hal = 0, prev_ra_hal = 0,` |
| APCISR/acii2csr.c | 122 | `/* House-keeping variable used for loops and indexing into apcisr_chrt */` |
| APCISR/acii2csr.c | 171 | `/* Look-up next ISCII symbol in apcisr_chrt (speed bottleneck) */` |
| APCISR/acii2csr.c | 181 | `if (strstr (aci, apcisr_chrt[i].acii) == (char *) aci)` |
| APCISR/acii2csr.c | 189 | `Variable varna_purna gives purna status of previous ISCII char.` |
| APCISR/acii2csr.c | 190 | `A non-zero varna_purna leads to a new matrik; i.e. varna is complete` |
| APCISR/acii2csr.c | 192 | `if (purna)` |
| APCISR/acii2csr.c | 194 | `varna_purna = purna;` |
| APCISR/acii2csr.c | 197 | `/* Purna value is retrived from apcisr_chart */` |
| APCISR/acii2csr.c | 198 | `purna = apcisr_chrt[i].purna;` |
| APCISR/acii2csr.c | 204 | `if (i == lasttok && purna == 0)` |
| APCISR/acii2csr.c | 209 | `/* Set lasttok equal to the index in apcisr_chrt */` |
| APCISR/acii2csr.c | 216 | `aci += strlen (apcisr_chrt[i].acii);` |
| APCISR/acii2csr.c | 219 | `curpos += strlen (apcisr_chrt[i].acii);` |
| APCISR/acii2csr.c | 266 | `curpos++;` |
| APCISR/acii2csr.c | 269 | `A non-ISCII by definition cannot be a purna as it does not` |
| APCISR/acii2csr.c | 270 | `generate a new cisr, hence, we set purna equal to 0` |
| APCISR/acii2csr.c | 272 | `purna = 0;` |
| APCISR/acii2csr.c | 279 | `if (curpos >= cpos && fpos < 0)` |
| APCISR/acii2csr.c | 288 | `varna_purna = 1;` |
| APCISR/acii2csr.c | 311 | `if ((purna % 2) == 1)` |
| APCISR/acii2csr.c | 312 | `/* If the current character has an even purna status... */` |
| APCISR/acii2csr.c | 318 | `/* If the current character has an odd purna status... */` |
| APCISR/acii2csr.c | 324 | `else if (purna && prev_hal == 0)` |
| APCISR/acii2csr.c | 325 | `/* Under non-'hal' conditions; i.e. the trivial purna method */` |
| APCISR/acii2csr.c | 341 | `else if (purna && prev_hal == 1)` |
| APCISR/acii2csr.c | 342 | `/* If current is purna but after a hal then... */` |
| APCISR/acii2csr.c | 350 | `if (varna_purna > 1)` |
| APCISR/acii2csr.c | 351 | `/* If the last character had a purna of 1 then... */` |
| APCISR/acii2csr.c | 390 | `if (curpos >= cpos && fpos < 0)` |
| APCISR/acii2csr.c | 412 | `if (strcmp (apcisr_chrt[i].acii, "èÏ") == 0 && varna_purna == 1)` |
| APCISR/acii2csr.c | 427 | `if (strcmp (apcisr_chrt[i].acii, "Ý") == 0` |
| APCISR/acii2csr.c | 428 | `&& (varna_purna % 2) == 1)` |
| APCISR/acii2csr.c | 443 | `if (strcmp (apcisr_chrt[i].acii, "£") == 0 && varna_purna == 1` |
| APCISR/acii2csr.c | 462 | `if (strcmp (apcisr_chrt[i].acii, "¡") == 0 && varna_purna == 1` |
| APCISR/acii2csr.c | 477 | `if (strcmp (apcisr_chrt[i].acii, "¢") == 0 && varna_purna == 1` |
| APCISR/acii2csr.c | 492 | `if (strcmp (apcisr_chrt[i].acii, "Þ") == 0` |
| APCISR/acii2csr.c | 493 | `&& (varna_purna % 2) == 1)` |
| APCISR/acii2csr.c | 507 | `if (strcmp (apcisr_chrt[i].acii, "Ïè") == 0 && aci[0] > 127)` |
| APCISR/acii2csr.c | 521 | `if (strcmp (apcisr_chrt[i].acii, "Øè") == 0 && aci[0] > 127)` |
| APCISR/acii2csr.c | 537 | `if (strcmp (apcisr_chrt[i].acii, "è") == 0)` |
| APCISR/acii2csr.c | 543 | `if ((varna_purna % 2) == 1)` |
| APCISR/acii2csr.c | 563 | `if (strcmp (apcisr_chrt[i].acii, "Û") == 0 && (matrik != lipik - 1))` |
| APCISR/acii2csr.c | 587 | `apcisr_chrt[i].grid[_urdha + _matrik];` |
| APCISR/acii2csr.c | 589 | `apcisr_chrt[i].grid[_madhya + _matrik];` |
| APCISR/acii2csr.c | 591 | `apcisr_chrt[i].grid[_nimna + _matrik];` |
| APCISR/acii2csr.c | 595 | `apcisr_chrt[i].grid[_urdha + _lipik];` |
| APCISR/acii2csr.c | 597 | `apcisr_chrt[i].grid[_madhya + _lipik];` |
| APCISR/acii2csr.c | 599 | `apcisr_chrt[i].grid[_nimna + _lipik];` |
| APCISR/acii2csr.c | 603 | `apcisr_chrt[i].grid[_urdha + _purak];` |
| APCISR/acii2csr.c | 605 | `apcisr_chrt[i].grid[_madhya + _purak];` |
| APCISR/acii2csr.c | 607 | `apcisr_chrt[i].grid[_nimna + _purak];` |
| APCISR/acii2csr.c | 634 | `/* Set curpos at (pos - check) at fpos. Add one as base is 1. */` |
| APCISR/acii2csr.c | 637 | `retval.curpos = pos - check + 1;` |
| APCISR/acii2csr.c | 678 | `retval.madhya[pos - check] = cisr_madhya[madhya[pos]][1];` |
| APCISR/acii2csr.c | 679 | `retval.urdha[pos - check] = cisr_urdha[urdha[pos]][1];` |
| APCISR/acii2csr.c | 682 | `retval.nimna[pos - check] = cisr_nimna[nimna[pos]][1];` |
| APCISR/acii2csr.c | 686 | `retval.nimna[pos - check] = cisr_nimna[nimna[pos] - 128][1];` |
| APCISR/acii2csr.c | 697 | `if (retval.curpos < 1)` |
| APCISR/acii2csr.c | 700 | `retval.curpos = 1;` |
| APCISR/acii2csr.c | 702 | `else if (retval.curpos > pos - check)` |
| APCISR/acii2csr.c | 705 | `retval.curpos = pos - check;` |
| APCISR/acii2csr.c | 721 | `cisr_trim (cisr dvn)` |
| APCISR/acii2csr.c | 736 | `cisr_printf_con (cisr dvn)` |
| APCISR/acii2csr.c | 763 | `cisr_printf (int x, int y, cisr dvn)` |

## Confirmation

State: needs the author's confirmation before P6.3's tables are adopted (they stay candidates until then).
