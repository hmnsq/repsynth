#!/bin/bash
# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
cd /home/user/build/repsynth && python3 .cache/lint/linux_arch_write.py && cd .cache/linux-src && make -s ARCH=bwm O=../lint/linux-bwm olddefconfig >/dev/null 2>&1
timeout 900 make -s ARCH=bwm O=../lint/linux-bwm CROSS_COMPILE= prepare 2>&1 | grep -E "error|redundant|undefined|\*\*\*" | grep -v "^make" | sed 's#/home/user/build/repsynth/.cache/linux-src/##g' | head -${1:-20}
