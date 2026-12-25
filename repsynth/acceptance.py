# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Acceptance commands of the spine's packets (Build Plan accepted_when), each writing a run record
and the packet's status file. Usage: python3 -m repsynth.acceptance <packet>"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from .records import ROOT, utc_now, write_record, write_status

PY = sys.executable


def _sh(cmd, cwd=ROOT, timeout=3600):
    print("+", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    out = (r.stdout + r.stderr)
    print(out[-4000:])
    return r.returncode, out


def _finish(packet, step, cmd, rc, t0, summary_ok, summary_fail, outputs=(), results=None, blocked=()):
    state = "done" if rc == 0 else "failed"
    rec = write_record(packet, step, cmd, rc, started_utc=t0, outputs=outputs, results=results or {}, state=state)
    write_status(packet, state, [rec.relative_to(ROOT)], summary_ok if rc == 0 else summary_fail, blocked)
    return rc


def p1_1():
    t0 = utc_now()
    rc1, o1 = _sh([PY, "-m", "repsynth", "spec", "check", "spec/reps/numeric/balanced_ternary.yaml",
                   "spec/reps/numeric/binary_integer.yaml", "spec/reps/numeric/packed_decimal.yaml"])
    rc2, o2 = _sh([PY, "-m", "repsynth", "selftest", "--lane", "spec"])
    rc = rc1 or rc2
    return _finish("P1.1", "acceptance", "repsynth spec check spec/reps/numeric/*.yaml; repsynth selftest --lane spec", rc, t0,
                   "The three numeric specifications validate; five planted defects (missing section, guessed value, bare not_established, undefined reference function, duplicate operation) are each refused with the path named.",
                   "Validation or a planted-defect refusal failed; see the record.",
                   outputs=[ROOT / "reports/mutation/selftest_spec.json"], results={"check": o1[-1500:], "selftest": o2[-1500:]})


def p1_2():
    t0 = utc_now()
    rc, o = _sh([PY, "-m", "pytest", "-q", "tests/test_canonical.py"])
    return _finish("P1.2", "acceptance", "pytest tests/test_canonical.py", rc, t0,
                   "Hypothesis property tests (500 examples) show slice hashes unchanged by key order and whitespace and changed by any change of value.",
                   "Property tests failed.", results={"pytest": o[-1500:]})


def _verify(sid, packet, summary):
    from .numeric import verify_reference
    from . import software
    t0 = utc_now()
    software.build_native(sid)
    res = verify_reference(sid)
    bad = sum(v["disagreements"] for v in res.values())
    cases = sum(v["cases"] for v in res.values())
    rep = ROOT / "reports" / "numeric" / f"{sid}_reference_vs_oracle.json"
    rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text(json.dumps(res, indent=2) + "\n")
    return bad, cases, rep, t0


def p1_3():
    bad, cases, rep, t0 = _verify("balanced_ternary", "P1.3", "")
    return _finish("P1.3", "acceptance", "repsynth.numeric.verify_reference('balanced_ternary')", 1 if bad else 0, t0,
                   f"Every reference function agrees with the arbitrary-precision oracle on {cases} cases: exhaustive over the low 12 trits (unary) and low 6 trits (binary) with invalid codes, boundary cases and 100000 seeded random cases per operation at full width, both widths.",
                   f"{bad} disagreements; see the report.", outputs=[rep], results={"cases": cases, "disagreements": bad})


def p1_4():
    b1, c1, r1, t0 = _verify("packed_decimal", "P1.4", "")
    b2, c2, r2, _ = _verify("binary_integer", "P1.4", "")
    bad = b1 + b2
    return _finish("P1.4", "acceptance", "repsynth.numeric.verify_reference('packed_decimal'); ...('binary_integer')", 1 if bad else 0, t0,
                   f"Packed decimal agrees with Python's decimal module on {c1} cases (every signed 3-digit operand pair, boundary and 100000 seeded random per operation); the binary baseline agrees with Python integers on {c2} cases.",
                   f"{bad} disagreements.", outputs=[r1, r2], results={"cases": c1 + c2, "disagreements": bad})


def p2_1():
    t0 = utc_now()
    vec = ROOT / "conformance" / "vectors"
    def digest():
        h = hashlib.sha256()
        for p in sorted(vec.rglob("*.vec")):
            h.update(p.relative_to(vec).as_posix().encode() + b"\0" + p.read_bytes())
        return h.hexdigest()
    before = digest()
    shutil.rmtree(vec)
    rc, o = _sh([PY, "-m", "repsynth", "vectors"])
    after = digest()
    headers_ok = all(any(l.startswith("# slice_sha256:") for l in p.read_text().splitlines()[:10]) and
                     any(l.startswith("# version:") for l in p.read_text().splitlines()[:10]) for p in vec.rglob("*.vec"))
    ok = rc == 0 and before == after and headers_ok
    return _finish("P2.1", "acceptance", "rm -r conformance/vectors; repsynth vectors; compare digests", 0 if ok else 1, t0,
                   f"Vector files were deleted and regenerated byte-identically (tree digest {after[:16]}); every file carries the specification identifier, version and slice hash.",
                   f"Regeneration differed or headers missing (before {before[:16]}, after {after[:16]}).",
                   results={"before": before, "after": after, "headers_ok": headers_ok})


def p2_3():
    t0 = utc_now()
    rc, o = _sh([PY, "-m", "repsynth", "conform", "--lane", "software"])
    return _finish("P2.3", "acceptance", "repsynth conform --lane software", rc, t0,
                   "repsynth conform --lane software exits 0: native C, WebAssembly (Node.js), Python (cffi) and the oracle agree on every vector of 46 cells. Legacy runners join when P2.2's legacy builds exist.",
                   "Conformance failed.", results={"tail": o[-2000:]})


def p2_4():
    t0 = utc_now()
    rc1, o1 = _sh([PY, "-m", "pytest", "-q", "tests/test_properties.py"])
    rc2, o2 = _sh([PY, "tests/prove_bounded.py"])
    caught = {}
    for pair in ("balanced_ternary_0", "binary_integer_4", "packed_decimal_5"):
        sid = pair.rsplit("_", 1)[0]
        d = ROOT / "out" / "mutants" / f"libdir_{sid}"
        if d.exists():
            shutil.rmtree(d)
        for s in ("balanced_ternary", "binary_integer", "packed_decimal"):
            (d / s).mkdir(parents=True)
            shutil.copy(ROOT / "out/software" / s / f"lib{s}.so", d / s)
        shutil.copy(ROOT / "out/mutants" / pair / f"lib{sid}.so", d / sid)
        r = subprocess.run([PY, "-m", "pytest", "-q", "tests/test_properties.py"], cwd=ROOT, capture_output=True, text=True,
                           env={**__import__("os").environ, "REPSYNTH_LIBDIR": str(d)})
        caught[pair] = r.returncode != 0
        print(f"mutant {pair}: property suite exit {r.returncode} -> {'CAUGHT' if r.returncode else 'MISSED'}")
    ok = rc1 == 0 and rc2 == 0 and all(caught.values())
    return _finish("P2.4", "acceptance", "pytest tests/test_properties.py; python3 tests/prove_bounded.py; suites against planted mutants", 0 if ok else 1, t0,
                   "Hypothesis suites pass for all three specifications; a defect planted in each specification's software is found by its suite; Z3 proves the pair-encoded ripple adder homomorphic with integer addition modulo 3^n for n = 1 to 6 (a model of the trit rule, not of the C source).",
                   "A suite failed, the proof failed, or a mutant was missed.", results={"mutants_caught": caught})


def p2_5():
    t0 = utc_now()
    rc, o = _sh([PY, "-m", "repsynth", "selftest", "--lane", "software"])
    return _finish("P2.5", "acceptance", "repsynth selftest --lane software", rc, t0,
                   "Seven planted defects (codec table entry, sign-nibble table entry, two off-by-ones, an off-by-one in decimal multiply, two swapped-operand defects) are each caught by the conformance runners.",
                   "A planted defect was missed.", outputs=[ROOT / "reports/mutation/selftest_software.json"])


def p3_tests(packet):
    t0 = utc_now()
    rc, o = _sh([PY, "-m", "pytest", "-q", "tests/test_graph.py"])
    msg = {"P3.1": "A generator reading an undeclared path fails, naming specification#path; generators refuse not_established values, naming them.",
           "P3.2": "Slices are written on change only and Ninja restats outputs: changing one operation's slice regenerates exactly that operation's two vector files, judged by output hashes.",
           "P3.3": "graph/edges.txt holds typed edges; every artefact has an implements or validates edge, and graph/edges.dot regenerates identically from the list."}[packet]
    return _finish(packet, "acceptance", "pytest tests/test_graph.py", rc, t0, msg, "Graph tests failed.", results={"tail": o[-1500:]})


def p5_9():
    """D2 again with the instruction and hardware artefacts present (P5.9): the same four DEP-05 changes, now with the
    Tier A, hardware and Tier B generators registered in the graph; recorded under P5.9."""
    rc = p3_5()
    src = ROOT / "reports" / "status" / "P3.5.json"
    if src.exists():
        d = json.loads(src.read_text())
        write_status("P5.9", d["state"], d["evidence"], "With QEMU helpers, intrinsics and hardware units in the graph: " + d["summary"], d.get("blocked_by", []))
    return rc


def _d2_state(results: dict, blocked: list[str]) -> str:
    """Do not call the four-change demonstrator done while any case is blocked or unrun."""
    if any(rc != 0 for rc in results.values()):
        return "failed"
    if blocked or set(results) != {"a", "b", "c", "d"}:
        return "wired_unproven"
    return "done"


def _d2_exit_code(state: str) -> int:
    """An incomplete or failed acceptance must not exit successfully."""
    return 0 if state == "done" else 1


def _packet_is_done(packet: str, root: Path = ROOT) -> bool:
    try:
        return json.loads((root / "reports" / "status" / f"{packet}.json").read_text(encoding="utf-8")).get("state") == "done"
    except (OSError, json.JSONDecodeError):
        return False


def _clone_d2_worktree(work: Path, root: Path = ROOT) -> dict:
    """Clone the committed source snapshot and retain clone errors instead of raising before the run record."""
    try:
        result = subprocess.run(["git", "clone", "-q", str(root), str(work)],
                                capture_output=True, text=True)
        return {"exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except OSError as exc:
        return {"exit_code": 127, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}


def p3_5():
    """D2 over software artefacts; each case runs only when its declared source/build prerequisites are done."""
    t0 = utc_now()
    work = ROOT / ".cache" / "tmp" / "d2"
    if work.exists():
        shutil.rmtree(work)
    work.parent.mkdir(parents=True, exist_ok=True)
    clone = _clone_d2_worktree(work)
    res = {}
    blocked = []
    generation_exit = None
    if clone["exit_code"] != 0:
        res["clone"] = clone["exit_code"]
    else:
        gen = subprocess.run([PY, "-m", "repsynth", "gen"], cwd=work, capture_output=True, text=True)
        generation_exit = gen.returncode
    prerequisites = {
        "a": (("P1.7",), "AyeHandSum extraction/validation"),
        "b": (("P1.6", "P6.3"), "APCISR Devanagari derived build"),
        "c": (("P2.3",), "software differential conformance"),
        "d": (("P2.3",), "software differential conformance"),
    }
    if clone["exit_code"] == 0 and generation_exit != 0:
        res["generation"] = generation_exit
    elif clone["exit_code"] == 0:
        for case in ("a", "b", "c", "d"):
            required, label = prerequisites[case]
            missing = [packet for packet in required if not _packet_is_done(packet)]
            if missing:
                blocked.append(f"case {case}: {label} requires " + ", ".join(missing) + " in done state")
                continue
            rc, _ = _sh([PY, "-m", "repsynth", "impact", case, "--confirm"], cwd=work)
            res[case] = rc
    for report in (work / "reports" / "impact").glob("*.json"):
        dst = ROOT / "reports" / "impact" / report.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(report, dst)
    state = _d2_state(res, blocked)
    rc = _d2_exit_code(state)
    summary = ("All four DEP-05 changes regenerated exactly their expected sets; baseline build and restoration succeeded."
               if state == "done" else
               "Executed cases passed, but one or more DEP-05 cases remain blocked/unrun; see blocked_by and retained records."
               if state == "wired_unproven" else
               "A DEP-05 case or graph generation failed; inspect retained impact records.")
    rec = write_record("P3.5", "acceptance", "repsynth impact a|b|c|d --confirm (eligible cases in a clone)",
                       rc, started_utc=t0, outputs=list((ROOT / "reports" / "impact").glob("*.json")),
                       results={"cases": res, "blocked": blocked, "state": state,
                                "generation_exit": generation_exit, "clone": clone}, state=state)
    write_status("P3.5", state, [rec.relative_to(ROOT)], summary, blocked)
    # P3.4 is verified only for all four cases; partial successful comparisons remain unproven.
    write_status("P3.4", state, [rec.relative_to(ROOT)],
                 ("Prediction equals observation for all four DEP-05 cases, with successful builds and baseline restoration."
                  if state == "done" else summary), blocked)
    return rc


PACKETS = {"P1.1": p1_1, "P1.2": p1_2, "P1.3": p1_3, "P1.4": p1_4, "P2.1": p2_1, "P2.3": p2_3, "P2.4": p2_4,
           "P2.5": p2_5, "P3.1": lambda: p3_tests("P3.1"), "P3.2": lambda: p3_tests("P3.2"), "P3.3": lambda: p3_tests("P3.3"),
           "P3.5": p3_5, "P5.9": p5_9}


# ---------------------------------------------------------------- lane packets: acceptance by the lane's own step


LANE_PACKETS = {
    # packet: ([repsynth subcommand and arguments, ...], what a pass shows)
    "P0.2": ([["intake", "clone"], ["intake", "locate"], ["intake", "names"], ["intake", "verify"]],
             "Every asset of MRD 7.1 is cloned shallow at a recorded commit or listed as not found with every place searched; every clone's tree hash is unchanged after the run; no proposed name collides."),
    "P0.4": ([["intake", "licences"]], "Every tool of MRD section 8 that could be fetched has its licence recorded from its own file, with the path; the others are listed as not established."),
    "P0.5": ([["intake", "received"]], "The received-material code hashes originals, writes cleaned reading copies and an invisible-character report."),
    "P0.6": ([["intake", "host"]], "Memory, processors and disk of this machine are measured; RD4 is settled only by the author's run on the reference unit."),
    "P0.3": ([["oracles", "run", "all"]], "Hindawi, Romenagri, APCISR and AyeHandSum run through their own drivers on their own samples; every command, exit code and output is in reports/oracles."),
    "P1.5": ([["oracles", "check", "romenagri"]], "Executing Romenagri on its corpus reproduces every extracted mapping."),
    "P1.6": ([["oracles", "check", "apcisr"]], "Executing APCISR on its corpus reproduces every extracted cell assignment."),
    "P1.7": ([["oracles", "check", "ayehandsum"]], "Executing AyeHandSum on its corpus reproduces every extracted rule."),
    "P1.8": ([["oracles", "check", "hindawi"]], "Forward and reverse runs through the shaili drivers are recorded, and the descriptor names each transform with its driver."),
    "P4.1": ([["tiera", "ledger"]], "Allocations are made once in the custom opcode space; a standard collision is refused, a vendor collision reported, and regeneration leaves every allocation unchanged."),
    "P4.2": ([["tiera", "qemu"]], "Decodetree, translation, helpers, CPU property and build entries are generated and applied by exact-anchor patches; QEMU builds; a moved anchor stops the patcher, naming it."),
    "P4.3": ([["tiera", "user"]], "With the property on, results equal the vectors in qemu-riscv64 and qemu-riscv32; with it off each new instruction raises SIGILL."),
    "P4.4": ([["tiera", "benefit"]], "Every candidate has measured dynamic instruction counts, base ISA against extension; only candidates with recorded benefit are promoted."),
    "P4.5": ([["tiera", "binutils"]], "gas assembles every mnemonic, objdump disassembles it, and the generated gas tests pass in the pinned binutils."),
    "P4.6": ([["tiera", "xv6"]], "The test program's output inside xv6-riscv equals the vectors with the property on."),
    "P4.7": ([["tiera", "linux"]], "The test binary's output on the booted kernel equals the vectors; the firmware used is recorded."),
    "P4.12": ([["tiera", "mutate"]], "A wrong funct3, swapped intrinsic operands and a wrong helper are each caught."),
    "P4.13": ([["baseline", "--check"]], "Embench-IoT kernels and the CMS-03 fixed-point programs on RV32 and RV64 reproduce their dynamic instruction counts exactly on rerun."),
}


def lane_packet(packet: str) -> int:
    """Run a lane packet's acceptance steps; the packet is done only when every step exits 0. A status the lane
    itself writes during this run is kept (it knows its own details); otherwise this writes one."""
    steps, ok_summary = LANE_PACKETS[packet]
    t0 = utc_now()
    status = ROOT / "reports" / "status" / f"{packet}.json"
    before = status.stat().st_mtime if status.exists() else 0
    results, rc_all = {}, 0
    for argv in steps:
        rc, out = _sh([PY, "-m", "repsynth", *argv], timeout=4 * 3600)
        results[" ".join(argv)] = {"exit": rc, "tail": out[-1200:]}
        rc_all |= (rc != 0)
    state = "done" if rc_all == 0 else "failed"
    rec = write_record(packet, "acceptance", "; ".join("repsynth " + " ".join(a) for a in steps), int(rc_all), started_utc=t0,
                       results=results, state=state)
    lane_wrote = status.exists() and status.stat().st_mtime > before
    if not lane_wrote:
        failed = [k for k, v in results.items() if v["exit"]]
        write_status(packet, state, [rec.relative_to(ROOT)],
                     ok_summary if not failed else "Acceptance failed at: " + ", ".join(f"repsynth {k} (exit {results[k]['exit']})" for k in failed) + "; see the record.")
    return int(rc_all)


for _p in LANE_PACKETS:
    PACKETS[_p] = (lambda p: (lambda: lane_packet(p)))(_p)

if __name__ == "__main__":
    rc = 0
    for p in sys.argv[1:]:
        print(f"=== acceptance {p}")
        rc |= PACKETS[p]()
    raise SystemExit(rc)
