<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Static analysis of the generated code

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.

Findings: 0 errors, 40 warnings; 1152 assembly instructions checked (tools/static_check.py; nothing built or run).

| Check | Severity | Where | Finding |
|---|---|---|---|
| S1 | warning | `gen/ai/tokenizer.py:16:21` | F401 [*] `pathlib.Path` imported but unused |
| S1 | warning | `gen/debug/translit.py:17:23` | F401 [*] `functools.lru_cache` imported but unused |
| S1 | warning | `gen/gcc/gen_gcc.py:38:102` | F541 [*] f-string without any placeholders |
| S1 | warning | `gen/gcc/gen_gcc.py:50:20` | F541 [*] f-string without any placeholders |
| S1 | warning | `gen/hdl/hdl.py:214:15` | F541 [*] f-string without any placeholders |
| S1 | warning | `gen/hdl/hdl.py:217:15` | F541 [*] f-string without any placeholders |
| S1 | warning | `gen/hdl/hdl.py:252:11` | F541 [*] f-string without any placeholders |
| S1 | warning | `gen/hdl/hdl.py:414:15` | F541 [*] f-string without any placeholders |
| S1 | warning | `gen/isb/gcc/gen_gcc_port.py:44:5` | F841 Local variable `ops` is assigned to but never used |
| S1 | warning | `gen/isb/gcc/gen_gcc_port.py:527:8` | F841 Local variable `M` is assigned to but never used |
| S1 | warning | `gen/isb/gen_ref.py:37:10` | F541 [*] f-string without any placeholders |
| S1 | warning | `gen/script/build.py:67:5` | F841 Local variable `w` is assigned to but never used |
| S1 | warning | `gen/script/derive.py:145:32` | F841 [*] Local variable `e` is assigned to but never used |
| S1 | warning | `lanes/ai/harness.py:30:30` | F401 [*] `gen.ai.tokenizer.Tokenizer` imported but unused |
| S1 | warning | `tests/prove_bounded.py:29:5` | F841 Local variable `want` is assigned to but never used |
| S1 | warning | `tests/prove_bounded.py:7:24` | F401 [*] `z3.BitVecVal` imported but unused |
| S1 | warning | `tests/prove_bounded.py:7:61` | F401 [*] `z3.sat` imported but unused |
| S1 | warning | `tests/prove_bounded.py:7:82` | F401 [*] `z3.ZeroExt` imported but unused |
| S1 | warning | `tests/test_apps.py:5:8` | F401 [*] `copy` imported but unused |
| S1 | warning | `tests/test_graph.py:7:8` | F401 [*] `os` imported but unused |
| S1 | warning | `tests/test_resources.py:76:27` | F401 [*] `importlib.import_module` imported but unused |
| S1 | warning | `tests/text/test_encoding_glibc.py:6:8` | F401 [*] `subprocess` imported but unused |
| S9 | info | `bwm:freertos:portable/GCC/bwm/portASM.S:27` | [freertos] `pxCurrentTCB` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:freertos:portable/GCC/bwm/portASM.S:40` | [freertos] `vTaskSwitchContext` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:glibc:sysdeps/bwm/setjmp.S:8` | [glibc] `__sigjmp_save` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:glibc:sysdeps/bwm/start.S:22` | [glibc] `__libc_start_main` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:glibc:sysdeps/bwm/start.S:9` | [glibc] `main` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:linux:arch/bwm/kernel/head.S:40` | [linux] `init_thread_union` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:linux:arch/bwm/kernel/head.S:46` | [linux] `start_kernel` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:linux:arch/bwm/kernel/switch.S:25` | [linux] `schedule_tail` is not defined in the generated files (expected from upstream?) |
| S9 | info | `bwm:xv6:kernel/entry.S:7` | [xv6] `stack0` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:freertos:portable/GCC/twm/portASM.S:27` | [freertos] `pxCurrentTCB` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:freertos:portable/GCC/twm/portASM.S:40` | [freertos] `vTaskSwitchContext` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:glibc:sysdeps/twm/setjmp.S:8` | [glibc] `__sigjmp_save` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:glibc:sysdeps/twm/start.S:22` | [glibc] `__libc_start_main` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:glibc:sysdeps/twm/start.S:9` | [glibc] `main` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:linux:arch/twm/kernel/head.S:40` | [linux] `init_thread_union` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:linux:arch/twm/kernel/head.S:46` | [linux] `start_kernel` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:linux:arch/twm/kernel/switch.S:25` | [linux] `schedule_tail` is not defined in the generated files (expected from upstream?) |
| S9 | info | `twm:xv6:kernel/entry.S:7` | [xv6] `stack0` is not defined in the generated files (expected from upstream?) |
