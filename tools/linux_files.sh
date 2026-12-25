#!/bin/bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
#
# What this file is: the compile check, to assembly only, of every C file of arch/<m>/kernel and arch/<m>/mm in the
# tree prepared by tools/linux_prepare.sh, with the host compiler; nothing is assembled, linked or run. It prints the
# number of errors and warnings of each file and the first N lines of them.
#
# Changed in phase 5 (E19): the tree and the output folder are derived from this script's place and the lane, as in
# tools/linux_prepare.sh, which must have run first; before, they were absolute paths of the earlier container.
# Usage: tools/linux_files.sh [N lines, default 6] [machine, default bwm]   (REPSYNTH_LINT overrides .cache/lint)
# Traces: MRD PRC-06 | Design: DES-PRC-STATIC-014, DES-PRC-STATIC-113
# Tested by: tests/tools/test_upstream.py::test_scripts_read_pins
N=${1:-6}; M=${2:-bwm}
R="$(cd "$(dirname "$0")/.." && pwd)"
T=$(cd "$R" && python3 -I - "$M" <<'PY'
import sys
sys.path.insert(0, "lanes")
import wmlinux
print(wmlinux.W / sys.argv[1] / "linux")
PY
)
O="${REPSYNTH_LINT:-$R/.cache/lint}/linux-$M"
[ -f "$O/.config" ] || { echo "run tools/linux_prepare.sh first (no $O/.config)"; exit 1; }
cd "$T" || exit 1
for f in $(cd "arch/$M" && ls kernel/*.c mm/*.c); do
  t=arch/$M/${f%.c}.s
  out=$(timeout 300 make -s ARCH="$M" O="$O" CROSS_COMPILE= "$t" 2>&1 | grep -E "error|warning:" | sed "s#$T/##g")
  n=$(echo "$out" | grep -c "error"); w=$(echo "$out" | grep -c "warning:")
  echo "=== $f: $n errors, $w warnings"
  echo "$out" | head -"$N" | cut -c1-210
done
