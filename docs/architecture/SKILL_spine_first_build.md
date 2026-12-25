---
name: spine-first-build
description: The author's build process for large multi-component systems (repsynth and its companions). Use whenever a request says build, fill, complete or extend components. Spine first, design second, code with paired unrun tests third, checkpoint fourth, testing handed to other agents fifth.
---

<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->

# Spine-first build

Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.

Taught by Abhishek Choudhary on 8 November 2026, after a round in which components were built and tested one at a
time with no written architecture. That habit wastes the author's allowance and disk on trial and error, hides the
design inside code, and leaves other agents nothing to test against. This document replaces it.

## The order (never reordered, never skipped)

1. **Spine.** Write the architectural spine before anything else: every component, its responsibility, its
   boundary (what it owns and what it must not touch), the data that crosses each boundary and the direction of
   dependency. Start from the governing document (the MRD) and broaden it to the whole remaining scope. The spine is
   a document, not code.
2. **Design.** For every remaining component and subcomponent, lay out the exact design: modules and files,
   classes and structures with their fields, functions and methods with signatures, inputs, outputs, errors and
   invariants, and the interfaces between components. Name every external tool the component drives (GCC, binutils,
   QEMU, glibc, Verilator, Yosys, ISE, OpenOCD, BURP, paras) and the exact point of contact. Still no code.
3. **Code with paired tests, unrun.** Fill each designed function with the best implementation, written once, from
   knowledge of the standard tools, not by trial and error. Every function comes with its satisfiability test: the
   exact test that proves it, with inputs, expected outputs and the command that runs it. Do not run the tests in
   this step. Do not rebuild, rerun or "check quickly". Syntax checks that cost nothing (py_compile, cc -fsyntax-only)
   are allowed; builds, simulations and boots are not.
4. **Checkpoint.** Package the spine, the designs, the code and the unrun tests: commits, a ZIP per component with a
   manifest and SHA-256, and a status of `wired_unproven` with the test command for each. Push to the staging channel.
5. **Hand off testing.** Assign each component's tests to another agent (an author never verifies its own work
   alone), with the command, the machine requirements and the expected result. Testing results come back as
   evidence; failures come back as findings for the next round's design, not as quick patches.

## Rules

- **Do not redo** anything already built and recorded as tested. Reference it in the spine as an existing component.
- **Answer the author first.** When the author asks whether his lead is being followed, answer plainly before any
  work.
- **Disk is a budget, not a reason.** 1.9 GB is enough when nothing is built speculatively. Long builds belong to
  the testing round on the machine assigned to it.
- **Standard tools are driven, never rewritten.** The design names the tool, its version and the anchor in its tree;
  anchors are read from the tree, never recalled.
- **Tests are written to be satisfiable**: deterministic inputs (seeded), exact expected values or exact relations
  (equals the reference function, equals the vectors), and a single command with an exit code.
- **Nothing pretends.** Code that has not been run is `wired_unproven`. A design gap is written as a question for
  the author, not filled with a guess. Every artefact carries the copyright line and an SPDX identifier.
- **Peers.** The agents (Ghonchu, Baron, Rambo, Chamkila, Brightknight, Darkknight) are peers with the author;
  Ghonchu coordinates. Hand-offs go through each agent's own channel under the Brigade Working Protocol.

## The why

A spine and a design let every agent work in parallel against fixed interfaces, let the author review the whole
before any compute is spent, and make each test a statement of the design rather than a reaction to a bug. Testing
done by someone other than the author of the code is the only testing that counts.
