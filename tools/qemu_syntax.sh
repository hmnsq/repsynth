#!/bin/bash
# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
# Syntax-only check of the generated QEMU target for one word machine against QEMU 10.2.4's real headers.
# Nothing is compiled to an object, linked or run.
set -u
M=$1
R=/home/user/build/repsynth
C=$R/.cache
S=$C/lint/qemu-$M
rm -rf $S && mkdir -p $S
cp -r $R/gen/isb/targets/$M/qemu/. $S/
cp -r $R/gen/isb/targets/$M/qemu-priv/. $S/
mkdir -p $S/target/$M/ref
cp $R/spec/ref/machine_$M/*.[ch] $S/target/$M/ref/ 2>/dev/null
num=$([ $M = bwm ] && echo binary_integer || echo balanced_ternary)
cp $R/spec/ref/$num/*.[ch] $S/target/$M/ref/
sed -e "s/riscv64/$M/g; s/RISCV64/${M^^}/g; s/riscv/$M/g; s/RISCV/${M^^}/g" $C/qemu-build/riscv64-softmmu-config-target.h > $S/$M-softmmu-config-target.h
cp $C/qemu-build/riscv64-softmmu-config-devices.h $S/$M-softmmu-config-devices.h
python3 $C/qemu-derived/scripts/decodetree.py --decode decode_insn -o $S/target/$M/decode-insn.c.inc $S/target/$M/insn.decode || echo "DECODETREE FAILED"
base=$(cat $C/lint/qemu_cmd.txt | sed -e 's/^ccache //' \
  -e "s#-Itarget/riscv#-I$S/target/$M#g" -e "s#-I../qemu-derived/target/riscv#-I$S/target/$M#g" \
  -e "s#riscv64-softmmu-config-target.h#$S/$M-softmmu-config-target.h#" -e "s#riscv64-softmmu-config-devices.h#$S/$M-softmmu-config-devices.h#" \
  -e 's# -MD -MQ [^ ]* -MF [^ ]* -o [^ ]* -c [^ ]*$##')
cd $C/qemu-build
for f in target/$M/cpu.c target/$M/op_helper.c target/$M/csr.c target/$M/translate.c hw/$M/board.c; do
  echo "=== $f"
  eval "$base -I$S/target/$M -fsyntax-only $S/$f" 2>&1 | grep -E "error|warning" | head -30
done
