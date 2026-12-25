# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Hardware mutation self-test (CNF-04, P5.8, T-24). Defects are planted in copies of generated units
under an executable scratch directory (the generated tree is never touched); each copy runs through the
same cocotb test and vector file as the clean unit, on Verilator for SystemVerilog and on GHDL for VHDL.
A defect is caught when the run fails with at least one disagreeing vector. Each mutant's build directory
is removed immediately after its run so peak scratch usage stays bounded to a single mutant.

Planted: flipped bits (a truth-table bit of the adder cell, a truth-table bit of the comparison cell, a
result bit of the multiplier, a result bit of the binary adder) and swapped ports (the operands of the
non-commutative sub and cmp, and the two code bits of every result trit of neg).
Not planted, with reason: swapped operands of add and mul are equivalent mutants (both commute), so no
test can catch them; they are listed in the report as equivalent."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from repsynth.records import ROOT

# Minimum free space required on a scratch filesystem before compiling Verilator C++ models.
_MIN_SCRATCH_FREE_BYTES = 512 * 1024 * 1024

# (id, kind, unit, {sv: (old, new), vhdl: (old, new)}); each old string must occur exactly once.
MUTANTS = [
    ("flip-add-cell", "flipped bit", "bt_add16", {
        "sv": ("6'b101000: tadd = 4'b0110;", "6'b101000: tadd = 4'b0100;"),
        "vhdl": ('when "101000" => return "0110";', 'when "101000" => return "0100";')}),
    ("flip-cmp-cell", "flipped bit", "bt_cmp16", {
        "sv": ("4'b1001: tcmp = 2'b10;", "4'b1001: tcmp = 2'b00;"),
        "vhdl": ('when "1001" => return "10";', 'when "1001" => return "00";')}),
    ("flip-mul-result", "flipped bit", "bt_mul32", {
        "sv": ("    if (invalid) r = {64{1'b1}};", "    r[17] = ~r[17];\n    if (invalid) r = {64{1'b1}};"),
        "vhdl": ("    if invalid = '1' then w := (others => '1'); end if;",
                 "    w(17) := not w(17);\n    if invalid = '1' then w := (others => '1'); end if;")}),
    ("flip-bin-add-result", "flipped bit", "bin_add32", {
        "sv": ("assign r = a + b;", "assign r = (a + b) ^ 32'h00010000;"),
        "vhdl": ("r <= std_logic_vector(unsigned(a) + unsigned(b));",
                 'r <= std_logic_vector(unsigned(a) + unsigned(b)) xor x"00010000";')}),
    ("swap-sub-operands", "swapped ports", "bt_sub16", {
        "sv": ("= dec({a[2*i+1], a[2*i]});", "= dec({b[2*i+1], b[2*i]}); // a"),
        "vhdl": ("d := dec(a(2*i+1) & a(2*i));", "d := dec(b(2*i+1) & b(2*i)); -- a")}),
    ("swap-cmp-operands", "swapped ports", "bt_cmp32", {
        "sv": ("= dec({a[2*i+1], a[2*i]});", "= dec({b[2*i+1], b[2*i]}); // a"),
        "vhdl": ("d := dec(a(2*i+1) & a(2*i));", "d := dec(b(2*i+1) & b(2*i)); -- a")}),
    ("swap-neg-code-bits", "swapped ports", "bt_neg16", {
        "sv": ("{r[2*i+1], r[2*i]} = enc(", "{r[2*i], r[2*i+1]} = enc("),
        "vhdl": ("w(2*i+1) := c(1); w(2*i) := c(0);", "w(2*i+1) := c(0); w(2*i) := c(1);")}),
]
EQUIVALENT = [
    ("swap-add-operands", "bt_add16, bt_add32, bin_add32, bin_add64: a + b = b + a"),
    ("swap-mul-operands", "bt_mul16, bt_mul32, bin_mul32, bin_mul64: a * b = b * a"),
]


def _hdl_missing_preconditions(sim: str, venv: Path | None) -> list[str]:
    """Return missing cocotb / simulator / make preconditions for a given HDL simulator."""
    missing: list[str] = []
    # The runner (hdl.sim_unit) uses the lane's own environment, so the check tests exactly that: a cocotb found
    # elsewhere on PATH does not make the mutants runnable, and counting them would report them MISSED, not
    # not established (DK replay of 439e17b, 29 Nov 2026).
    has_cocotb = False
    if venv is not None:
        cand = venv / "bin" / "cocotb-config"
        py = venv / "bin" / "python"
        if cand.exists() and os.access(cand, os.X_OK) and py.exists():
            has_cocotb = True
    if not has_cocotb:
        missing.append("cocotb lane environment (.cache/hdl/cocotb19, from `repsynth hdl setup`)")
    if shutil.which(sim) is None:
        missing.append(f"{sim} (simulator not found on PATH)")
    if shutil.which("make") is None:
        missing.append("make (not found on PATH)")
    return missing


def _is_exec_writable(directory: Path) -> bool:
    """Return True if directory is writable and allows executing binaries (not mounted noexec)."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe_dir = Path(tempfile.mkdtemp(prefix="rs_exec_probe_", dir=directory))
    except OSError:
        return False
    try:
        probe = probe_dir / "probe.sh"
        probe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        probe.chmod(0o700)
        r = subprocess.run([str(probe)], capture_output=True)
        return r.returncode == 0
    except OSError:
        return False
    finally:
        shutil.rmtree(probe_dir, ignore_errors=True)


def _free_bytes(directory: Path) -> int:
    try:
        return shutil.disk_usage(directory).free
    except OSError:
        return 0


def _choose_scratch_root(preferred: Path, min_free_bytes: int = _MIN_SCRATCH_FREE_BYTES) -> Path:
    """Choose an executable scratch directory with sufficient free space for Verilator builds."""
    candidates: list[Path] = []
    env_override = os.environ.get("REPSYNTH_HDL_MUTANT_TMP")
    if env_override:
        candidates.append(Path(env_override))
    candidates.append(preferred)
    candidates.append(Path("/var/tmp"))
    candidates.append(Path(tempfile.gettempdir()))

    usable: list[tuple[int, Path]] = []
    seen: set[Path] = set()
    for cand in candidates:
        try:
            key = cand.resolve()
        except OSError:
            key = cand
        if key in seen:
            continue
        seen.add(key)
        if not _is_exec_writable(cand):
            continue
        free = _free_bytes(cand)
        if free >= min_free_bytes:
            return cand
        usable.append((free, cand))
    if usable:
        usable.sort(key=lambda pair: pair[0], reverse=True)
        return usable[0][1]
    preferred.mkdir(parents=True, exist_ok=True)
    return preferred


def plant(text: str, old: str, new: str, where: str) -> str:
    n = text.count(old)
    if n != 1:
        raise RuntimeError(f"mutant anchor occurs {n} times in {where}: {old!r}")
    return text.replace(old, new, 1)


def run_mutants(root: Path = ROOT, log=print) -> dict:
    from repsynth.lanes import hdl
    missing_by_sim = {
        sim: _hdl_missing_preconditions(sim, hdl.VENV)
        for sim in ("verilator", "ghdl")
    }
    if all(missing_by_sim.values()):
        out = {}
        for mid, kind, unit, _ in MUTANTS:
            for lang, sim in (("sv", "verilator"), ("vhdl", "ghdl")):
                key = f"{mid} [{kind}] {unit} {lang} on {sim}"
                reason = f"not established: missing precondition {', '.join(missing_by_sim[sim])}"
                out[key] = {
                    "caught": False,
                    "status": "not established",
                    "not_established": True,
                    "refusal": reason,
                }
                log(f"  NOT ESTABLISHED {key}: {reason}")
        return out

    us = {u["unit"]: u for u in hdl.units(root)}
    scratch = _choose_scratch_root(hdl.CACHE)
    base = Path(tempfile.mkdtemp(prefix="mutants_", dir=scratch))
    prev_tmpdir = os.environ.get("TMPDIR")
    compiler_tmp = base / "tmp"
    compiler_tmp.mkdir(parents=True, exist_ok=True)
    repointed_tmpdir = False
    if prev_tmpdir is None or _free_bytes(Path(prev_tmpdir)) < _MIN_SCRATCH_FREE_BYTES:
        os.environ["TMPDIR"] = str(compiler_tmp)
        repointed_tmpdir = True
    out = {}
    try:
        for mid, kind, unit, edits in MUTANTS:
            u = us[unit]
            for lang, sim in (("sv", "verilator"), ("vhdl", "ghdl")):
                key = f"{mid} [{kind}] {unit} {lang} on {sim}"
                missing = missing_by_sim[sim]
                if missing:
                    reason = f"not established: missing precondition {', '.join(missing)}"
                    out[key] = {
                        "caught": False,
                        "status": "not established",
                        "not_established": True,
                        "refusal": reason,
                    }
                    log(f"  NOT ESTABLISHED {key}: {reason}")
                    continue
                src = u[lang]
                d = base / f"{mid}.{lang}"
                d.mkdir(parents=True)
                try:
                    m = d / src.name
                    m.write_text(plant(src.read_text(), *edits[lang], f"{unit}.{lang}"))
                    res = hdl.sim_unit(unit, m, sim, u["vectors_path"], u["arity"], d / "work")
                    sm = res["summary"] or {}
                    # cocotb 1.9's makefile exits 0 even when a test fails, so the verdict comes from the test's own
                    # summary and from results.xml, never from the exit code alone.
                    caught = (sm.get("failures") or 0) > 0 and res["results_xml_failure"] is True
                    ff = (sm.get("first_failures") or [{}])[0]
                    refusal = (f"results.xml records a failure; {sm.get('failures')} of {sm.get('cases')} vectors disagree; first: inputs {ff.get('inputs')} "
                               f"expected {ff.get('expected')} got {ff.get('got')}") if caught else f"NOT caught (exit {res['exit_code']}, summary {sm})"
                    out[key] = {"caught": caught, "refusal": refusal, "mutant": hdl.rel(m), "edit": list(edits[lang]),
                                "log": res["log"], "failures": sm.get("failures"), "cases": sm.get("cases")}
                    log(f"  {'CAUGHT' if caught else 'MISSED'} {key}: {refusal}")
                finally:
                    shutil.rmtree(d, ignore_errors=True)
    finally:
        if repointed_tmpdir:
            if prev_tmpdir is None:
                os.environ.pop("TMPDIR", None)
            else:
                os.environ["TMPDIR"] = prev_tmpdir
        shutil.rmtree(base, ignore_errors=True)
    return out


def selftest() -> dict:
    """Interface for `repsynth selftest`: {description: {"caught": bool, "refusal": str, ...}}."""
    out = {}
    for k, v in run_mutants().items():
        entry = {"caught": v["caught"], "refusal": v["refusal"]}
        if v.get("not_established"):
            entry["not_established"] = True
            entry["status"] = v.get("status", "not established")
        out[k] = entry
    return out
