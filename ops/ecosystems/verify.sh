#!/usr/bin/env bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
# Heavy upstream builds and boots are deliberately local per from_ac/Q-030.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
PYTHONPATH="$ROOT" python3 - <<'PY'
from repsynth.ecosystems import catalogue_summary, load_catalog
print("RepSynth ecosystem catalogue:", catalogue_summary(load_catalog()))
PY
PYTHONPATH="$ROOT" python3 -m pytest -q tests/ecosystems
