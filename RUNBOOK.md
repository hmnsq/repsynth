<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Release Runbook for RepSynth 0.4.0rc1

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
SPDX-License-Identifier: CC-BY-SA-4.0

Evidence Level: Level 5 (deterministic offline verification procedure).
Rulings: `BP-OTS` (no OpenTimestamps stamping in this build), `BP-SEED` (seeding and minting are owner acts on the owner's laptop using `zops 1.2.1` `seed_TEMPLATE.sh`), `BP-PAYLOAD` (`PAYLOAD_CHECK.sh`), and 2026-11-27 ratified owner rulings `1B` (`R-SPEC-1` + `R-SPEC-3`, strict no-flattening rule, Gate 2 `47/47` VALID), `2B` (11 guest-boot/cross-toolchain skeletons kept live in `pytest tests/`, Gate 4 `FAIL`), `3B` (`selftest-xsc` `quantum` deferred under `QNT-01` with zero `numpy`/`scipy` substitution, Gate 6 `40/40` active + `1` ruled-deferred), and `4A` (Frama-C WP `CH-10` ACSL Amendments 1 to 3 signed off under D10, `29/33` modular / `30/33` with `-inline-calls`, 3 recursive `eval_word` clauses open for `0.5.0`).
Licence Notice: See `NOTICE.md` verbatim (`Software: GPL-3.0-only. Documents: CC-BY-SA-4.0. Schemas and data: CC-BY-SA-4.0 (master contract clause 2). Files generated for compilation into QEMU or Linux carry GPL-2.0-or-later; into binutils or GCC, GPL-3.0-or-later (GEN-04). Generated hardware descriptions: CERN-OHL-S-2.0 as a working decision (RD6), confirmed at release.`).

## 1. Fetch Release Package from Google Drive (`release_out_r5/`)

Download the `release_out_r5/` folder for `v0.4.0rc1-r5` from Google Drive into a clean working directory on your laptop:

```bash
mkdir -p ~/repsynth-0.4.0rc1-r5-verify && cd ~/repsynth-0.4.0rc1-r5-verify
# Place all downloaded files from Drive (RELEASE.sha256, repsynth-0.4.0rc1-r5.bundle.part*,
# CLAIMS.md, KNOWN-ISSUES.md, PROVENANCE.md, sbom.json, REPRO.sha256, RUNBOOK.md, NOTICE.md,
# PAYLOAD_CHECK.sh, CHALLENGES.md, P3_AMENDMENTS.md, verify_r5.log, full_pytest_r5.log)
# into this directory.
```

## 2. Verify `RELEASE.sha256` and Reassemble Split Bundle

```bash
# Verify every downloaded release file against RELEASE.sha256 (100% N/N read-back)
sha256sum -c RELEASE.sha256

# Reassemble split bundle parts (<= 4.5 MiB each: repsynth-0.4.0rc1-r5.bundle.part*)
if ls repsynth-0.4.0rc1-r5.bundle.part* >/dev/null 2>&1; then
  cat repsynth-0.4.0rc1-r5.bundle.part* > repsynth-0.4.0rc1-r5.bundle
fi

# Verify bundle integrity and clone repository
git clone repsynth-0.4.0rc1-r5.bundle repsynth
cd repsynth
git bundle verify ../repsynth-0.4.0rc1-r5.bundle
git checkout v0.4.0rc1-r5
git rev-parse HEAD
git rev-parse 'HEAD^{tree}'
```

Confirm the printed commit SHA and tree hash match the header lines recorded in `RELEASE.sha256`.

## 3. Runner Environment: Persistent `deps_installed/` and Executable `TMPDIR`

Never place rebuilt offline toolchains (QEMU 10.2.1 `bwm`/`twm` and radix emulators, `qemu-riscv64` RV64 shim, or `bwm-elf-*` binutils) under ephemeral `/var/tmp/`. Stage all persistent toolchains under `<HOME>/release-0.4.0rc1/deps_installed/` and source `<HOME>/release-0.4.0rc1/env_all_deps.sh`.

Because `/tmp` may be mounted `noexec` on container runners (breaking compiled Verilator/GCC test harnesses with `PermissionError: [Errno 13]`), always export an executable `TMPDIR` before running `pytest`, `ops/verify.sh`, or `ops/provenance.sh`:

```bash
source <HOME>/release-0.4.0rc1/env_all_deps.sh
export PATH="<HOME>/rs311/bin:$PATH"
export TMPDIR=<HOME>/release-0.4.0rc1/build_scratch/tmp
mkdir -p "$TMPDIR"
```

## 4. Run Offline Verification (`ops/verify.sh`, `PAYLOAD_CHECK.sh`, `ops/provenance.sh`, Why3)

```bash
# 1. Run payload contract check plus negative-control self-test on a clean (.pyc-free) clone
bash PAYLOAD_CHECK.sh --selftest

# 2. Run repository verification gate
bash ops/verify.sh || true
# Note: under 2026-11-27 owner rulings 1B, 2B, 3B, and 4A, ops/verify.sh advances
# from 7 PASS / 3 FAIL to 9 PASS / 1 FAIL: Gate 2 passes 47/47 VALID (Ruling 1B),
# Gate 6 passes 40/40 active mutants + 1 ruled-deferred quantum under QNT-01 (Ruling 3B),
# and ONLY Gate 4 (own tests) remains FAIL due to the 11 live Phase-4 guest-boot /
# cross-toolchain skeletons retained per Ruling 2B (see KNOWN-ISSUES.md KI-06, KI-13).

# 3. Run offline provenance and unseen-radix reproducibility chain
bash ops/provenance.sh --out ./provenance-run-laptop.json

# 4. Compare deterministic double-regeneration and unseen-radix hashes against REPRO.sha256
cat ../REPRO.sha256
python3 - << 'PYEOF'
import json
d = json.load(open("provenance-run-laptop.json", encoding="utf-8"))
print("double_regen_equal:", d["double_regen_equal"])
print("double_regen_combined_sha256:", d["double_regen_combined_sha256"])
for u in d["unseen_radices"]:
    print(u["name"], "c_wordlib_sha256:", u["c_wordlib_sha256"], "rtl_sha256:", u["rtl_sha256"], "planted_fault_caught:", u["planted_fault_caught"])
PYEOF

# 5. Re-verify Why3 1.6.0 proof suite (492/492 Valid on Z3 5.3.3 and CVC5 1.4.0)
# Note: n6_normalisation.mlw requires -t 30 on Z3 5.3.3 (one subgoal takes 7.07 s vs the 5 s default).
for f in limb_packing.mlw n6_normalisation.mlw radix_arithmetic.mlw; do
  why3 prove -C <HOME>/proof_sprint/B2_why3_smt/why3.conf -a split_all_full -t 30 -P z3 "<HOME>/release-0.4.0rc1/proofs_work/why3/$f"
  why3 prove -C <HOME>/proof_sprint/B2_why3_smt/why3.conf -a split_all_full -t 30 -P cvc5 "<HOME>/release-0.4.0rc1/proofs_work/why3/$f"
done
```

Every `double_regen_combined_sha256`, `c_wordlib_sha256`, and `rtl_sha256` must match `REPRO.sha256` byte-for-byte.

## 5. Owner Seeding and Minting (Owner Laptop Only)

Per `BP-SEED` and `BP-OTS`:

1. No OpenTimestamps (`ots`) stamping is performed in this build.
2. Review `NOTICE.md`, `CLAIMS.md`, `KNOWN-ISSUES.md`, `CHALLENGES.md`, `P3_AMENDMENTS.md`, and `evidence/b1_containment_rulings/RULINGS_INDEX_EXTENDED.md` (the 10 Why3 `theorem -> lemma` declarations were signed off by the owner on 2026-11-26 under Ruling D10; Rulings `1B`, `2B`, `3B`, and `4A` including ACSL Amendments 1 to 3 under D10 were ratified on 2026-11-27; review the 1 remaining owner-decision item in `KNOWN-ISSUES.md` on formal proof repository inclusion and standing governance questions).
3. Push `release/0.4.0rc1` and tag `v0.4.0rc1-r5` (or `v0.4.0rc1` once mintable) from your laptop to your canonical remote. Note: annotated tags created on the offline runner are unsigned (`git tag -v` reports no signature because owner signing keys are absent from the runner); if a cryptographically signed tag is desired, re-tag locally with `git tag -s -f v0.4.0rc1-r5` before pushing.
4. Seed and mint the Zenodo deposit using your own `zops 1.2.1` `seed_TEMPLATE.sh` with `misty.json` and `CITATION.cff` (do not use `ayedrive/zseed.sh`).
