<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# repsynth 0.4.0rc1 r7: release candidate for seeding (9 December 2026)

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.

Built on r6-final (`v0.4.0rc1-r6-final`, commit 439e17bc3ca103d8e8e9e3d13b78c3ceadb99f5c). Not seeded, not pushed,
not minted: those are the owner's acts (R1-T12, R1-T13).

## Changed since r6-final
| Item | Files | Check |
|---|---|---|
| R1.1 HDL self-test precondition tests the lane environment the runner uses; GCC fixes G-1 to G-9 in the generator (D-031 bwm, D-039) | repsynth/lanes/selftest_hdl.py, gen/isb/gcc/gen_gcc_port.py, tests/isb/test_gcc_port.py | `gen_gcc_port.py --check` equal for bwm, twm, wm64e40; test_gcc_port 9 passed |
| R1.2a graph commands are repository-relative (no `cd <root>`, `python3` instead of the runner's interpreter) | repsynth/graph.py, repsynth/lanes/graph_{hdl,isb,tiera}.py, tests/test_graph_relative.py | build.ninja byte-identical for two checkout roots; no absolute path |
| R1.2b generated files regenerated; RESUME.md had drifted from its generator | RESUME.md | a second `gen` and `report` change nothing |
| R1.2c absolute paths out of code, docs, tests, the SBOM note and the notebook generator; the scripts page writes relative paths | repsynth/lanes/{intake,script}.py, VERIFY.md, sbom.json, tools/make_notebooks.py, notebooks/, tests/isb/ | path scan of non-record files: none |
| R1.3 (hybrid) runner paths in records, reports and prose rewritten to `<REPO_ROOT>`, `<HOME>`, `<TMP>`, `<HOST_PATH>`; raw logs (byte for byte) and the 0.3.0 intake test output left out of the public tree | tools/scrub_paths.py, ops/curate.sh, release/SCRUB.sha256 (82 files, sha256 before and after), release/EXCLUDE.txt, release/EXCLUDED.sha256 (19 files) | `scrub_paths.py --check`: 0; `curate.sh`: no absolute path in the tracked tree |
| R1.4 Debian `Maintainer` uses the project's noreply address (the address on every commit); pyproject has no author email | lanes/wmapt.py, spec/packages/ayedrive.yaml, pyproject.toml | email scan: only the noreply address and example.invalid |
| R1.5 web notices say GPL-3.0-only (GEN-04 upstream licences kept) | docs/quantum/index.html, docs/scripts/index.html | `git grep GPL-3.0-or-later`: GEN-04 and third-party licence facts only |
| R1.6 privacy scan as a release gate: paths, emails, red/ zone, AI names, Drive ids, caches, inside nested archives; planted self-test; reasoned allow-list | ops/privacy_scan.sh, release/SCAN_ALLOW.txt | `--selftest`: every plant found, no false hit; tree: zero hits (1 allowed, reason recorded) |
| P7.2 QEMU configured with `--disable-install-blobs`: the pinned `+ds` source strips prebuilt firmware (needs `dtc` on the host) | repsynth/lanes/isb.py | `repsynth isb qemu` exit 0, 1310/1310 |

## Release run (this candidate, a fresh runner)
| Check | Command | Result |
|---|---|---|
| Release gate | `bash ops/verify.sh` | 9 PASS; the only FAIL is `own tests (pytest tests/)`, which is Gate 4 (ruling 2B) |
| Own tests | `python3 -m pytest -q tests/ -rf` | 626 passed, 19 skipped, 11 failed: exactly test_apt (3), test_selfhost (3), test_virtio_boot (3), test_wmlinux (2), each `NotImplementedError` |
| Mutation self-test | `python3 -m repsynth selftest` (after `hdl setup`, `isb qemu`, `isb asm`) | planted 37, caught 37, deferred 1 (quantum, ruling 3B), not established 3 (xsc scale factor: needs the sibling `subcore` repository), exit 0 |
| QEMU | `python3 -m repsynth isb qemu` | exit 0; qemu-system-bwm and qemu-system-twm built (1310/1310) |
| bwm cc1 | toolkit `difftest.py` against cc1 built from this tree | TOTAL 1178 checks, 0 failures (589 at -O0, 589 at -O2) |
| GCC generator | `gen_gcc_port.py --check` for bwm, twm, wm64e40; `pytest tests/isb/test_gcc_port.py` | equal, equal, equal; 9 passed |
| Privacy | `bash ops/privacy_scan.sh`; `--selftest` | zero hits (1 allowed, reason in release/SCAN_ALLOW.txt); every plant found |
| Regeneration | `python3 -m repsynth gen && python3 -m repsynth report`, twice | no change on the second run (docs/data/wasm.js excepted: host clang) |

Runner: a fresh Linux container (4 CPUs), Python 3.13, Verilator 5.020, GHDL 4.1.0, Yosys 0.33, cocotb 2.1.0 on the
host and 1.9.2 in the lane, meson 1.9.0, dtc 1.7.0, customasm 0.14.2. Run records of this runner are not committed
(they carry its paths); they are in the DK replay evidence.

## Not finished (carried, with owner decisions)
- Gate 4: the 11 guest-boot and cross-toolchain skeletons stay live (ruling 2B), so `ops/verify.sh` has one FAIL.
  The seed contract's Q5 ("verify.sh exits 0") needs D-R1-GATE4.
- Git history before r7 still carries the earlier author email in old blobs (pyproject.toml and others). The
  public tree is clean; a public git deposit of the history needs the owner's history decision.
- docs/data/wasm.js depends on the host clang (this runner's clang 18.1.3 gives different bytes); the committed copy
  is kept.
- R2 to R4 rows of the roadmap and every open D-row in DEFECTS.md (peer verification of D-031 and D-039 open).

# repsynth 0.3.3: the Indic stack at Docker level (8 November 2026)

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.

## Run it
| Where | How |
|---|---|
| Phone or browser | notebooks/indic_linux_boot.ipynb in Google Colab, Run all: RISC-V Linux boots to a login with the encoding |
| Laptop | `docker build -f containers/Dockerfile.repsynth-indic -t repsynth-indic:0.3.3 .` then `docker run --rm -it repsynth-indic:0.3.3 boot` (also: check, tests, wordmachine, export, shell) |

## Added since 0.3.2 (code; tests written, not run)
| Item | Files | Test |
|---|---|---|
| RC2 QEMU overlay: CSRs, decode, helpers, page walk, timer interrupt, CLINT board, `priv` property | gen/isb/priv_qemu_target.py, gen/isb/targets/*/qemu-priv/, repsynth/lanes/isb.py (REPSYNTH_PRIV=1) | tests/isb/test_priv_qemu_target.py |
| Privileged SoC with CLINT | gen/isb/core/gen_wmcore.py emit_soc_priv | tests/isb/test_priv_rtl.py |
| Linux arch completed for a build | gen/os/ports.py linux_arch_extra | tests/os/test_ports.py |
| Release image and notebook | containers/Dockerfile.repsynth-indic, containers/indic/entry.sh, notebooks/indic_linux_boot.ipynb | the image's `check` command |
| D-006 fix: LI22/HI22/LO22 relocations, `la` macro, GCC `la` for symbols, ELF64 target | gen/isb/binutils/gen_binutils.py, gen/isb/gcc/gen_gcc_port.py, gen/os/ports.py | tests/isb/test_d006.py |
| Linux triple `<m>-*-linux-gnu` in GCC and libgcc; r10 thread pointer, r11 assembler temporary | gen/isb/gcc/gen_gcc_port.py | tests/isb/test_d006.py |
| glibc static port generator | gen/os/glibc_port.py | tests/os/test_glibc_port.py |
| Local-exec TLS: TPREL relocations, `la.tls`, GCC `tls_le` and TLS hooks | gen/isb/binutils/gen_binutils.py, gen/isb/gcc/gen_gcc_port.py | tests/isb/test_d006.py |
| Linux boot hand-off: boot information block (RAM, initrd, command line) | gen/isb/priv_qemu_target.py, gen/os/ports.py, gen/os/contract.py | tests/isb/test_priv_qemu_target.py, tests/os/test_ports.py |
| Linux lane builds its own C library: Linux-triple toolchain, headers, glibc 2.41 with the port and the encoding's gconv module, BusyBox (D-005) | lanes/wmlinux.py, lanes/wmtools.py | tests/os/test_wmlinux.py |
| D-004: fetch translation through a one-entry ITLB and a walker probe (Verilator lint passed) | gen/isb/priv_rtl.py | tests/isb/test_priv_rtl.py |
| Atomics: `cas` in the RC2 draft (QEMU, RTL, GCC compare-and-swap); toolchain generators read the extended ISA | spec/reps/machine/wm_priv.yaml, gen/isb/* | tests/isb/test_atomics_and_priv_tools.py |
| RC2 draft: paging in every mode when satp is set | spec, gen/isb/priv_qemu.py, gen/isb/priv_rtl.py | tests/isb/test_priv_rtl.py |
| Linux arch part 2: kernel at PAGE_OFFSET with early paging, page-table helpers, kernel threads, signals, IRQ, reset, ptrace, 8250 console | gen/os/linux_kernel.py | tests/os/test_linux_kernel.py |
| glibc port part 2: clone, vfork, NPTL, tcb offsets, soft-float, arch-syscall.h from the kernel headers | gen/os/glibc_port.py, lanes/wmlinux.py | tests/os/test_glibc_port.py |
| ISO lane (Debian live): locale, console font, keymap, charmap iconv, RISC-V boot files | lanes/iso.py | tests/test_iso.py |
| OpenOCD Romenagri layer | gen/debug/openocd_names.py | tests/debug/test_openocd_names.py |
| Dynamic linking (item F): la.pc/la.got/la.tie, 64-bit, GOT, PC-relative, TLS initial-exec and dynamic relocations; ELF64 dynamic backend (GOT, PLT, BIND_NOW, .interp); ld emulations; unattended BFD header edits | gen/isb/binutils/gen_dynlink.py, gen/isb/binutils/gen_binutils.py, lanes/wmtools.py | tests/isb/test_dynlink.py |
| GCC: PIC address selection, TLS initial-exec, Linux header with the dynamic linker, shared libgcc, PIE by default | gen/isb/gcc/gen_gcc_port.py, lanes/wmlinux.py (gcc_final) | tests/isb/test_dynlink.py |
| glibc dynamic loader (dl-machine.h: self-relocation, RTLD_START, relocations), dl-tls.h, PIC start code | gen/os/glibc_port.py | tests/isb/test_dynlink.py |
| Linux lane ships ld.so, libc.so, the gconv modules and a dynamically linked check program | lanes/wmlinux.py | tests/os/test_wmlinux.py |

## Open defects added
| ID | Defect |
|---|---|
| D-006 | Toolchain addresses and ELF64: fix proposed in this release (a peer verifies with a built toolchain) |
| Code completeness | Every item of the MRD and of the word-machine GNU/Linux stack has code. Lazy binding and copy relocations are deliberately absent (BIND_NOW; executables are PIE or static). Nothing in this table has been built or tested |

---

# repsynth 0.3.2: full-MRD code, components to be tested

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.

Released 8 November 2026 (Diwali). This release carries code for every open item of the MRD. The components added
since 0.3.1 have their paired tests written; those tests have **not been run**. Peers verify them; the author of a
component never verifies it. Packet states below are read from reports/status (python3 orchestration/board.py).

## Packet states (102 packets, five repositories)

| State | Count | Meaning |
|---|---:|---|
| done | 60 | acceptance command ran and passed |
| wired_unproven | 37 | code complete; acceptance not yet run |
| failed | 4 | P0.3, P3.4, P3.5, P8.4 (causes in their status files) |
| not_built | 1 | P5.10 (on-board run, a human packet) |

## Components to be tested (added since 0.3.1)

| Component | Files | Paired test |
|---|---|---|
| RC1 word-machine core | gen/isb/core/gen_wmcore.py, lanes/wmtrace.py | tests/isb/test_wmcore.py |
| RC2 privileged extension (DRAFT, adoption is the author's act) | spec/reps/machine/wm_priv.yaml, gen/isb/priv.py | tests/isb/test_priv.py |
| G1 RC2 generators: QEMU, RTL, toolchain | gen/isb/priv_qemu.py, priv_rtl.py, priv_tools.py | tests/isb/test_priv_qemu.py, test_priv_rtl.py, test_priv_tools.py |
| G2 privileged core | CoreGen.emit_core_priv | tests/isb/test_priv_rtl.py |
| RC3 toolchain integration; G3 newlib machine directory | lanes/wmtools.py, gen/isb/gcc/gen_gcc_port.py | tests/isb/test_wmtools.py, test_gcc_port.py |
| D-001, D-002 fixes (assembler imm(ra), GCC address printing) | gen/isb/binutils/gen_binutils.py, gen/isb/gcc/gen_gcc_port.py | tests/isb/test_defects_d001_d002.py |
| RC4 and G4 xv6 port (bring-up kernel) | gen/isb/os/xv6/, lanes/wmos.py | tests/isb/test_wmos.py, test_xv6_kernel_c.py, tests/os/xv6/test_timer_devintr.c |
| G0 machine contract | gen/os/contract.py | tests/os/test_contract.py |
| G5 generic OS ports: Linux arch, NetBSD, Zephyr, FreeRTOS, boot stage, xv6 | gen/os/ports.py | tests/os/test_ports.py |
| G6 GNU/Linux first login on the word machines | lanes/wmlinux.py | tests/os/test_wmlinux.py |
| RC5 APCISR firmware console | gen/hdl/core/fw_apcisr/ | tests/hdl/test_fw_apcisr.py |
| RC6 GDB names in Latin and native script (C++ layer) | gen/debug/ | tests/debug/test_gdb_cpp.py |
| RC7 ingestion lane (boundary; runs only when REPSYNTH_INGEST=released) | lanes/ingest.py | tests/test_ingest.py |
| RC8 test registry | tests/registry.yaml, orchestration hand-off | tests/test_registry.py |

## Open defects

| ID | Defect |
|---|---|
| D-004 | The RTL page walker translates data accesses only; instruction fetch is identity-mapped. |
| D-005 | No Linux C library port (musl first) for bwm/twm yet; the GNU/Linux userland waits on it. |

## Kernel policy

The GNU system on the word machines is GNU/Linux, by reuse. xv6 is the bring-up kernel. Bringing every kernel to
the same POSIX level is future work.

## Earlier run record included

reports/text/e2e.json records the last real run of the A3/A6 text lane: glibc `make` failed. The anchor and
_FORTIFY_SOURCE fixes followed in lanes/text_e2e.py; the rerun was stopped at the author's word and is still pending.
