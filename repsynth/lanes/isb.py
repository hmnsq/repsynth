# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Tier B lane driver (H11; packets P7.1 to P7.5, demonstrator D7).

  python3 -m repsynth isb spec        P7.1  instances, reference functions, spec check, properties
  python3 -m repsynth isb asm         P7.3  customasm definitions, round trip, test images
  python3 -m repsynth isb qemu        P7.2  QEMU target generation, anchor patches, derived build
  python3 -m repsynth isb boot        P7.4  vectors on both targets, workload counts (mutation: selftest)
  python3 -m repsynth isb selftest    P7.4  mutation self-test (CNF-04)
  python3 -m repsynth isb binutils    P7.5  (SHOULD) generates, builds and verifies both GNU binutils ports
  python3 -m repsynth isb all

Every step writes a run record and the packet's status file. The derived QEMU tree is .cache/isb/qemu (a
copy of the pinned QEMU 10.2.1 of tools/pins.yaml, fetched and verified by tools/upstream.py, plus the subprojects
the Tier A derived tree fetched); the pinned tree is never written. (Changed in phase 5, DES-WM-QEMU-109: the
clone .cache/qemu-src of earlier rounds is no longer read.)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from repsynth.records import ROOT, sha256_file, utc_now, write_record, write_status

PY = sys.executable
GEN = ROOT / "gen/isb"
CACHE = ROOT / ".cache/isb"
QTREE = CACHE / "qemu"
QBUILD = CACHE / "qemu-build"
PINNED = "qemu"   # DES-WM-QEMU-109: the name of the pin in tools/pins.yaml; the tree is had when a step needs it,
#                   never at import, which must not fetch
CUSTOMASM = CACHE / "customasm/bin/customasm"
CUSTOMASM_VERSION = "0.14.2"
LOGS = ROOT / ".cache/logs"
NAMES = ("bwm", "twm")
CONFIGURE = ["--target-list=bwm-softmmu,twm-softmmu", "--without-default-features", "--enable-tcg",
             "--enable-plugins", "--disable-docs", "--disable-werror",
             "--disable-install-blobs"]   # the pin is Debian's +ds source: prebuilt firmware blobs are stripped


def sh(cmd, cwd=ROOT, log: Path | None = None, timeout=None) -> tuple[int, str]:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=timeout)
    out = p.stdout + p.stderr
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(" ".join(map(str, cmd)) + "\n" + out)
    return p.returncode, out


def _pinned_tree() -> Path:
    """→ the unpacked, verified tree of the pinned QEMU (tools/upstream.py), shared with the static check

    Errors and invariants: LookupError or ValueError from upstream.tree (not pinned; checksum mismatch)
    Why a function of its own: derived_tree and the record read the same pin
    Traces: MRD ISB-01, SELF-05 | Design: DES-WM-QEMU-109
    Tested by: tests/isb/test_gen_qemu.py::test_isb_tree_is_pinned
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import upstream
    return upstream.tree(PINNED)


def tool_versions() -> dict:
    """The versions of the tools of a run, for its record. Changed in phase 5 (DES-WM-QEMU-109): the QEMU source is
    named by its pin (version and SHA-256 of the archive) instead of a git commit of a clone.

    Traces: MRD ISB-01, SELF-05 | Design: DES-WM-QEMU-109
    Tested by: tests/isb/test_gen_qemu.py::test_isb_tree_is_pinned
    """
    v = {}
    try:
        v["customasm"] = subprocess.run([str(CUSTOMASM), "--version"], capture_output=True, text=True).stdout.split("\n")[0].strip()
    except OSError:
        v["customasm"] = "missing"
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        import upstream
        pin = upstream.pins()[PINNED]
        v["qemu-source"] = f"pinned archive {pin['url'].rsplit('/', 1)[1]} (QEMU {pin['version']}, SHA-256 {pin['sha256']})"
    except (OSError, KeyError, ImportError) as e:
        v["qemu-source"] = f"pin unreadable: {e}"
    v["gcc"] = subprocess.run(["gcc", "--version"], capture_output=True, text=True).stdout.split("\n")[0]
    for n in NAMES:
        b = QBUILD / f"qemu-system-{n}"
        if b.exists():
            v[f"qemu-system-{n}"] = sha256_file(b)
    return v


def qemu_bin(n: str) -> Path:
    return QBUILD / f"qemu-system-{n}"


def image_path(n: str, img: str = "vectors") -> Path:
    return CACHE / "images" / n / f"{img}.bin"


def expected_cases(n: str) -> dict:
    sys.path.insert(0, str(GEN))
    import isa
    from repsynth.numeric import read_vectors
    m = isa.derive(n, ROOT)
    nid = m["numeric"]["identity"]["id"]
    return {o["name"]: len(read_vectors(ROOT / f"conformance/vectors/{nid}/{o['name']}.{m['digits']}.vec")[1])
            for o in m["numeric"]["operations"]}


# ---------------------------------------------------------------- P7.1
def step_spec() -> int:
    t0 = utc_now()
    res, rc = {}, 0
    for cmd in ([PY, "gen/isb/instantiate.py"], [PY, "gen/isb/gen_ref.py"],
                [PY, "-m", "repsynth", "spec", "check", "spec/reps/machine/word_machine_family.yaml",
                 "spec/reps/machine/bwm.yaml", "spec/reps/machine/twm.yaml"],
                [PY, "conformance/runners/isb/properties.py", "--json", str(ROOT / "reports/isb/properties.json")]):
        c, out = sh(cmd)
        res[" ".join(cmd[1:])] = {"exit_code": c, "tail": out[-1500:]}
        print(out.rstrip())
        rc |= c
    outs = ["spec/reps/machine/bwm.yaml", "spec/reps/machine/twm.yaml", "spec/ref/machine_bwm/bwm.c",
            "spec/ref/machine_twm/twm.c", "reports/isb/properties.json"]
    state = "done" if rc == 0 else "failed"
    rec = write_record("P7.1", "spec", "python3 -m repsynth isb spec", rc, started_utc=t0,
                       inputs=["spec/reps/machine/word_machine_family.yaml", "spec/reps/numeric/binary_integer.yaml",
                               "spec/reps/numeric/balanced_ternary.yaml", "spec/ref/machine_family/word_machine_family.h"],
                       outputs=outs, tool_versions={"gcc": tool_versions()["gcc"]}, results=res, state=state)
    print(f"record {rec.relative_to(ROOT)}")
    return rc


# ---------------------------------------------------------------- P7.3
def assemble(src: list[Path], out: Path, cwd: Path) -> tuple[int, str]:
    out.parent.mkdir(parents=True, exist_ok=True)
    return sh([str(CUSTOMASM), "-q", "--color=off"] + [os.path.relpath(s, cwd) for s in src] +
              ["-f", "binary", "-o", str(out)], cwd=cwd)


def build_images() -> dict:
    res = {}
    for n in NAMES:
        d = CACHE / "images" / n
        c, out = assemble([GEN / f"targets/{n}/{n}.cpu.asm", d / "vectors.asm"], image_path(n), d)
        res[f"{n}/vectors"] = {"exit_code": c, "out": out[-800:]}
        if n == "bwm":
            for w in ("cms03_decay", "cms03_oscillator"):
                c2, out2 = assemble([GEN / "targets/bwm/bwm.cpu.asm", GEN / f"targets/bwm/workloads/{w}.asm"],
                                    image_path(n, w), GEN / "targets/bwm/workloads")
                res[f"{n}/{w}"] = {"exit_code": c2, "out": out2[-800:]}
    return res


def step_asm() -> int:
    t0 = utc_now()
    res, rc = {}, 0
    for cmd in ([PY, "gen/isb/gen_asm.py"], [PY, "gen/isb/gen_image.py"], [PY, "gen/isb/gen_workloads.py"],
                [PY, "conformance/runners/isb/asm_roundtrip.py"]):
        c, out = sh(cmd)
        res[" ".join(cmd[1:])] = {"exit_code": c, "tail": out[-1500:]}
        print(out.rstrip())
        rc |= c
    imgs = build_images()
    res["images"] = imgs
    for k, v in imgs.items():
        print(f"assemble {k}: exit {v['exit_code']} {v['out'].strip()}")
        rc |= v["exit_code"]
    outs = [f"gen/isb/targets/{n}/{n}.cpu.asm" for n in NAMES] + \
           [str(image_path(n).relative_to(ROOT)) for n in NAMES] + \
           [str(CACHE.relative_to(ROOT) / "images" / n / "vectors.asm") for n in NAMES] + \
           [str(image_path("bwm", w).relative_to(ROOT)) for w in ("cms03_decay", "cms03_oscillator")]
    state = "done" if rc == 0 else "failed"
    rec = write_record("P7.3", "asm", "python3 -m repsynth isb asm", rc, started_utc=t0,
                       inputs=[f"spec/reps/machine/{n}.yaml" for n in NAMES], outputs=[o for o in outs if (ROOT / o).exists()],
                       tool_versions={"customasm": tool_versions()["customasm"]}, results=res, state=state)
    print(f"record {rec.relative_to(ROOT)}")
    return rc


# ---------------------------------------------------------------- P7.2
def derived_tree() -> list[str]:
    """Make .cache/isb/qemu from the pinned tree if it does not exist (never touching the pinned tree).

    Changed in phase 5 (DES-WM-QEMU-109): the source is the pinned QEMU 10.2.1 of tools/pins.yaml through
    tools/upstream.py; an archive has no .git to leave out, so the tree is copied as it is.
    Traces: MRD ISB-01, SELF-05 | Design: DES-WM-QEMU-109
    Tested by: tests/isb/test_gen_qemu.py::test_isb_tree_is_pinned
    """
    log = []
    if not QTREE.exists():
        src = _pinned_tree()
        shutil.copytree(src, QTREE, symlinks=True)
        log.append(f"copied the pinned tree {src} to {QTREE}")
        tiera = ROOT / ".cache/qemu-derived/subprojects"
        for d in ("berkeley-softfloat-3", "berkeley-testfloat-3", "dtc", "keycodemapdb"):
            if (tiera / d).exists() and not (QTREE / "subprojects" / d).exists():
                shutil.copytree(tiera / d, QTREE / "subprojects" / d)
                log.append(f"copied subproject {d} from the Tier A derived tree")
    return log


def build_qemu(targets=("qemu-system-bwm", "qemu-system-twm"), log_name="isb_qemu_build") -> tuple[int, str]:
    if not (QBUILD / "build.ninja").exists():
        QBUILD.mkdir(parents=True, exist_ok=True)
        c, out = sh([str(QTREE / "configure")] + CONFIGURE, cwd=QBUILD, log=LOGS / f"{log_name}_configure.log")
        if c:
            return c, out
    return sh(["ninja", "-j3"] + list(targets), cwd=QBUILD, log=LOGS / f"{log_name}.log", timeout=7200)


def step_qemu() -> int:
    t0 = utc_now()
    res = {"tree": derived_tree()}
    c, out = sh([PY, "gen/isb/gen_qemu.py"])
    res["generate"] = {"exit_code": c, "tail": out[-800:]}
    c2, out2 = sh([PY, "gen/isb/patch.py", "--tree", str(QTREE), "gen/isb/targets/qemu_patches.json"])
    res["patch"] = {"exit_code": c2, "inserted": [l for l in out2.splitlines() if not l.startswith("copied")][:40]}
    print(out2.rstrip()[-2000:])
    rc = c | c2
    if rc == 0 and os.environ.get("REPSYNTH_PRIV") == "1":   # RC2 overlay (gen/isb/priv_qemu_target.py)
        cp, outp = sh([PY, "gen/isb/priv_qemu_target.py"])
        rc |= cp
        for n in NAMES:
            src = GEN / f"targets/{n}/qemu-priv"
            for f in src.rglob("*"):
                if f.is_file():
                    d = QTREE / f.relative_to(src)
                    d.parent.mkdir(parents=True, exist_ok=True)
                    d.write_text(f.read_text())
        res["priv_overlay"] = {"exit_code": cp, "files": outp.splitlines()}
    if rc == 0:
        c3, out3 = build_qemu()
        res["build"] = {"exit_code": c3, "tail": out3[-3000:], "log": ".cache/logs/isb_qemu_build.log"}
        print(out3[-1500:])
        rc |= c3
        for n in NAMES:
            b = qemu_bin(n)
            c4, out4 = sh([str(b), "-M", "help"]) if b.exists() else (1, "missing")
            res[f"{n}_machines"] = {"exit_code": c4, "out": out4[-400:]}
            rc |= c4
    state = "done" if rc == 0 else "failed"
    outs = ["gen/isb/targets/qemu_patches.json"] + [str(qemu_bin(n).relative_to(ROOT)) for n in NAMES if qemu_bin(n).exists()]
    rec = write_record("P7.2", "qemu", "python3 -m repsynth isb qemu", rc, started_utc=t0,
                       inputs=[f"spec/reps/machine/{n}.yaml" for n in NAMES] + ["gen/isb/gen_qemu.py", "gen/isb/patch.py"],
                       outputs=outs, tool_versions=tool_versions(), results=res, state=state,
                       notes=f"configure {' '.join(CONFIGURE)}; derived tree {QTREE.relative_to(ROOT)}")
    print(f"record {rec.relative_to(ROOT)}")
    return rc


# ---------------------------------------------------------------- P7.4
def run_vectors(n: str, timeout: int = 300) -> dict:
    sys.path.insert(0, str(ROOT / "conformance/runners/isb"))
    import run_image
    r = run_image.run(str(qemu_bin(n)), f"{n}-board", str(image_path(n)), timeout)
    r["expected"] = expected_cases(n)
    r["pass"] = run_image.judge(r, r["expected"])
    return r


def plugin_path() -> Path:
    return QBUILD / "tests/tcg/plugins/libinsn.so"


def count_workload(w: str) -> dict:
    sys.path.insert(0, str(ROOT / "conformance/runners/isb"))
    import re
    import run_image
    exp = dict(l.split(" ", 1) for l in (GEN / "targets/bwm/workloads/expected.txt").read_text().splitlines())
    out = {}
    for k in ("first", "rerun"):
        r = run_image.run(str(qemu_bin("bwm")), "bwm-board", str(image_path("bwm", w)), 120,
                          plugin=f"{plugin_path()},inline=on")
        mm = re.search(r"total insns: (\d+)", r["stderr"]) or re.search(r"insns: (\d+)", r["stderr"])
        out[k] = {"exit_code": r["exit_code"], "uart": r["uart"].strip(), "insns": int(mm.group(1)) if mm else None,
                  "plugin_stderr": r["stderr"][-300:]}
    out["output_matches"] = out["first"]["uart"] == exp[w]
    out["expected_output"] = exp[w]
    out["reproduced"] = out["first"]["insns"] == out["rerun"]["insns"] and out["first"]["insns"] is not None
    return out


def rv64_baseline() -> dict:
    p = ROOT / "reports/baseline/baseline.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text())
    return {r["workload"]: r for r in d.get("rows", []) if r.get("profile") == "RV64GC"}


def step_boot() -> int:
    t0 = utc_now()
    res, rc = {}, 0
    for n in NAMES:
        r = run_vectors(n)
        res[f"{n}_vectors"] = {k: v for k, v in r.items() if k != "uart"} | {"uart_tail": r["uart"][-600:]}
        print(f"{n}: exit {r['exit_code']} pass={r['pass']} ok={r['ok_lines']}")
        rc |= 0 if r["pass"] else 1
    base = rv64_baseline()
    counts = {}
    if plugin_path().exists():
        for w in ("cms03_decay", "cms03_oscillator"):
            c = count_workload(w)
            b = base.get(w, {})
            counts[w] = {"bwm": c, "rv64gc_insns": b.get("insns"), "rv64gc_output": b.get("output")}
            print(f"{w}: bwm insns {c['first']['insns']} (rerun {c['rerun']['insns']}), output {c['first']['uart']!r} "
                  f"matches={c['output_matches']}; RV64GC {b.get('insns')}")
    res["workload_counts"] = counts
    write_counts_report(counts)
    state = "done" if rc == 0 else "failed"
    rec = write_record("P7.4", "boot", "python3 -m repsynth isb boot", rc, started_utc=t0,
                       inputs=[str(image_path(n).relative_to(ROOT)) for n in NAMES] +
                       [str(image_path("bwm", w).relative_to(ROOT)) for w in ("cms03_decay", "cms03_oscillator")],
                       outputs=["reports/isb/workload_counts.md", "reports/isb/workload_counts.json"],
                       tool_versions=tool_versions(), results=res, state=state,
                       notes="vectors gate the packet; workload counts are reported, never gated (emulator counts, not hardware speed)")
    print(f"record {rec.relative_to(ROOT)}")
    return rc


def write_counts_report(counts: dict):
    (ROOT / "reports/isb").mkdir(parents=True, exist_ok=True)
    (ROOT / "reports/isb/workload_counts.json").write_text(json.dumps(
        {"_notice": "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0",
         "counts": counts}, indent=2) + "\n")
    lines = ["<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->", "",
             "# Binary word machine workload counts beside RV64 (P7.4, NUM-06)", "",
             "Dynamic instruction counts in QEMU system mode on the generated bwm target, counted by the pinned "
             "tree's tests/tcg/plugins/insn.c (inline), each run twice. Reported, never gated; emulator counts are "
             "not hardware speed. The bwm programs compute the same Q2.29 states as the RV64 baseline programs but "
             "without the XOR checksum (the machine has no bitwise instructions), and include their own printing; "
             "the RV64 counts include the C runtime, the checksum and printing. They are the same computation, not the same program.", "",
             "| Workload | bwm insns | bwm rerun | bwm output | matches RV64 state | RV64GC insns | RV64GC output |",
             "|---|---:|---:|---|---|---:|---|"]
    for w, c in counts.items():
        b = c["bwm"]
        lines.append(f"| {w} | {b['first']['insns']} | {b['rerun']['insns']} | {b['first']['uart']} | "
                     f"{'yes' if b['output_matches'] else 'no'} | {c['rv64gc_insns']} | {c['rv64gc_output']} |")
    (ROOT / "reports/isb/workload_counts.md").write_text("\n".join(lines) + "\n")


def step_selftest() -> int:
    from repsynth.lanes import selftest_isb
    return selftest_isb.run_and_record()


def _binutils_upstream_tree() -> tuple[Path, dict]:
    """Return the checksum-verified binutils source and its pin, without modifying the source tree.

    Traces: MRD ISB-03, GOV-04, PRC-06 | Design: ARC-WM-BINUTILS, DES-WM-BINUTILS-013
    Tested by: tests/isb/test_gen_binutils.py::test_config_sub_accepts_cpu
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import upstream
    pin = upstream.pins()["binutils"]
    if pin["version"] != "2.47":
        raise ValueError(f"P7.5 requires pinned binutils 2.47, found {pin['version']}")
    return upstream.tree("binutils"), pin


def _copy_binutils_port(name: str, source: Path, derived: Path) -> dict:
    """Copy one generated port into a fresh derived tree and apply its exact-anchor registrations.

    The pinned source is an immutable input. Each machine gets its own derived source tree so its registration
    edits cannot leak into the other machine's build.

    Traces: MRD ISB-03, GOV-04, PRC-06 | Design: ARC-WM-BINUTILS, DES-WM-BINUTILS-013
    Tested by: python3 -m repsynth isb binutils (local P7.5 acceptance)
    """
    generated = GEN / "binutils" / "out" / name
    patch_file = generated / "patches.json"
    if not patch_file.is_file():
        raise FileNotFoundError(f"{name}: generator did not write {patch_file}")
    patches = json.loads(patch_file.read_text(encoding="utf-8"))
    if patches.get("machine") != name or not str(patches.get("binutils", "")).startswith("2.47"):
        raise ValueError(f"{name}: patches.json does not identify this machine and binutils 2.47")

    shutil.copytree(source, derived, symlinks=True)
    copied = []
    for src in sorted(generated.rglob("*")):
        if not src.is_file() or src.name == "patches.json":
            continue
        rel = src.relative_to(generated)
        dst = derived / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(rel.as_posix())

    inserted = []
    for item in patches.get("insertions", []):
        rel = item["file"]
        target = derived / rel
        if not target.is_file():
            raise FileNotFoundError(f"{name}: patch target is absent: {rel}")
        lines = target.read_text(encoding="utf-8").splitlines(keepends=True)
        anchor = item["after"]
        matches = [i for i, line in enumerate(lines) if re.search(anchor, line.rstrip("\r\n"))]
        if len(matches) != 1:
            raise RuntimeError(f"{name}: expected one anchor /{anchor}/ in {rel}, found {len(matches)}")
        addition = item["line"]
        if not addition.endswith("\n"):
            addition += "\n"
        lines.insert(matches[0] + 1, addition)
        target.write_text("".join(lines), encoding="utf-8")
        inserted.append({"file": rel, "anchor": anchor, "line": addition.rstrip("\n"), "sha256": sha256_file(target)})
    return {"generated_files": copied, "insertions": inserted}


def _binutils_command(cmd: list, cwd: Path, log: Path, key: str, results: dict,
                      timeout: int | None = None, env: dict | None = None) -> tuple[int, str]:
    """Run one local binutils build step and retain its complete output.

    Traces: MRD ISB-03, GOV-10, PRC-06 | Design: ARC-WM-BINUTILS, DES-WM-BINUTILS-013
    Tested by: python3 -m repsynth isb binutils (local P7.5 acceptance)
    """
    try:
        p = subprocess.run([str(x) for x in cmd], cwd=cwd, env=env, capture_output=True, text=True,
                           errors="replace", timeout=timeout)
        output = p.stdout + p.stderr
        exit_code = p.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        output = stdout + stderr + f"\ncommand timed out after {timeout} seconds\n"
        exit_code = 124
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as stream:
        stream.write("$ " + " ".join(str(x) for x in cmd) + "\n")
        stream.write(output)
        if output and not output.endswith("\n"):
            stream.write("\n")
        stream.write(f"[exit {exit_code}]\n")
    results[key] = {"command": " ".join(str(x) for x in cmd), "exit_code": exit_code,
                    "tail": "\n".join(output.splitlines()[-16:])}
    return exit_code, output


def _roundtrip_expected(path: Path) -> bytes:
    """Read the P7.3 word oracle as the little-endian image it specifies.

    Traces: MRD ISB-02, ISB-03 | Design: ARC-WM-BINUTILS, DES-WM-BINUTILS-013
    Tested by: python3 -m repsynth isb binutils (local P7.5 acceptance)
    """
    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if not fields:
            continue
        if not re.fullmatch(r"[0-9a-fA-F]{8}", fields[0]):
            raise ValueError(f"{path}: malformed P7.3 word {fields[0]!r}")
        words.append(int(fields[0], 16).to_bytes(4, "little"))
    if not words:
        raise ValueError(f"{path}: no P7.3 instruction words")
    return b"".join(words)


def _gnu_roundtrip_source(path: Path, output: Path) -> None:
    """Translate only the instruction lines of the P7.3 source to GNU gas input.

    The instruction text is shared with P7.3. customasm-only include and bank directives are source framing,
    not machine instructions, and are omitted from the GNU assembler input.

    Traces: MRD ISB-02, ISB-03 | Design: ARC-WM-BINUTILS, DES-WM-BINUTILS-013
    Tested by: python3 -m repsynth isb binutils (local P7.5 acceptance)
    """
    instructions = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith((";", "#")):
            continue
        instructions.append(stripped)
    if not instructions:
        raise ValueError(f"{path}: no instructions to assemble")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(instructions) + "\n", encoding="utf-8")


def _build_binutils_target(name: str, pinned: Path, run_dir: Path, results: dict) -> dict:
    """Build one machine's GNU assembler/disassembler from the pinned tree and compare its image with P7.3.

    The build is intentionally local and heavy (Q-030). It never patches the pinned tree. One isolated source and
    build directory per target makes the selected target and all generated registrations reproducible.

    Traces: MRD ISB-02, ISB-03, GOV-04, TCH-02 | Design: ARC-WM-BINUTILS, DES-WM-BINUTILS-013
    Tested by: python3 -m repsynth isb binutils (local P7.5 acceptance)
    """
    target_dir = run_dir / name
    source = target_dir / "src"
    build = target_dir / "build"
    log = target_dir / "build.log"
    target_dir.mkdir(parents=True, exist_ok=True)
    patch_result = _copy_binutils_port(name, pinned, source)
    results[name] = {"patch": patch_result}

    configure = [source / "configure", f"--target={name}-elf", "--disable-nls", "--disable-werror",
                 "--disable-gdb", "--disable-gdbserver", "--disable-sim", "--disable-gprofng"]
    build.mkdir(parents=True, exist_ok=True)
    rc, _ = _binutils_command(configure, build, log, f"{name}/configure", results, timeout=1800)
    if rc:
        raise RuntimeError(f"{name}: binutils configure failed; see {log}")
    env = dict(os.environ, CCACHE_DIR=str(CACHE / "ccache"))
    rc, _ = _binutils_command(["make", "-j3", "all-gas", "all-binutils"], build, log,
                              f"{name}/make", results, timeout=14400, env=env)
    if rc:
        raise RuntimeError(f"{name}: binutils build failed; see {log}")

    generated = GEN / "binutils" / "out" / name
    cc = shutil.which("gcc")
    if not cc:
        raise FileNotFoundError("gcc is required for the generated host round-trip verifier")
    roundtrip_exe = target_dir / "roundtrip-host"
    roundtrip_src = generated / "test" / "test_roundtrip.c"
    rc, _ = _binutils_command([cc, "-std=c11", "-Wall", "-Wextra", "-I", generated / "include",
                               roundtrip_src, "-o", roundtrip_exe], ROOT, log,
                              f"{name}/host_roundtrip_compile", results, timeout=300)
    if rc:
        raise RuntimeError(f"{name}: generated C round-trip verifier did not compile; see {log}")
    rc, _ = _binutils_command([roundtrip_exe], ROOT, log, f"{name}/host_roundtrip", results, timeout=300)
    if rc:
        raise RuntimeError(f"{name}: generated C round-trip verifier failed; see {log}")

    assembler = build / "gas" / "as-new"
    objdump = build / "binutils" / "objdump"
    objcopy = build / "binutils" / "objcopy"
    source_asm = GEN / "targets" / name / "roundtrip.asm"
    expected_file = GEN / "targets" / name / "roundtrip.expect"
    gas_source = target_dir / "roundtrip.s"
    obj = target_dir / "roundtrip.o"
    image = target_dir / "roundtrip.bin"
    disassembly = target_dir / "roundtrip.dis"
    _gnu_roundtrip_source(source_asm, gas_source)
    rc, _ = _binutils_command([assembler, "-o", obj, gas_source], target_dir, log,
                              f"{name}/assemble", results, timeout=300)
    if rc:
        raise RuntimeError(f"{name}: GNU assembler rejected the P7.3 source; see {log}")
    rc, dis = _binutils_command([objdump, "-d", obj], target_dir, log,
                                f"{name}/objdump", results, timeout=300)
    if rc:
        raise RuntimeError(f"{name}: objdump could not disassemble the generated object; see {log}")
    disassembly.write_text(dis, encoding="utf-8")
    rc, _ = _binutils_command([objcopy, "-O", "binary", "-j", ".text", obj, image], target_dir, log,
                              f"{name}/objcopy", results, timeout=300)
    if rc:
        raise RuntimeError(f"{name}: objcopy could not extract the instruction image; see {log}")

    expected = _roundtrip_expected(expected_file)
    actual = image.read_bytes()
    comparison = {"expected_bytes": len(expected), "actual_bytes": len(actual),
                  "expected_sha256": hashlib.sha256(expected).hexdigest(),
                  "actual_sha256": sha256_file(image), "identical": actual == expected}
    results[name]["image_comparison"] = comparison
    if actual != expected:
        raise RuntimeError(f"{name}: GNU binutils image differs from the P7.3 image; see {image} and {log}")
    return {"source": str(source), "build": str(build), "assembler": str(assembler),
            "objdump": str(objdump), "objcopy": str(objcopy), "image": str(image),
            "disassembly": str(disassembly), "image_comparison": comparison}


def _build_binutils_targets(names, pinned: Path, run_dir: Path, results: dict) -> None:
    """Build each port and attach its acceptance result after the builder initializes its result row."""
    for name in names:
        acceptance = _build_binutils_target(name, pinned, run_dir, results)
        results[name]["acceptance"] = acceptance


def step_binutils() -> int:
    """P7.5: generate both ports, build each against pinned binutils 2.47, and compare gas images with P7.3.

    This is the local heavy lane required by Q-030. Calling it records a real execution; merely wiring this function
    never changes P7.5 to done.

    Traces: MRD ISB-02, ISB-03, GOV-04, PRC-06 | Design: ARC-WM-BINUTILS, DES-WM-BINUTILS-013
    Tested by: python3 -m repsynth isb binutils (local P7.5 acceptance)
    """
    t0 = utc_now()
    run_id = t0.replace("-", "").replace(":", "") + "-" + str(os.getpid())
    run_dir = CACHE / "binutils-runs" / run_id
    results = {}
    rc = 1
    pin = {}
    try:
        pinned, pin = _binutils_upstream_tree()
        sys.path.insert(0, str(GEN / "binutils"))
        import gen_binutils
        generated = gen_binutils.main(list(NAMES))
        if generated != 0:
            raise RuntimeError(f"binutils port generator returned {generated}")
        results["upstream"] = {"name": "binutils", "version": pin["version"], "url": pin["url"],
                               "sha256": pin["sha256"], "source": str(pinned)}
        results["generated"] = {n: sorted(p.relative_to(GEN / "binutils" / "out" / n).as_posix()
                                           for p in (GEN / "binutils" / "out" / n).rglob("*") if p.is_file())
                                for n in NAMES}
        _build_binutils_targets(NAMES, pinned, run_dir, results)
        rc = 0
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {exc}"
        print(results["error"], file=sys.stderr)

    versions = {"python": sys.version.splitlines()[0],
                "binutils-source": f"{pin.get('version', 'unknown')} SHA-256 {pin.get('sha256', 'unknown')}"}
    for tool in ("gcc", "make"):
        found = shutil.which(tool)
        if found:
            p = subprocess.run([found, "--version"], capture_output=True, text=True, errors="replace")
            versions[tool] = p.stdout.splitlines()[0] if p.stdout else f"exit {p.returncode}"
        else:
            versions[tool] = "missing"
    outputs = []
    for name in NAMES:
        generated = GEN / "binutils" / "out" / name
        outputs.extend([generated] if generated.exists() else [])
        target_dir = run_dir / name
        for rel in ("build.log", "roundtrip-host", "roundtrip.s", "roundtrip.o", "roundtrip.bin", "roundtrip.dis",
                    "build/gas/as-new", "build/binutils/objdump", "build/binutils/objcopy"):
            path = target_dir / rel
            if path.exists():
                outputs.append(path)
    rec = write_record("P7.5", "binutils", "python3 -m repsynth isb binutils", rc, started_utc=t0,
                       inputs=[ROOT / "tools" / "pins.yaml", ROOT / "gen" / "isb" / "binutils",
                               ROOT / "gen" / "isb" / "priv.py", *[GEN / "targets" / n / "roundtrip.asm" for n in NAMES],
                               *[GEN / "targets" / n / "roundtrip.expect" for n in NAMES]],
                       outputs=outputs, tool_versions=versions, results=results,
                       state="done" if rc == 0 else "failed",
                       notes="P7.5 acceptance: pinned binutils 2.47, isolated derived source/build per machine, generated C encode/decode round-trip, GNU gas assembly, objdump and byte-identical .text image comparison against P7.3. Heavy execution is local per Q-030.")
    write_status("P7.5", "done" if rc == 0 else "failed", [str(rec.relative_to(ROOT))],
                 "Both generated GNU binutils ports " + ("assembled the P7.3 instruction sources to byte-identical images." if rc == 0
                                                          else "did not complete acceptance; see the retained run record and logs."))
    print(f"record {rec.relative_to(ROOT)}")
    return rc


STEPS = {"spec": step_spec, "asm": step_asm, "qemu": step_qemu, "boot": step_boot, "selftest": step_selftest,
         "binutils": step_binutils}


def run(args) -> int:
    rest = getattr(args, "rest", None) or ["all"]
    step = rest[0]
    if step == "all":
        rc = 0
        for s in ("spec", "asm", "qemu", "boot", "selftest", "binutils"):
            rc |= STEPS[s]()
        return rc
    if step not in STEPS:
        print(f"unknown step {step}; one of {', '.join(STEPS)} or all")
        return 2
    return STEPS[step]()
