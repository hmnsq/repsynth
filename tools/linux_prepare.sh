#!/bin/bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
#
# What this file is: the preparation of the Linux port for its static checks: the lane's copy of the pinned Linux
# 6.14.0 with arch/<m>/ written by its one producer (tools/linux_arch_write.py), configured with the port's defconfig
# and taken through `make prepare` (generated headers, asm-offsets) with the host compiler, out of tree in the lint
# folder. It prints the errors and the Kconfig complaints (redundant or undefined symbols), at most N lines.
#
# Changed in phase 5 (DES-PRC-STATIC-113, E19): the tree is the lane's copy of the pinned Linux, not a clone written
# in place; `defconfig` replaces `olddefconfig`, which, with no .config in the output folder, may read the host's own
# kernel configuration from /boot; every path is derived from this script's place.
#
# What must not go in it: any write into the pinned tree; any absolute path of one machine.
# Usage: tools/linux_prepare.sh [N lines, default 20] [machine, default bwm]   (REPSYNTH_LINT overrides .cache/lint)
# Traces: MRD PRC-06 | Design: DES-PRC-STATIC-013, DES-PRC-STATIC-113
# Tested by: tests/tools/test_upstream.py::test_scripts_read_pins
N=${1:-20}; M=${2:-bwm}
R="$(cd "$(dirname "$0")/.." && pwd)"
T=$(python3 -I "$R/tools/linux_arch_write.py" "$M" | tail -1) || { echo "the Linux tree could not be written"; exit 1; }
[ -f "$T/Makefile" ] || { echo "no Linux tree at '$T'"; exit 1; }
O="${REPSYNTH_LINT:-$R/.cache/lint}/linux-$M"
mkdir -p "$O"
cd "$T" && make -s ARCH="$M" O="$O" defconfig > /dev/null 2>&1
timeout 900 make -s ARCH="$M" O="$O" CROSS_COMPILE= prepare 2>&1 | grep -E "error|redundant|undefined|\*\*\*" | grep -v "^make" | sed "s#$T/##g" | head -"$N"
