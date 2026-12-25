<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Provenance for RepSynth 0.4.0rc1

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
SPDX-License-Identifier: CC-BY-SA-4.0

- **Version:** `0.4.0rc1`
- **Generated (UTC):** `2026-11-27T10:16:33Z` (`r5-closure` governance refresh on `work/r5fix-f7-docs-gov`)
- **Evidence Level:** Level 5 (reproducible build and provenance record)
- **Rulings Index (`intake/texts/RULINGS_INDEX.md`) SHA-256:** `d3a7fdd627df07ea17952a1baf7f6fd23090b1932b8db83a0b4b083710f6f6ad`
- **Extended Rulings Index (`evidence/b1_containment_rulings/RULINGS_INDEX_EXTENDED.md`, D1 to D10) SHA-256:** `9ae8aa0739895662169fc1bbccf1a14d52be1473c5b0d2547138cbb94d674510`
- **Base Commit:** `d0c1cfc2df4671bdea1b332892f5cb6fdf27bb66` (tree `b7104be68f15b2b825adf335ad7e26fb18d6d837`)
- **Integrated `r5` HEAD:** `e4dbe440f29b291f50fa378e8f945cc9c77562c7` (tree `aefafb641091a0ebfba1ed6bea1d0c4f7eaf54c0`, 53 commits from base `d0c1cfc`)
- **Tag Status:** Annotated tags on the offline runner (`v0.4.0rc1` at `1dcb5e9`, `v0.4.0rc1-r2` at `88831fb`, `v0.4.0rc1-r3` at `528fbde`, `v0.4.0rc1-r4` at `8c605bc`, and upcoming `v0.4.0rc1-r5`) are unsigned because owner signing keys are absent from the runner; see `RUNBOOK.md` section 4 to re-tag with a cryptographic signature on the owner's laptop if required.
- **Machine-Readable SBOM:** `sbom.json`

## Commit History from Base (`d0c1cfc`, 53 Commits)

| Commit | Tree | Date | Author | Subject |
|---|---|---|---|---|
| `d0c1cfc2df46` | `b7104be68f15` | `2026-11-26 08:29:14 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | base: RepSynth from Neon pack e69a500c + 532bdd9e (Step 2.1) |
| `fb52e31daeef` | `93a011222f28` | `2026-11-26 08:29:38 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | D-043: regenerate reference word libraries and radix QEMU target copies (Step 2.2) |
| `d7495a706878` | `f52e14f04a9e` | `2026-11-26 08:35:10 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | A-01: apply fundamental-fixes-20261126.patch (exact.py carry/limb/byte fixes + 181 tests) |
| `db0f0d421317` | `e6c7670e7752` | `2026-11-26 08:38:30 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Step 3.1: accept ruled ASCII hyphen copyright line in ops/verify.sh |
| `982b05a36522` | `2fa69c96f736` | `2026-11-26 08:38:46 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | A-03/B-08: fix gen_binutils --check (carried+radix), unique bfd/config.bfd anchor, and bwm patch lane test |
| `6961a3996a9d` | `5d79d468534d` | `2026-11-26 08:39:30 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Step 3.2-3.5: set version 0.4.0rc1, licences GPL-3.0-only/CC-BY-SA-4.0, misty.json, LICENSE, remove DOI placeholder |
| `e052064ac270` | `16da60bf932d` | `2026-11-26 08:39:47 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Fix graph_isb.py sys.modules KeyError and test_install.py copyright/licence check |
| `32c33287fd58` | `901d65f46d3a` | `2026-11-26 08:40:05 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Step 3.8: mark open D-006 tests pytest.mark.xfail(strict=True) without weakening assertions |
| `0843eab124d9` | `89d6ba240473` | `2026-11-26 08:43:51 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | B-01: add regression tests killing all 11 in-tree surviving planted faults |
| `7b3906eb8677` | `2126f6878f3f` | `2026-11-26 08:47:21 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | A-01/A-02: SV-2012 gen_radix_rtl.py with wr6o11 borrow, bounded loops, and D1/D-040 native compare + fault port |
| `cdf65b83230c` | `81eba3661723` | `2026-11-26 08:51:39 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | D-036 (D6): out-of-band ALU status in wordlib.py + ISS/QEMU/Python traps + re-baselined radix references |
| `dd90214d4805` | `89d6ba240473` | `2026-11-26 08:56:38 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/b01-b03-meta into release/0.4.0rc1 |
| `f573a9098b9e` | `6982fd9e33ce` | `2026-11-26 08:56:38 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/a03-b08-toolchain into release/0.4.0rc1 |
| `68fd72272f24` | `0ffd66e9bd56` | `2026-11-26 08:56:38 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/a01-exact-wr6o11 into release/0.4.0rc1 |
| `6b656c640299` | `eec943333086` | `2026-11-26 09:04:57 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Regenerate ninja graph, slices, ayehandsum, apcisr header, and radix specs after Cycle 1 merges |
| `2cad86b05efd` | `9f58f50699ef` | `2026-11-26 09:10:09 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | D1: apply RTL core fixes (D-041/D-044/D-045), add --public-flat-rw, and add B-10 lockstep.py |
| `dd3034bd8218` | `57e5d5c33dd1` | `2026-11-26 09:22:21 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Implement Class N6 redundant balanced even-radix normalisation (B-11) |
| `269042086431` | `53c2597fb0ae` | `2026-11-26 09:28:01 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Author 0.4.0rc1 release artefacts (CLAIMS, KNOWN-ISSUES, PROVENANCE, sbom, provenance.sh, REPRO.sha256, PAYLOAD_CHECK.sh, RUNBOOK) |
| `2a2ffbb0dd6d` | `14235f558aa5` | `2026-11-26 09:36:18 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | CLAIMS.md: reference Ruling D7 without literal forbidden PCI ID string |
| `4593707ef638` | `12aa7f8aaff5` | `2026-11-26 09:38:23 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/d1-rtl-lockstep into release/0.4.0rc1 |
| `04851f9662e6` | `e980502b54d0` | `2026-11-26 09:38:23 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/b11-n6-norm into release/0.4.0rc1 |
| `c8bfe31ee625` | `211accea2554` | `2026-11-26 09:39:55 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Regenerate radix reference wordlibs and QEMU copies after B-11 N6 merge |
| `1dcb5e9fc643` | `92576f41172d` | `2026-11-26 09:44:22 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Cycle 3 fold-in: update CLAIMS, KNOWN-ISSUES (N6 COMPLETE), PROVENANCE, sbom, and REPRO.sha256 |
| `3a59cb6bb9aa` | `5a57c0f19283` | `2026-11-26 10:41:02 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Fix-4: release governance docs, anti-bluffing accuracy, D10 Why3 sign-off, and SPDX hygiene |
| `774d6dd0e53a` | `eb4de6798ba7` | `2026-11-26 10:43:56 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Add M01 mutation-kill regression test for gen_radix_rtl._sv_hex (DA4-MIN-02) |
| `8f6bd4f37b89` | `e60327845af3` | `2026-11-26 10:45:56 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Fix-2: harden SV-2012 RTL, binary fast-path shr, SoC -Wall lint, and B-10 lockstep |
| `3f7e47865425` | `81ebdf5a55e9` | `2026-11-26 10:46:57 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Fix-1 (DA2-F01..F04): N6 ISS canonicalisation, D-036 guards, sentinel-free wordlib & QEMU helpers |
| `8ed4bd3738bd` | `81ebdf5a55e9` | `2026-11-26 11:00:21 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/fix-iss-n6-d036 into release/0.4.0rc1 |
| `43481f068d88` | `d265818b94c6` | `2026-11-26 11:00:21 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/fix-rtl-d1-lockstep into release/0.4.0rc1 |
| `4daade60902d` | `eb38eb1717dc` | `2026-11-26 11:00:22 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/fix-qemu-radix-rebuild into release/0.4.0rc1 |
| `8960f10ecd5c` | `26f285096517` | `2026-11-26 11:00:22 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/fix-docs-governance into release/0.4.0rc1 |
| `88831fbe680b` | `15cd9c6b3b3d` | `2026-11-26 11:08:26 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Cycle 4 r2: record Fix-1..Fix-4, deps4 CH-10/CH-12/CH-13 results, and refreshed REPRO.sha256 |
| `dd993974446f` | `3b3c3679939f` | `2026-11-26 12:47:46 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Fix-A (CH-13 + DA-F2 Tier A): fw_apcisr linker/symbols and 6 code/test defects |
| `bbb4b3bd429f` | `4d3a20d8bc6e` | `2026-11-26 12:48:02 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Fix-B: resolve Gates 8 & 10, static_check S6 mkdir, and graph coverage/dependants |
| `1c9315debffe` | `1c9683e34c0d` | `2026-11-26 12:49:57 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | DA-F1 Track 1 spec validation fixes and KNOWN-ISSUES accuracy update |
| `f302a1df0cd3` | `3b3c3679939f` | `2026-11-26 13:04:18 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/r3-ch13-tierA into release/0.4.0rc1 |
| `27ae4e4b433b` | `3c113630a9dd` | `2026-11-26 13:04:18 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/r3-gates8-10-graph into release/0.4.0rc1 |
| `528fbdecbd7d` | `67d9a19d8bfa` | `2026-11-26 13:04:18 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/r3-spec-track1 into release/0.4.0rc1 |
| `6dedb296363a` | `307bfdc42712` | `2026-11-27 00:10:49 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | optfix2: fix xsc analogue notice and add strict auxiliary spec schemas |
| `d76fba87353f` | `3fba31570aa1` | `2026-11-27 00:12:07 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | test_resources: clone into tmp_path_factory and sync before statvfs baseline |
| `3818fd84bfc8` | `6cdd929e7064` | `2026-11-27 00:14:45 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | optfix2(pass2): normalise substrate.logical and strip reference_sources prose |
| `93f7973d4ea5` | `e30a8a0e6591` | `2026-11-27 00:40:36 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | divergence: wrap run record results in {"cases": [...]} per run_record schema |
| `33635ade41cd` | `f8c21ec228a2` | `2026-11-27 00:40:36 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | wmcore: fix non-binary RTL/trace contract, QEMU 10.2.1 wmtrace flags, and image fallback |
| `52ac8517cf53` | `f8c21ec228a2` | `2026-11-27 00:41:48 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/opt-tests-env into release/0.4.0rc1 |
| `8c605bc78799` | `77cd33b22126` | `2026-11-27 00:41:48 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/opt-xsc-spec into release/0.4.0rc1 |
| `e7681e95feba` | `25816aa950a0` | `2026-11-27 03:21:57 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | tests/os: implement 15 Class A OS, rootfs, selfhost, and APT unit tests (W3) |
| `aa92b451556b` | `bff2992639b0` | `2026-11-27 03:22:00 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | test(isb): implement 12 DA-C1 Class A ISB unit tests |
| `4d9d3597bc2c` | `dbd89c5f9add` | `2026-11-27 03:23:46 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | isb(r5-w1): generate wm32l7 32-bit C11 reference wrappers (41/47 specs VALID) and fix D-006 test assertions (11/11 passed) |
| `96aa3cd34506` | `0a8b2677eeef` | `2026-11-27 03:33:21 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | tests/isb: implement 7 Class B RTL and QEMU offline verification tests (W4) |
| `14c063b0ef79` | `dbd89c5f9add` | `2026-11-27 06:00:56 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/r5-wm32l7-d006 (W1: wm32l7 32-bit C11 ref + D-006 fixes) |
| `d080ee571386` | `09fa8eee3aaf` | `2026-11-27 06:00:56 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/r5-classA-isb (W2: 12 Class A ISB unit tests) |
| `cb754101e0b2` | `d65af2fe0c2d` | `2026-11-27 06:00:56 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/r5-classA-os-tools (W3: 15 Class A OS/rootfs/selfhost/APT tests) |
| `e4dbe440f29b` | `aefafb641091` | `2026-11-27 06:00:56 +0000` | Abhishek Choudhary <noreply@ayeai.xyz> | Merge work/r5-classB-rtl-qemu (W4: 7 Class B RTL/QEMU tests) |

## Build and Verification Tool Versions

| Tool | Version |
|---|---|
| `python` | `Python 3.11.15` |
| `gcc` | `gcc (Debian 12.2.0-14+deb12u1) 12.2.0` |
| `clang` | `Ubuntu clang version 14.0.0-1ubuntu1.1` |
| `ninja` | `1.11.1` |
| `verilator` | `Verilator 5.020 2024-01-01 rev (Debian 5.020-1)` |
| `yosys` | `Yosys 0.33 (git sha1 2584903a060)` |
| `iverilog` | `Icarus Verilog version 12.0 (stable)` |
| `ghdl` | `GHDL 4.1.0 (Ubuntu 4.1.0+dfsg-0ubuntu2.1) [Dunoon edition]` |
| `node` | `v22.23.4` |
| `customasm` | `customasm v0.14.2 (x86_64-unknown-linux-musl)` |
| `git` | `git version 2.39.5` |
| `z3` | `Z3 version 5.3.3 - 64 bit` |
| `cvc5` | `cvc5 1.4.0 [git b432cd7 on branch HEAD]` |
| `why3` | `Why3 platform, version 1.6.0` |
| `lean` | `Lean (version 4.19.0, x86_64-unknown-linux-gnu, commit 6caaee842e94, Release)` |
| `frama-c` | `25.0-beta (Manganese) with WP + deps4-20261126 frama-c-wp-num-fix` |
| `sby` | `SymbiYosys (offline-proof-tools-20261124)` |
| `bitwuzla` | `0.9.1` |
| `yices` | `Yices 2.8.0` |
| `picolibc` | `picolibc-rv32i-20261126 (picolibc 1.7.4, Ubuntu 22.04 rv32i/ilp32)` |
| `libfl` | `flex libfl 2.6.4 (Ubuntu 22.04, deps4-20261126)` |
| `pip_wheelhouse_update` | `pip-26.3-py3-none-any.whl (deps4-20261126)` |

## Python Packages (115 installed in `<HOME>/rs311/bin/python`)

Exact live count from `<HOME>/rs311/bin/python -m pip list --format=json` is **115** packages (full list in `sbom.json`). Sourcing `<HOME>/release-0.4.0rc1/env_all_deps.sh` prepends 3 additional offline proof-kit packages via `PYTHONPATH` (`cocotb==1.9.2`, `find_libpython==0.5.1`, and `z3-solver==5.3.3.0`).

Key runtime, verification, and test packages in `<HOME>/rs311/bin/python`:

- `hypothesis==6.155.7`
- `Jinja2==3.1.6`
- `jsonschema==4.23.0`
- `numpy==2.1.3`
- `packaging==24.0`
- `pip==24.2`
- `pytest==9.2.0`
- `PyYAML==6.0.4`
- `setuptools==80.9.0`
- `sympy==1.13.3`
- `wheel==0.45.1`

## Pinned Upstream Sources (`tools/pins.yaml`: 32 pins, 32 plain-http `A6-06` unchanged)

Note (`A6-06`): All 32 `http://` archive URLs in `tools/pins.yaml` remain unchanged in `0.4.0rc1` for offline/container mirror compatibility; every archive is pinned and Level 2 verified by SHA-256. Note: `newlib` is unpacked from Ubuntu's `gcc-14_14.2.0.orig.tar.gz` via `inner: 'gcc-14-14.2.0/newlib-4.4.0.20231231.tar.xz'`, which is why it shares the outer archive URL and SHA-256 with `gcc`.

| Name | Version | SHA-256 | URL |
|---|---|---|---|
| `qemu` | `10.2.1` | `4f495c2a523f78f50cc83327cabf01e7e89c6b9a5d3d6cadd9e78de94b25c416` | `http://archive.ubuntu.com/ubuntu/pool/main/q/qemu/qemu_10.2.1+ds.orig.tar.xz` |
| `linux` | `6.14.0` | `a6dd4538509560777f0f144822d490ed1c3736b915010b4de566ab2d2a7d911e` | `http://archive.ubuntu.com/ubuntu/pool/main/l/linux/linux_6.14.0.orig.tar.gz` |
| `gcc` | `14.2.0` | `768c314c11eeab56ccebb91eb42ec4a41122fa94f0d83400126401942622197b` | `http://archive.ubuntu.com/ubuntu/pool/main/g/gcc-14/gcc-14_14.2.0.orig.tar.gz` (`inner: gcc-14-14.2.0/gcc-14.2.0.tar.xz`) |
| `newlib` | `4.4.0.20231231` | `768c314c11eeab56ccebb91eb42ec4a41122fa94f0d83400126401942622197b` | `http://archive.ubuntu.com/ubuntu/pool/main/g/gcc-14/gcc-14_14.2.0.orig.tar.gz` (`inner: gcc-14-14.2.0/newlib-4.4.0.20231231.tar.xz`) |
| `glibc` | `2.41` | `a5a26b22f545d6b7d7b3dd828e11e428f24f4fac43c934fb071b6a7d0828e901` | `http://archive.ubuntu.com/ubuntu/pool/main/g/glibc/glibc_2.41.orig.tar.xz` |
| `binutils` | `2.47` | `154ab23b60070e8f27013c22977f1129425d67d1e8acd6e13010e617811e4cff` | `http://archive.ubuntu.com/ubuntu/pool/main/b/binutils/binutils_2.47.orig.tar.xz` |
| `busybox` | `1.36.1` | `b8cc24c9574d809e7279c3be349795c5d5ceb6fdf19ca709f80cde50e47de314` | `http://archive.ubuntu.com/ubuntu/pool/main/b/busybox/busybox_1.36.1.orig.tar.bz2` |
| `dpkg` | `1.23.7ubuntu2` | `3893bf6eeeae4a0893469b30409d022296a11bdc98a4fa05a99fd3014565a259` | `http://archive.ubuntu.com/ubuntu/pool/main/d/dpkg/dpkg_1.23.7ubuntu2.tar.xz` |
| `apt` | `3.3.7` | `d760ef0db7578a790886747f4d5b2945395e47d2e06fcca8a95e547d43d501ba` | `http://archive.ubuntu.com/ubuntu/pool/main/a/apt/apt_3.3.7.tar.xz` |
| `make` | `4.4.1` | `3b16b00ea1079af9f8096bbc71ff7cc00c249fc6a862003da3c42308a0adb0fe` | `http://archive.ubuntu.com/ubuntu/pool/main/m/make-dfsg/make-dfsg_4.4.1.orig.tar.xz` |
| `bash` | `5.3` | `a70de6bb41f5e192534a5a1836b1d7fad9a8d4818a6e1506d70f38441552c17a` | `http://archive.ubuntu.com/ubuntu/pool/main/b/bash/bash_5.3.orig.tar.xz` |
| `coreutils` | `9.10` | `16535a9adf0b10037364e2d612aad3d9f4eca3a344949ced74d12faf4bd51d25` | `http://archive.ubuntu.com/ubuntu/pool/main/c/coreutils/coreutils_9.10.orig.tar.xz` |
| `tar` | `1.35` | `9ae57e981c1e73c0eebc2b26c9b0c4497fe310ef1d516ea430efb5470b71f7a8` | `http://archive.ubuntu.com/ubuntu/pool/main/t/tar/tar_1.35+dfsg.orig.tar.xz` |
| `gzip` | `1.14` | `01a7b881bd220bfdf615f97b8718f80bdfd3f6add385b993dcf6efd14e8c0ac6` | `http://archive.ubuntu.com/ubuntu/pool/main/g/gzip/gzip_1.14.orig.tar.xz` |
| `xz` | `5.8.4` | `4ce24038fd4221e0d13bc1a2de7a4db56e90b92b3bf75321f6c14be73f65de4b` | `http://archive.ubuntu.com/ubuntu/pool/main/x/xz-utils/xz-utils_5.8.4.orig.tar.xz` |
| `findutils` | `4.11.0` | `bfd19cb06cc71f3352d567e90284d8cdac02ac89774bbeadf0b533b0c11432fd` | `http://archive.ubuntu.com/ubuntu/pool/main/f/findutils/findutils_4.11.0.orig.tar.xz` |
| `zlib` | `1.3.2` | `7b6903eb019983987b7112eccf90f1703f1c6c0e0cede36564bf611d19ca579d` | `http://archive.ubuntu.com/ubuntu/pool/main/z/zlib/zlib_1.3.dfsg+really1.3.2.orig.tar.gz` |
| `bzip2` | `1.0.8` | `ab5a03176ee106d3f0fa90e381da478ddae405918153cca248e682cd0c4a2269` | `http://archive.ubuntu.com/ubuntu/pool/main/b/bzip2/bzip2_1.0.8.orig.tar.gz` |
| `lz4` | `1.10.0` | `537512904744b35e232912055ccf8ec66d768639ff3abe5788d90d792ec5f48b` | `http://archive.ubuntu.com/ubuntu/pool/main/l/lz4/lz4_1.10.0.orig.tar.gz` |
| `zstd` | `1.5.7` | `0c092ef267edce57ba7f3f2645c861f72eaf5e76273c6c3632869423464b90a5` | `http://archive.ubuntu.com/ubuntu/pool/main/libz/libzstd/libzstd_1.5.7+dfsg.orig.tar.xz` |
| `xxhash` | `0.8.3` | `aae608dfe8213dfd05d909a57718ef82f30722c392344583d3f39050c7f29a80` | `http://archive.ubuntu.com/ubuntu/pool/main/x/xxhash/xxhash_0.8.3.orig.tar.gz` |
| `openssl` | `4.0.3` | `325b5c806167c13b40b1ffeadfe0248197c00eccc4cf123ec1e28d2d2fd216d9` | `http://archive.ubuntu.com/ubuntu/pool/main/o/openssl/openssl_4.0.3.orig.tar.gz` |
| `libmd` | `1.3.0` | `fc0f1eb6b6766470326f2c014693809190e67dba84274a6fbae9d4912d066706` | `http://archive.ubuntu.com/ubuntu/pool/main/libm/libmd/libmd_1.3.0.orig.tar.xz` |
| `gnupg` | `2.4.9` | `dd17ab2e9a04fd79d39d853f599cbc852062ddb9ab52a4ddeb4176fd8b302964` | `http://archive.ubuntu.com/ubuntu/pool/main/g/gnupg2/gnupg2_2.4.9.orig.tar.bz2` |
| `libgpg-error` | `1.61` | `7a85413f2bc354f4f8aa832b718af122e48965e9e0eb9012ee659c13c6385c93` | `http://archive.ubuntu.com/ubuntu/pool/main/libg/libgpg-error/libgpg-error_1.61.orig.tar.bz2` |
| `libgcrypt` | `1.12.2` | `7ce33c2492221a0436f96a8500215e9f3e3dcb5fd26a757cd415e7a843babd5e` | `http://archive.ubuntu.com/ubuntu/pool/main/libg/libgcrypt20/libgcrypt20_1.12.2.orig.tar.bz2` |
| `ca-certificates` | `20260816` | `29b17335f302fb62cc920bd07952a91d4fe63d08e10f59a9d25b987ad5324d8d` | `http://archive.ubuntu.com/ubuntu/pool/main/c/ca-certificates/ca-certificates_20260816+nmu1ubuntu1.tar.xz` |
| `base-files` | `14.2ubuntu4` | `adba5be7d9094890a8056187eb63cfdbb2b9684b45be149171e046c4aee85a58` | `http://archive.ubuntu.com/ubuntu/pool/main/b/base-files/base-files_14.2ubuntu4.tar.xz` |
| `e2fsprogs` | `1.47.4` | `2cec05f39c20ee621f14926195664e66e6017190ac8e4bbdb16d86082e43c5da` | `http://archive.ubuntu.com/ubuntu/pool/main/e/e2fsprogs/e2fsprogs_1.47.4.orig.tar.gz` |
| `gmp` | `6.3.0` | `bd2966e6d277f79328e894a5a9f3ba3fbf2ed2be81def5f48623e30c23fb1572` | `http://archive.ubuntu.com/ubuntu/pool/main/g/gmp/gmp_6.3.0+dfsg.orig.tar.xz` |
| `mpfr` | `4.2.2` | `b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01` | `http://archive.ubuntu.com/ubuntu/pool/main/m/mpfr4/mpfr4_4.2.2.orig.tar.xz` |
| `mpc` | `1.3.1` | `ab642492f5cf882b74aa0cb730cd410a81edcdbec895183ce930e706c1c759b8` | `http://archive.ubuntu.com/ubuntu/pool/main/m/mpclib3/mpclib3_1.3.1.orig.tar.gz` |
