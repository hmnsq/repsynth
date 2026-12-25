<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Issue text for hindawiai/hindawi2026.10: the test suite fails its standards-register audit

Found by repsynth P0.3 (oracle run in a `git archive` export at commit b53530f624a0dd3065f9370ff439223a43d49994; the clone unchanged).

Command: the repository's own test step (`tests/` suite as `ops` runs it), exit code 1.

The step "standards, review data, trademarks, register, stages" fails with 162 passed, 5 failed:

```
  PASS  T-46 has a work package carrying the originator's credit
  PASS  T-47 has a work package carrying the originator's credit
  PASS  T-52 has a work package carrying the originator's credit
  PASS  T-54 has a work package carrying the originator's credit
  PASS  T-62 has a work package carrying the originator's credit
  FAIL  T-63 has a work package carrying the originator's credit
  FAIL  T-64 has a work package carrying the originator's credit
  FAIL  T-68 has a work package carrying the originator's credit
  FAIL  T-69 has a work package carrying the originator's credit
== the compilation path shows every stage, and compiles what it shows
  PASS  Urdu shows source, script filter, Romenagri and C
  PASS  to_c is the last stage shown
  PASS  a whole tree lowered at once gives, file for file, what each file gives alone
162 passed, 5 failed
REPORT ONLY: the audit above found the failures listed; they do not block a release
ALL AVAILABLE TESTS PASSED
  PASS  credits are kept: the originator's credit is never removed
== task register and work packages
  PASS  every register entry has id, title, status and evidence
  FAIL  TASKS.md lists every entry of the register
  PASS  T-03 has a work package carrying the originator's credit
  PASS  T-10 has a work package carrying the originator's credit

```

Every other step passes: originals byte for byte, the build's own suite (26 tests, 1 skipped), fundamental regression,
notebooks. The five failures are bookkeeping in the register (TASKS.md does not list every entry; T-63, T-64, T-68 and
T-69 have no work package carrying the originator's credit). They do not touch the language pipeline the harness uses
as an oracle. Suggested fix: add the four work packages and the missing TASKS.md entries, or mark the audit report-only
in the suite as it is in the release audit.
