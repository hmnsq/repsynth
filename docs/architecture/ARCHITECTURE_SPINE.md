<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Architectural spine and component designs: repsynth programme, round 3

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.

The MRD (01_MRD_repsynth_v0.3.0) governs. This spine broadens its architecture (MRD section 9) to the whole stack the
author has set out: representation to silicon to first login in one's own language, with the existing ecosystem
cooperating. Part A is the spine. Part B designs every remaining component. Part C is the test hand-off plan.
Process: SKILL_spine_first_build.md.

---

## Part A. The spine

### A.1 Layers and ownership

Each layer owns its artefacts and talks to its neighbours only through the contracts in A.2. Generation flows
downward from specifications; evidence flows upward as run records.

| Layer | Owns | Existing components (built, recorded; not redone) | Remaining (Part B) |
|---|---|---|---|
| L0 Specification | representation specs (numeric, text, script, machine family), schemas, reference C | P1.x, WP-A1 text_encoding family | RC2 privileged extension of the machine family |
| L1 Generation and graph | generators, accessor, dependency graph, impact, ledger | P3.x, graph_* lanes | none |
| L2 Software | codecs and reference builds (C, WebAssembly, Python, JS), vectors | P2.x, AyeHandSum codecs | none |
| L3 Tier A ISA (RISC-V extension) | ledger allocations, .insn intrinsics, QEMU and binutils patches, GCC builtins, Sail, LLVM | P4.3, P4.5, WP-C1 (P4.10 done), P4.11 code | none (P4.11 testing only) |
| L4 Tier B word machines | family spec, instances bwm and twm, QEMU targets, binutils port, GCC port, newlib, monitor | P7.x, WP-C2, WP-C3/C4 code, WP-E1 | RC1 RTL core, RC2 privileged extension, RC3 toolchain integration, RC4 OS |
| L5 Hardware | HDL units, soft core, FPGA project | P5.x, WP-D1, WP-D2 | RC1 (word-machine core), RC5 firmware console on the core |
| L6 Toolchains | binutils, GCC, LLVM, Sail, newlib (driven, never rewritten) | WP-C1, WP-C2, WP-C3 | RC3 |
| L7 OS and firmware | small OS, Linux, boot images, monitors | P4.6, P4.7, monitor (C4) | RC4 xv6 on word machines, RC5 APCISR console firmware |
| L8 Text stack | encoding tables, glibc tables and gconv, console font, keymap, firmware font, APCISR, Romenagri, Hindawi | WP-A1/A2/A4/A5, A3/A6 lane code, P6 script lane, P4.9 | none new (A3/A6 testing only) |
| L9 Debug | GDB and OpenOCD name layers | WP-B1, WP-B2 | RC6 corner cases |
| L10 Ingestion | BURP, paras over existing software | P8.4 evidence, item K check | RC7 ingestion lane for GNU userland |
| L11 AI | tokeniser, data pipeline, training harness | WP-F1, WP-F2 | none (torch backend testing only) |
| L12 Substrates | mechsim, anasim, optisim, quantum, capability, chooser | M10 to M13, P12.x, WP-G1 | none |
| L13 Governance and testing | records, status, seeds, checkpoints, protocol, hand-off | records.py, seedkit, checkpoint_component | RC8 test registry and hand-off |

### A.2 Contracts between layers (fixed; components may only exchange these)

| Contract | Producer | Shape |
|---|---|---|
| Machine instance | gen/isb/isa.py `derive(name) -> dict` | keys: name, params, formats, instructions (name, opcode, format, syntax, semantics), memory_map, word_bits, register_bits, digits, fault_exit_code, family_sha256 |
| Privileged profile (new, RC2) | spec/reps/machine/wm_priv.yaml via `gen/isb/priv.py derive_priv(name) -> dict` | csrs, trap causes, modes, timer, page table format, new instructions |
| Ledger entry | ledger/allocations/<spec>/<op>.yaml | spec, op, extension, mnemonic, opcode, funct3, funct7, match, mask |
| Vector file | conformance/vectors/<spec>/<op>.<digits>.vec | header lines, then hex fields |
| Encoding table | gen/text/encoding.py `load(spec) -> Table` | to_code, to_char, charset_name, width, sha256 |
| Program image | any toolchain lane | ELF32/64 little endian, entry 0 for word machines |
| Trace | QEMU (-d in_asm,cpu), RTL core (tb), monitor | one line per retired instruction: `pc word rd value` |
| Run record | repsynth/records.py `write_record` | packet, step, command, exit_code, inputs, outputs, results, state |
| Component checkpoint | orchestration/checkpoint_component.py | deliverables/dark-knight/components/<id>/ with ZIP, MANIFEST.sha256, handoff.md |
| Test registry entry (new, RC8) | tests/registry.yaml | id, component, command, requirements, expected, verifier, state |

### A.3 Dependency order of the remaining components

RC2 (privileged spec, needs the author's decision) feeds RC1 (core), RC3 (toolchains) and RC4 (OS).
RC1 and RC3 are independent of each other and both feed RC4's acceptance on hardware.
RC5 depends on WP-D1 (existing core) and the APCISR generated headers (existing).
RC6, RC7 and RC8 are independent.

---

## Part B. Designs of the remaining components

### RC1 WM-CORE: RTL core for the word-machine family

Responsibility: a synthesizable, cycle-accurate core for any family instance, generated from the instance dict.
Boundary: owns gen/isb/core/ and its outputs; reads isa.derive and the numeric HDL units; never edits the family
spec or the QEMU target.

Files and units:
- `gen/isb/core/gen_wmcore.py`
  - `class CoreGen(m: dict)`
    - `decode_table() -> list[DecodeRow]` (one row per instruction: opcode, format, fields, control signals)
    - `alu_ops() -> dict[str, AluBinding]` (instruction name to numeric unit module and port map; binary instances
      bind to built-in SystemVerilog operators, ternary instances to gen/hdl/units/balanced_ternary/sv/bt_*32.sv)
    - `emit_core() -> str` (SystemVerilog module `<m>_core`)
    - `emit_soc() -> str` (core, RAM, UART and finisher at the memory-map addresses)
    - `emit_tb() -> str` (Verilator C++ testbench that loads a flat binary, runs to the finisher, prints the trace)
  - `@dataclass DecodeRow`: name, opcode, fmt, uses_rd, uses_ra, uses_rb, uses_imm, kind (alu, li, load, store,
    branch, jal, jalr, byte_load, byte_store)
  - `@dataclass AluBinding`: module, ports, unary
- Core micro-architecture: single-issue, two-stage (fetch, execute) with a 64-bit register file of 16 entries, r0
  wired to zero; memory port 64-bit; loads and stores take one extra cycle; branch offsets in words; illegal words
  and zero-field violations write the fault code to the finisher (fault_exit_code).
- Interfaces: `<m>_core` ports `clk, rstn, imem_addr, imem_data, dmem_*` (valid, ready, addr, wdata, wstrb, rdata),
  `trace_valid, trace_pc, trace_word, trace_rd, trace_value`.
- Tests (paired): `tests/isb/test_wmcore.py`
  - decode table equals isa.decode on every opcode (pure Python, no simulation)
  - Verilator run of gen/isb/targets/<m>/roundtrip and workload images: the trace equals QEMU's trace for the same
    image (`qemu-system-<m> -d in_asm,cpu`), and the exit code equals QEMU's
  - planted defect: swap two ALU bindings, the trace comparison must fail

### RC2 WM-PRIV: privileged extension of the word-machine family (author's decision required)

Responsibility: the minimum the family needs to run an operating system of xv6's kind: modes, traps, timer and
paging. Proposed, not adopted; adoption is the author's act.
Design (spec text, then derivation):
- `spec/reps/machine/wm_priv.yaml` (family extension, draft)
  - modes: M (machine) and U (user); S omitted to keep the family small (xv6's RISC-V port uses S; a word-machine
    xv6 maps kernel to M)
  - CSRs (12-bit numbers): status (MIE, MPIE, MPP), tvec, epc, cause, tval, scratch, ie, ip, satp, mtime, mtimecmp
  - instructions (new opcodes in the free range 50 to 63, R and I formats): csrrw, csrrs, csrrc, ecall, ebreak, mret,
    wfi, sfence
  - trap causes: illegal instruction, breakpoint, ecall from U, ecall from M, load fault, store fault, page fault
    (fetch, load, store), timer interrupt, external interrupt
  - paging: 3-level, 4 KiB pages, 39-bit virtual addresses, PTE as in RISC-V Sv39 (V, R, W, X, U, A, D, PPN)
- `gen/isb/priv.py`
  - `derive_priv(name) -> dict` (merge the extension into the instance)
  - `allocate_opcodes(priv, m) -> dict` (free opcodes only; refuses any clash)
  - `qemu_impact(priv) -> list[str]`, `rtl_impact(priv) -> list[str]`, `gcc_impact(priv) -> list[str]` (the files
    each consumer must regenerate; used by the impact graph)
- Tests: opcode allocation refuses clashes; every CSR number unique; derive_priv(name) keeps every existing
  instruction unchanged (no regression of the base family)

### RC3 WM-TOOLS: toolchain integration for the word machines

Responsibility: build and connect the generated binutils port (WP-C2), GCC port (WP-C3) and newlib (WP-C4) into
`<m>-elf-*` tools, then build the monitor.
Boundary: drives upstream sources from pinned clones; owns .cache/wmtools and lanes/wmtools.py.
- `lanes/wmtools.py`
  - `PINS = {"binutils": (url, tag), "gcc": (url, "releases/gcc-14.2.0"), "newlib": (url, "newlib-4.4.0")}`
  - `class Stage(name, src, build, prefix)` with `fetch()`, `apply(files, insertions)`, `configure(args)`, `make(target)`
  - `binutils(m) -> Stage` (applies gen/isb/binutils/out/<m>, regenerates headers, builds gas, ld, objdump)
  - `gcc_stage1(m) -> Stage` (all-gcc and libgcc with --without-headers)
  - `newlib(m) -> Stage` (adds libgloss/<m>, newlib/libc/machine/<m>/setjmp.S, configure.host entry)
  - `monitor(m) -> Path` (compiles gen/isb/gcc/out/<m>/monitor/monitor.c with the new compiler)
  - `run_on_qemu(m, elf, script) -> Transcript` (drives the QEMU target's serial with expect)
- Tests: `tests/isb/test_wmtools.py`
  - assembler round trip: every instruction of the spec assembled by `<m>-elf-as` and disassembled by
    `<m>-elf-objdump` equals the spec syntax
  - compiled C: a test program (arithmetic, loops, calls, bytes, division through libgcc) prints the expected
    numbers on QEMU
  - monitor: `add 2 3` prints 5, `mul -4 6` prints -24, `exit` ends with exit code 0

### RC4 WM-OS: xv6 for the word machines (after RC2 is adopted)

Responsibility: port xv6-riscv's machine-dependent layer to an instance with RC2.
Boundary: works on an export of mit-pdos/xv6-riscv (pinned commit); never touches the clone.
Port layer (files replaced or added in the export, everything else kept):
- `kernel/entry.S` (set stack per hart, jump to start), `kernel/start.c` (M-mode setup: tvec, timer, enter kernel)
- `kernel/trampoline.S` and `kernel/trap.c` (save and restore the user frame through scratch, dispatch on cause)
- `kernel/swtch.S` (callee-saved r12, r13, sp, ra)
- `kernel/riscv.h` replaced by `kernel/wm.h` (CSR accessors through csrrw/csrrs/csrrc, PTE macros)
- `kernel/uart.c` (UART at the family's address), `kernel/vm.c` (3-level tables per RC2), `kernel/plic.c` removed
  (timer only), `user/usys.pl` (ecall stubs in the word machine's syntax)
- `lanes/wmos.py`: `export_xv6()`, `apply_port(m)`, `build(m)` with the RC3 toolchain, `boot(m) -> Transcript`
- Tests: boot to the xv6 shell prompt `$`; `echo hi` prints hi; `usertests -q` passes on QEMU; then on the RC1 core
  under Verilator (slow; one shell command)

### RC5 APCISR-FW: Devanagari text console in firmware on the soft core

Responsibility: render text through APCISR's grid at firmware level on the PicoRV32 core (WP-D1), output three
rows of console text on the UART, before any operating system.
- `gen/hdl/core/fw_apcisr/`
  - `apcisr_fw.c`: `struct grid_row { char urdha[N]; char madhya[N]; char nimna[N]; int cur; }`,
    `void apcisr_render(const unsigned char *acii, size_t n, struct grid_row *out)` (APCISR's chart lookup and
    rules, compiled from the generated headers of the script lane, no heap), `void uart_rows(const struct grid_row *)`
  - `main.c`: renders a fixed ACII sample and prints the three rows
  - `build.py`: rv32i build with the cross GCC, flat binary, BRAM hex for WP-D2
- Tests: the three rows printed by the Verilator run of the core equal APCISR's own acii2csr output for the same
  sample (native build of the script lane), byte for byte

### RC6 HDBG-2: Hindawi debug corner cases

Responsibility: extend the GDB layer (WP-B1) to C++ and to every place a name appears.
- `gen/debug/gdb_hindawi.py` additions:
  - `demangle_both(sym) -> str` (demangle with GDB, transliterate each identifier component, keep `::` and template
    punctuation)
  - `class HPrinter` (pretty-printer for structs: field names in both forms)
  - commands `hinfo functions REGEX`, `hptype EXPR` (types with member names in both forms), `hlist` (source lines
    with identifiers annotated)
  - `translit.split_identifiers(text) -> list[(start, end, name)]` (finds identifiers in any GDB output)
- Tests: a C++ program with a namespace, a template and a struct whose names are Hindawi forms; `hbt`, `hptype` and
  `hinfo functions` show both forms; a planted name with no Romenagri reading is shown in Latin only

### RC7 INGEST: GNU userland through BURP and paras (boundary until the author releases it)

Responsibility: bring GNU userland sources across to the new encoding and a Hindawi language and back, measuring
what is carried.
- `lanes/ingest.py`
  - `SOURCES = {"coreutils": tag, "bash": tag, "grep": tag, "sed": tag}` (pinned GNU tarballs)
  - `fetch(pkg)`, `burp_ingest(pkg, lang) -> Result`, `burp_reverse(pkg, lang) -> Result`, `paras_carry(pkg, encoding)`
  - `compare_trees(a, b) -> Diff` (byte for byte), `gaps(result) -> Gaps` (BURP's GAPS.md parsed)
  - `build_after(pkg, lang)` (the ingested tree built with hindawicc and run)
- Tests: round trip byte for byte for each package and language; GAPS counts recorded; ingested coreutils builds and
  `ls`, `cat`, `echo` work in the A6 image

### RC8 TEST-REG: test registry and hand-off

Responsibility: one place listing every test still to run, who runs it and on what machine.
- `tests/registry.yaml`: entries with id, component, command, requirements (tools, disk, time), expected, verifier
  (agent), state (posted, received, run, passed, failed)
- `orchestration/handoff_tests.py`: `load()`, `assign(agent_capabilities) -> plan`, `emit_tasks(plan)` (one task file
  per agent channel, protocol v0.3 form), `collect(results) -> status`
- Tests: every registry entry has a command and an expected result; assignment never gives a component to its
  author; emitted task files name protocol, revision, artifact SHA-256 and command

---

## Part C. Testing hand-off (summary; RC8 carries the detail)

| Component | Test owner (proposed) | Machine needs |
|---|---|---|
| RC1 core trace equality | Rambo | Verilator, the QEMU word-machine targets |
| RC2 spec checks | Baron | Python |
| RC3 toolchain build and monitor | Darkknight's machine or the author's | 6 GB disk, 2 hours |
| RC4 xv6 boot | after RC2 adoption | QEMU, the RC3 toolchain |
| RC5 firmware console | Rambo | rv32 cross GCC, Verilator |
| RC6 GDB corner cases | Chamkila | g++, gdb |
| RC7 ingestion | after release of the boundary | BURP, paras, disk |
| A3/A6 boot to first login (code exists) | author's machine | glibc build, QEMU |
| WP-C3/C4 GCC port build (code exists) | with RC3 | as RC3 |
