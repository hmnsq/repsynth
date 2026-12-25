#!/usr/bin/env bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
# Traces: MRD REL-01 | Design: DES-REL-007
# Tested by: tests/test_install.py
# repsynth-indic entry point. Commands: boot, check, tests, wordmachine, export, shell, help.
set -uo pipefail
cd /opt/repsynth
K=.cache/linux-build/arch/riscv/boot/Image
I=.cache/text_e2e/initramfs.cpio.gz
case "${1:-help}" in
  boot)   # interactive: RISC-V Linux to a login with the encoding's locale (user root, no password; Ctrl-A X quits)
    exec qemu-system-riscv64 -M virt -m 256M -nographic -kernel "$K" -initrd "$I" -append "console=ttyS0 rdinit=/init" ;;
  check)  # automatic: boot, log in, round-trip "ABBA abba" through the encoding, compare bytes, power off
    exec python3 lanes/text_e2e.py --step boot ;;
  tests)  # the unit tests of the components released to be tested (no long builds)
    exec python3 -m unittest discover -s tests -p 'test_*.py' -v ;;
  wordmachine)  # build QEMU for the word machines with the RC2 overlay, then the xv6 bring-up (long)
    REPSYNTH_PRIV=1 python3 -m repsynth isb qemu && exec python3 lanes/wmos.py bwm ;;
  export) # copy the boot files to /out (mount a folder there) for a GitHub release; the Colab notebook downloads them
    mkdir -p /out && cp "$K" /out/Image && cp "$I" /out/initramfs.cpio.gz && (cd /out && sha256sum Image initramfs.cpio.gz > SHA256SUMS) && ls -l /out ;;
  shell)  exec bash ;;
  *) sed -n '3,4p' "$0"; echo "boot | check | tests | wordmachine | export | shell" ;;
esac
