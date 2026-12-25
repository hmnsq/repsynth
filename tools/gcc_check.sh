#!/bin/bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
#
# What this file is: the check of the GCC port of one word machine against the pinned GCC 14.2.0: the tree prepared
# by the toolchain lane (the port applied, config.gcc, libgcc/config.host and config.sub taught the machine) is
# configured for the triple in a fresh lint folder, the machine-description generators are built, and the port and the
# generated insn-*.c files are compiled to scratch objects, which are never linked or run.
#
# What must not go in it: a second way of preparing the GCC tree (the lane's prepare_gcc_tree is the one, DES-LANE-
# TOOLS-103), and any absolute path of one machine (E19).
#
# Why this resolution: the check and the build share the prepared tree, so a port that passes here is the port the
# testers build (DES-PRC-STATIC-113); the configure options are those of the carried check (DES-PRC-STATIC-012).
# Usage: tools/gcc_check.sh <triple>     e.g. bwm-elf or bwm-linux-gnu  (REPSYNTH_LINT overrides .cache/lint)
# Traces: MRD PRC-06 | Design: DES-PRC-STATIC-012, DES-PRC-STATIC-113
# Tested by: tests/tools/test_upstream.py::test_scripts_read_pins
T="${1:?usage: tools/gcc_check.sh <machine>-elf | <machine>-linux-gnu}"; M="${T%%-*}"; TR="${T#*-}"
R="$(cd "$(dirname "$0")/.." && pwd)"
SRC=$(cd "$R" && python3 -I - "$M" "$TR" <<'PY' | tail -1
import sys
sys.path.insert(0, "lanes")
import wmtools
print(wmtools.prepare_gcc_tree(sys.argv[1], sys.argv[2]).tree)
PY
) || { echo "the prepared GCC tree could not be had"; exit 1; }
[ -x "$SRC/configure" ] || { echo "no prepared GCC tree for $T (got '$SRC')"; exit 1; }
D="${REPSYNTH_LINT:-$R/.cache/lint}/gcc/build-$T"
[ -e "$D" ] && { echo "$D exists; not reusing it"; exit 1; }
mkdir -p "$D" && cd "$D" || exit 1
"$SRC/configure" --target="$T" --prefix=/nonexistent --enable-languages=c --without-headers --with-newlib --disable-shared --disable-threads \
  --disable-libssp --disable-nls --disable-multilib --disable-lto --disable-bootstrap --with-insnemit-partitions=1 > configure.log 2>&1 || { echo "configure failed"; tail -5 configure.log; exit 1; }
make -j4 configure-gcc all-build-libiberty all-build-libcpp all-build-fixincludes > prep.log 2>&1 || { echo "prep failed"; tail -5 prep.log; exit 1; }
cd gcc && mkdir -p d rust
make -k -j4 "$M.o" insn-emit-1.o insn-output.o insn-recog.o insn-extract.o insn-opinit.o insn-attrtab.o insn-peep.o > typecheck.log 2>&1
echo "make exit $?"
grep -E "error:|warning:|$M\.md:[0-9]+" typecheck.log | sed "s#.*/gcc/config/#config/#; s#^$SRC/gcc/##" | sort | uniq -c | sort -rn | head -30 | cut -c1-240
ls "$M.o" insn-emit-1.o insn-output.o insn-recog.o 2>&1 | tr '\n' ' '; echo
