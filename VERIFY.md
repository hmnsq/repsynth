<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# How to verify by hand

Unzip, then from inside `repsynth/` (Python 3.10+, gcc, clang, node; the Tier A steps need the RISC-V tools and QEMU):

    pip install -e .            # or: pipx install .   (then `repsynth` instead of `python3 -m repsynth`)
    python3 -m repsynth --version

| What | Command | Pass looks like |
|---|---|---|
| Specifications validate | `python3 -m repsynth spec check spec/reps/numeric/*.yaml` | `VALID` for each |
| Planted defects refused (P1.1, P2.5) | `python3 -m repsynth selftest --lane spec` then `--lane software` | `planted N, caught N` |
| Software conformance, 4 runners (P2.3) | `python3 -m repsynth conform --lane software` | `46 cells, 0 runner failures` |
| Reference vs oracle (P1.3, P1.4) | `python3 -m repsynth.acceptance P1.3 P1.4` | exit 0, `disagreements=0` |
| Dependency graph builds (P3.2) | `python3 -m repsynth gen` twice | second run: `no work to do` |
| Exact regeneration D2 (c),(d) | `D=$(mktemp -d) && git clone . "$D" && cd "$D" && python3 -m repsynth gen && python3 -m repsynth impact d --confirm` | `equal=True restored=True` |
| All unit tests | `python3 -m pytest -q tests/` | all pass (site and install tests need node and Playwright) |
| Application measurement (P8.1) | `python3 -m repsynth apps` | table with binary, ternary base and ternary ext, all Level 3 verified |
| Release gate | `ops/verify.sh` | every essential line `PASS` |
| One whole iteration | `ops/run.sh --iteration I3 --native` | per-step time, memory and disk; RESUME.md regenerated |
| Status page | open `docs/index.html` in a browser (no server needed) | Status, Numbers (live WebAssembly, "8 of 8 agree"), Instructions |

Every run writes `records/<time>_<packet>_<step>.json`; `RESUME.md` and `docs/` regenerate with `python3 -m repsynth report`.
Seed and mint: unzip a `seed_*.zip`, then `./zseed.sh` (validate), `./zseed.sh --push`, `./zseed.sh --publish`.
