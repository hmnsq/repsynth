# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""The GCC patch path (P4.10, SHOULD) and the Sail and LLVM paths (P4.11, MAY).

Usage: python3 -m repsynth toolchain <gcc|llvm|sail> <fetch|apply|build|check> [--spec balanced_ternary]

  fetch   shallow clone of the pinned upstream tag into .cache/toolchain/<tool>-src (read only from then on)
  apply   export the source into .cache/toolchain/<tool>-derived, copy the generated files in (gen/gcc, gen/llvm,
          gen/sail; patches.json says where) and insert each include line after the anchor found in that tree.
          Anchors are searched in the tree (GOV-15): an anchor that is not found exactly stops the step and names
          the file, never a guess
  build   the tool's own build (GCC: riscv64 cross compiler, C only; LLVM: llvm-mc only; Sail: the C emulator)
  check   the acceptance: GCC: test_<ext>_builtins.c runs in the patched QEMU with 0 differences;
          LLVM: llvm-mc prints the encodings of <ext>.expect; Sail: the emulator agrees with QEMU on the vectors

These are long builds (GCC about an hour on 3 cores); they are heavy-build steps under the lock of
repsynth.resources and are not run in the completion round."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ..records import ROOT, utc_now, write_record, write_status

BASE = ROOT / ".cache" / "toolchain"
# Pinned upstream tags (working values; confirmed against the repositories when fetched, and recorded)
PINS = {"gcc": ("https://github.com/gcc-mirror/gcc.git", "releases/gcc-14.2.0"),
        "llvm": ("https://github.com/llvm/llvm-project.git", "llvmorg-18.1.8"),
        "sail": ("https://github.com/riscv/sail-riscv.git", "master")}
PACKET = {"gcc": "P4.10", "llvm": "P4.11", "sail": "P4.11"}
GENDIR = {"gcc": "gen/gcc/out", "llvm": "gen/llvm/out", "sail": "gen/sail/out"}
# Anchor patterns: the line after which an include goes, as a regular expression over the target file
ANCHORS = {
    # Read from GCC 14.2 (releases/gcc-14.2.0): each new line goes beside the CORE-V vendor extension's own entry.
    "gcc": [("gcc/config/riscv/riscv.md", r'^\(include "corev\.md"\)\s*$', '(include "{ext}.md")'),
            ("gcc/config/riscv/riscv-builtins.cc", r'^AVAIL \(cvmac,', 'AVAIL ({ext}, TARGET_{EXT} && TARGET_64BIT)'),
            ("gcc/config/riscv/riscv-builtins.cc", r'^\s*#include "corev\.def"', '  #include "{ext}.def"'),
            ("gcc/config/riscv/riscv.opt", r'^Mask\(XCVSIMD\) Var\(riscv_xcv_subext\)', '\nTargetVariable\nint riscv_xaye_subext\n\nMask({EXT}) Var(riscv_xaye_subext)'),
            ("gcc/common/config/riscv/riscv-common.cc", r'^\s*\{"xcvmac", ISA_SPEC_CLASS_NONE, 1, 0\},', '  {{"{ext}", ISA_SPEC_CLASS_NONE, 0, 3}},'),
            ("gcc/common/config/riscv/riscv-common.cc", r'^\s*\{"xcvmac",\s+&gcc_options::x_riscv_xcv_subext, MASK_XCVMAC\},', '  {{"{ext}", &gcc_options::x_riscv_xaye_subext, MASK_{EXT}}},')],
"llvm": [("llvm/lib/Target/RISCV/RISCVInstrInfo.td", r'^include "RISCVInstrInfoX\w+\.td"\s*$', 'include "RISCVInstrInfo{E}.td"')],
    "sail": [],
}


def _sh(cmd, cwd=None, timeout=None, log=None) -> int:
    with open(log, "a") if log else subprocess.DEVNULL as f:
        return subprocess.run([str(c) for c in cmd], cwd=cwd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout).returncode


def fetch(tool: str) -> dict:
    url, tag = PINS[tool]
    src = BASE / f"{tool}-src"
    if not src.exists():
        BASE.mkdir(parents=True, exist_ok=True)
        rc = _sh(["git", "clone", "--depth", "1", "--branch", tag, url, src], log=BASE / f"{tool}-fetch.log")
        if rc:
            raise RuntimeError(f"clone of {url} at {tag} failed ({rc}); see {BASE / (tool + '-fetch.log')}")
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"url": url, "tag": tag, "commit": head}


def apply(tool: str, sid: str) -> dict:
    from repsynth.lanes import graph_tiera as g
    src, der = BASE / f"{tool}-src", BASE / f"{tool}-derived"
    if der.exists():
        shutil.rmtree(der)
    der.mkdir(parents=True)
    ar = subprocess.run(["git", "-C", str(src), "archive", "HEAD"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(der)], input=ar.stdout, check=True)
    ext = g.extension(sid)["extension"]
    E = ext[0].upper() + ext[1:].upper()
    patches = json.loads((ROOT / GENDIR[tool] / sid / "patches.json").read_text())
    copied = []
    for dst, s in patches["files"].items():
        (der / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / s, der / dst)
        copied.append(dst)
    inserted = []
    for rel, pat, line in ANCHORS[tool]:
        p = der / rel
        text = p.read_text(encoding="utf-8").splitlines(keepends=True)
        hits = [i for i, l in enumerate(text) if re.search(pat, l)]
        if not hits:
            raise RuntimeError(f"anchor /{pat}/ not found in {rel}: read the file and update ANCHORS (GOV-15)")
        new = line.format(ext=ext, E=E, EXT=ext.upper()) + "\n"
        text.insert(hits[-1] + 1, new)
        p.write_text("".join(text), encoding="utf-8")
        inserted.append({"file": rel, "after_line": hits[-1] + 1, "line": new.strip()})
    return {"copied": copied, "inserted": inserted, "manual": [i for i in patches.get("insertions", []) if isinstance(i, dict) and i["file"] not in {a[0] for a in ANCHORS[tool]}]}


def build(tool: str) -> dict:
    der, out = BASE / f"{tool}-derived", BASE / f"{tool}-build"
    out.mkdir(parents=True, exist_ok=True)
    log = BASE / f"{tool}-build.log"
    if tool == "gcc":
        # GMP, MPFR and MPC come from the system (libgmp-dev, libmpfr-dev, libmpc-dev); download_prerequisites is
        # used only where they are absent
        have = all(any(Path(d, h).exists() for d in ("/usr/include", "/usr/include/x86_64-linux-gnu")) for h in ("gmp.h", "mpfr.h", "mpc.h"))
        steps = ([] if have else [["bash", "-c", f"cd {der} && ./contrib/download_prerequisites"]]) + [
                 [der / "configure", "--target=riscv64-linux-gnu", "--enable-languages=c", "--disable-multilib", "--disable-bootstrap",
                  "--disable-libsanitizer", "--disable-libgomp", "--disable-libquadmath", "--with-sysroot=/usr/riscv64-linux-gnu", "--with-native-system-header-dir=/include", f"--prefix={out}/install"],
                 ["make", "-j3", "all-gcc"], ["make", "install-gcc"]]
    elif tool == "llvm":
        steps = [["cmake", "-G", "Ninja", "-S", der / "llvm", "-B", out, "-DLLVM_TARGETS_TO_BUILD=RISCV", "-DCMAKE_BUILD_TYPE=Release"],
                 ["ninja", "-C", out, "-j3", "llvm-mc"]]
    else:
        steps = [["make", "-C", der, "-j3", "c_emulator/riscv_sim_RV64"]]
    for s in steps:
        rc = _sh(s, cwd=out, log=log)
        if rc:
            return {"ok": False, "failed": " ".join(map(str, s)), "exit_code": rc, "log": str(log)}
    return {"ok": True, "log": str(log)}


def check(tool: str, sid: str) -> dict:
    from repsynth.lanes import graph_tiera as g, tiera
    ext = g.extension(sid)
    e = ext["extension"]
    if tool == "gcc":
        cc = BASE / "gcc-build" / "install" / "bin" / "riscv64-linux-gnu-gcc"
        exe = BASE / f"test_{e}_builtins"
        # all-gcc builds the compiler only: compile with the patched GCC, link with the system cross toolchain
        obj = BASE / f"test_{e}_builtins.o"
        asdir = BASE / "asbin"   # the patched GNU as of P4.5 (knows the extension), linked as 'as' for -B
        asdir.mkdir(exist_ok=True)
        if not (asdir / "as").exists():
            (asdir / "as").symlink_to(ROOT / ".cache/binutils-build/gas/as-new")
        r = subprocess.run([str(cc), f"-B{asdir}/", "-O2", f"-march=rv64gc_{e}", "-mabi=lp64d", "-c", f"-I{ROOT / 'gen/insn/out' / sid}",
                            str(ROOT / "gen/gcc/out" / sid / f"test_{e}_builtins.c"), "-o", str(obj)], capture_output=True, text=True)
        if r.returncode:
            return {"ok": False, "step": "compile", "stderr": r.stderr[-2000:]}
        r = subprocess.run(["riscv64-linux-gnu-gcc", "-static", str(obj), "-o", str(exe)], capture_output=True, text=True)
        if r.returncode:
            return {"ok": False, "step": "link", "stderr": r.stderr[-2000:]}
        q = subprocess.run(tiera.qemu_user("rv64", {ext["cpu_property"]: True}) + [str(exe)], capture_output=True, text=True)
        return {"ok": q.returncode == 0 and " 0 differ" in q.stdout, "output": q.stdout[-400:]}
    if tool == "llvm":
        E = e[0].upper() + e[1:].upper()
        mc = BASE / "llvm-build" / "bin" / "llvm-mc"
        r = subprocess.run([str(mc), "-triple=riscv64", f"-mattr=+{e}", "--show-encoding", str(ROOT / "gen/llvm/out" / sid / f"{e}.s")], capture_output=True, text=True)
        want = [l.split("\t")[2] for l in (ROOT / "gen/llvm/out" / sid / f"{e}.expect").read_text().splitlines()]
        got = re.findall(r"encoding: (\[[^\]]+\])", r.stdout)
        return {"ok": r.returncode == 0 and got == want, "got": got, "want": want, "td": f"RISCVInstrInfo{E}.td"}
    sim = BASE / "sail-derived" / "c_emulator" / "riscv_sim_RV64"
    binary = tiera.build_test(sid, e, "rv64", out=BASE / f"sail_test_{e}")
    files = tiera.vec_files(sid, 64)
    r = subprocess.run([str(sim), str(binary)] + [str(f) for f in files], capture_output=True, text=True, timeout=3600)
    q, _ = tiera.run_vectors(sid, e, ext["cpu_property"], "rv64", binary, on=True)
    return {"ok": r.returncode == 0 and q.returncode == 0, "sail_exit": r.returncode, "qemu_exit": q.returncode, "sail_tail": r.stdout[-400:]}


def run(ctx) -> int:
    ap = argparse.ArgumentParser(prog="repsynth toolchain")
    ap.add_argument("tool", choices=["gcc", "llvm", "sail"])
    ap.add_argument("step", choices=["fetch", "apply", "build", "check"])
    ap.add_argument("--spec", default="balanced_ternary")
    a = ap.parse_args(getattr(ctx, "argv", None) or [])
    t0 = utc_now()
    try:
        res = {"fetch": lambda: fetch(a.tool), "apply": lambda: apply(a.tool, a.spec), "build": lambda: build(a.tool),
               "check": lambda: check(a.tool, a.spec)}[a.step]()
        rc = 0 if res.get("ok", True) else 1
    except Exception as e:
        res, rc = {"error": f"{type(e).__name__}: {e}"}, 1
    pk = PACKET[a.tool]
    rec = write_record(pk, f"{a.tool}-{a.step}", f"python3 -m repsynth toolchain {a.tool} {a.step} --spec {a.spec}", rc, started_utc=t0, results=res,
                       state="done" if (rc == 0 and a.step == "check") else ("failed" if rc else "wired_unproven"))
    if a.step == "check":
        write_status(pk, "done" if rc == 0 else "failed", [str(rec.relative_to(ROOT))],
                     f"{a.tool} acceptance {'passed' if rc == 0 else 'failed'} for {a.spec}; see the record.")
    print(json.dumps(res, indent=2, default=str)[:3000])
    return rc
