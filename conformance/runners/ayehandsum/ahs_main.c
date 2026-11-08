/* © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Runner for a generated AyeHandSum codec (P2.2): reads one hexadecimal digest per line on standard input and
 * writes "<encoding>\t<decoding of that encoding>" per line. Built natively and for WebAssembly (wasm32-wasi)
 * with -DALPHA=<alphabet> -DALPHA_H='"<alphabet>.h"'. */
#include <stdio.h>
#include <string.h>
#include ALPHA_H
#define CAT2(a, b) a##b
#define CAT(a, b) CAT2(a, b)
#define ENC CAT(CAT(ahs_, ALPHA), _encode)
#define DEC CAT(CAT(ahs_, ALPHA), _decode)

static char line[4096], enc[1 << 16], dec[4096];

int main(void)
{
  int rc = 0;
  while (fgets(line, sizeof line, stdin)) {
    line[strcspn(line, "\r\n")] = 0;
    if (!*line) continue;
    if (ENC(line, enc, sizeof enc) < 0 || DEC(enc, dec, sizeof dec) < 0) { printf("ERROR\t%s\n", line); rc = 1; continue; }
    printf("%s\t%s\n", enc, dec);
  }
  return rc;
}
