#!/bin/bash
# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
# GCC 14.2 configured for one triple; machine-description generators; the port and generated files compiled to scratch objects.
T="$1"; M="${T%%-*}"
D="/home/user/build/repsynth/.cache/lint/gcc/build-$T"
[ -e "$D" ] && { echo "$D exists; not reusing it"; exit 1; }
mkdir -p "$D" && cd "$D" || exit 1
../src/configure --target=$T --prefix=/nonexistent --enable-languages=c --without-headers --with-newlib --disable-shared --disable-threads \
  --disable-libssp --disable-nls --disable-multilib --disable-lto --disable-bootstrap --with-insnemit-partitions=1 > configure.log 2>&1 || { echo "configure failed"; tail -5 configure.log; exit 1; }
make -j4 configure-gcc all-build-libiberty all-build-libcpp all-build-fixincludes > prep.log 2>&1 || { echo "prep failed"; tail -5 prep.log; exit 1; }
cd gcc && mkdir -p d rust
make -k -j4 $M.o insn-emit-1.o insn-output.o insn-recog.o insn-extract.o insn-opinit.o insn-attrtab.o insn-peep.o > typecheck.log 2>&1
echo "make exit $?"
grep -E "error:|warning:|$M\.md:[0-9]+" typecheck.log | sed 's#.*/gcc/config/#config/#; s#^\.\./\.\./src/gcc/##' | sort | uniq -c | sort -rn | head -30 | cut -c1-240
ls $M.o insn-emit-1.o insn-output.o insn-recog.o 2>&1 | tr '\n' ' '; echo
