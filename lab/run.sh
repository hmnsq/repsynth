#!/usr/bin/env bash
# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
# lab/run.sh <exercise>: change-encoding | add-operation | add-instruction
set -euo pipefail
cd "$(dirname "$0")/.."
ex="${1:-}"
work=".cache/lab/$ex"
rm -rf "$work"; mkdir -p .cache/lab
git clone -q . "$work"
cd "$work"
python3 -m repsynth gen >/dev/null 2>&1 || true
case "$ex" in
  change-encoding) python3 -m repsynth impact d --confirm ;;
  add-operation)   python3 -m repsynth impact c --confirm ;;
  add-instruction)
    # Appends `abs` to balanced_ternary with its reference function (change c), allocates it in the ledger,
    # regenerates the .insn macros, intrinsics and QEMU sources, rebuilds the patched QEMU (about 15 minutes on
    # the reference unit the first time) and runs the vectors with the CPU property on and off (SIGILL).
    python3 - <<'PY'
from pathlib import Path
from repsynth.impact_cases import resolve_change
case = resolve_change("c", Path("."))
for path, old, new in case.edits:
    p = Path(path); t = p.read_text(encoding="utf-8")
    p.write_text(t + new if old is None else t.replace(old, new), encoding="utf-8")
print("appended operation abs to balanced_ternary, with bt_abs32 and bt_abs16")
PY
    python3 -m repsynth gen && python3 -m repsynth vectors --spec balanced_ternary \
      && python3 -m repsynth tiera ledger && python3 -m repsynth gen \
      && python3 -m repsynth tiera qemu && python3 -m repsynth tiera user ;;
  *) echo "usage: lab/run.sh change-encoding|add-operation|add-instruction" >&2; exit 2 ;;
esac
