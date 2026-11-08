#!/bin/bash
# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
cd /home/user/build/repsynth/.cache/linux-src
for f in $(cd arch/bwm && ls kernel/*.c mm/*.c); do
  t=arch/bwm/${f%.c}.s
  out=$(timeout 300 make -s ARCH=bwm O=../lint/linux-bwm CROSS_COMPILE= $t 2>&1 | grep -E "error|warning:" | sed 's#/home/user/build/repsynth/.cache/linux-src/##g')
  n=$(echo "$out" | grep -c "error"); w=$(echo "$out" | grep -c "warning:")
  echo "=== $f: $n errors, $w warnings"
  echo "$out" | head -${1:-6} | cut -c1-210
done
