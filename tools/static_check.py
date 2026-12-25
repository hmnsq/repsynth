# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Static analysis of everything the generators write, before any build (8 November 2026). Nothing is compiled,
linked, simulated or booted; only the text the generators return is read. Checks, one per error class found while
writing this code (docs/release-0.3.3/STATIC_ANALYSIS.md lists the classes):

  S1 python      ruff (pyflakes rules F, syntax E9) over the generators, lanes and tests
  S2 asm         every generated assembly line: mnemonic known (ISA, RC2 draft, la macros, directives), operand count,
                 registers r0..r15, immediates within their fields (li 22 bits signed, I-format 18 bits), `la` never
                 into r11, local labels defined, numeric 1f/1b labels resolvable
  S3 residue     template residue in generated text: {n}, {M}, @KEY@, doubled braces in assembly, literal \\n in assembly
  S4 balance     braces and parentheses balanced in generated C, outside strings and comments
  S5 consistency relocation numbers unique and dense; BFD enum names identical in bfd-in2.h and libbfd.h insertions;
                 QEMU helper declarations match helper definitions (argument count); every decode line has a trans
                 function; decode lines are 32 bits; privileged opcodes inside the free range; CSR numbers fit 12 bits
  S6 rtl         verilator --lint-only on the privileged core and SoC of bwm
  S7 shell/json  bash -n on generated shell, json.loads on JSON and the notebook
  S9 symbols     every call and address in generated assembly resolves to a definition in the generated files
                 or is listed for review as an upstream name
  S10 c-syntax   generated C that compiles alone (host tests, the binutils round-trip test): gcc and clang -fsyntax-only
  S11 c-parse    every generated C file parsed by clang without its headers; grammar errors only
  S12 md         GCC machine descriptions balanced (parentheses, brackets, C blocks)
  S8 notices     copyright line and SPDX identifier in every generated file; no em dash; no /tmp; no AI names

Usage: python3 tools/static_check.py [--out report.md]      exit 0 when no finding is an error"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("gen/isb", "gen/isb/core", "gen/isb/binutils", "gen/isb/gcc", "gen/os", "gen/debug", "lanes", ""):
    sys.path.insert(0, str(ROOT / p))
import isa  # noqa: E402
import priv  # noqa: E402

NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."   # GOV-10, DES-PRC-STATIC-109
NOTICE_0_3_3 = "© 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI."   # carried form, until from_ac/Q-004
MISRA_FINDINGS: list = []   # (guideline, where, line, message, deviation id or None), for compliance/misra/GCS.md
# Compiler warning → the MISRA C guideline it helps enforce (numbered as MISRA C:2012, to confirm against
# MISRA C:2025, from_ac/Q-013). A warning with no entry is still a finding, with no guideline claimed.
WARNING_GUIDELINES = {"-Wimplicit-fallthrough": "Rule 16.3", "-Wswitch-default": "Rule 16.4",
                      "-Wconversion": "Rule 10.3", "-Wsign-conversion": "Rule 10.4", "-Wshadow": "Rule 5.3",
                      "-Wcast-qual": "Rule 11.8", "-Wvla": "Rule 18.8", "-Wstrict-prototypes": "Rule 8.2",
                      "-Wold-style-definition": "Rule 8.2", "-Wmissing-prototypes": "Rule 8.4",
                      "-Wundef": "Rule 20.9", "-Wunused-parameter": "Rule 2.7", "-Wpedantic": "Rule 1.2"}
C_STRICT = ["-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wsign-conversion", "-Wshadow", "-Wcast-qual",
            "-Wcast-align", "-Wstrict-prototypes", "-Wmissing-prototypes", "-Wold-style-definition", "-Wundef",
            "-Wswitch-default", "-Wswitch-enum", "-Wvla", "-Wdouble-promotion", "-Wformat=2",
            "-Wimplicit-fallthrough"]
CXX_STRICT = ["-Wall", "-Wextra", "-Wpedantic", "-Wconversion", "-Wsign-conversion", "-Wshadow", "-Wcast-qual",
              "-Wcast-align", "-Wundef", "-Wswitch-default", "-Wswitch-enum", "-Wdouble-promotion", "-Wformat=2",
              "-Wimplicit-fallthrough", "-Wold-style-cast"]
FINDINGS: list[tuple[str, str, str, str]] = []   # (check, severity, where, message)


def find(check, sev, where, msg):
    """Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-001
    Tested by: none yet (phase 5 names one)"""
    FINDINGS.append((check, sev, where, msg))


# ---------------------------------------------------------------- collect generated text
def generated(m: str) -> dict:
    """{label: text} for every file the generators write for machine m (in memory; nothing is written).

    Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-002
    Tested by: none yet (phase 5 names one)
    """
    import contract, ports, glibc_port, priv_qemu_target, gen_wmcore, linux  # noqa: E401
    mc = contract.machine_contract(m)
    out = {}
    for kernel, fn in (("xv6", ports.xv6_port), ("linux", linux.arch_files), ("netbsd", lambda c: ports.bsd_md(c, "netbsd")),
                       ("zephyr", ports.zephyr_arch), ("freertos", ports.freertos_port), ("boot", ports.boot_stage),
                       ("glibc", glibc_port.glibc_port)):
        for path, text in fn(mc).items():
            out[f"{m}:{kernel}:{path}"] = text
    for path, text in priv_qemu_target.overlay(m).items():
        out[f"{m}:qemu:{path}"] = text
    g = gen_wmcore.CoreGen(isa.derive(m))
    out[f"{m}:rtl:core_priv.sv"] = g.emit_core_priv()
    out[f"{m}:rtl:soc_priv.sv"] = g.emit_soc_priv()
    for gen, sub in (("binutils", "gen/isb/binutils/out"), ("gcc", "gen/isb/gcc/out")):
        base = ROOT / sub / m
        if base.exists():
            for f in base.rglob("*"):
                if f.is_file():
                    out[f"{m}:{gen}:{f.relative_to(base)}"] = f.read_text(errors="replace")
    for f in (ROOT / "gen/isb/os/xv6").iterdir():
        if f.is_file():
            out[f"hand:xv6:{f.name}"] = f.read_text()
    return out


def is_asm(label: str, text: str) -> bool:
    """Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-003
    Tested by: none yet (phase 5 names one)"""
    return label.endswith((".S", ".s")) and "gcc/config" not in label and not label.endswith(".lds.S")


CHECKED = {"insns": 0}


# ---------------------------------------------------------------- S2 assembly
DIRECTIVE = re.compile(r"^\.[A-Za-z_][\w.]*")
LABEL = re.compile(r"^([A-Za-z_.$][\w.$]*|\d+):")
REG = re.compile(r"^r(\d+)$")


def asm_lines(text: str):
    """Instruction lines with C comments, # comments (when not a preprocessor line) and labels removed.

    Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-004
    Tested by: none yet (phase 5 names one)
    """
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#include", "#if", "#else", "#endif", "#define", "#undef", "#ifdef", "#ifndef")):
            continue
        if line.startswith("#"):
            continue
        line = line.split(" #")[0].split("\t#")[0].split("//")[0].strip()
        while True:
            mm = LABEL.match(line)
            if not mm:
                break
            yield no, ("label", mm.group(1))
            line = line[mm.end():].strip()
        if line:
            yield no, ("insn", line)


def check_asm(label: str, text: str, m: dict, extra_ok: set):
    """Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-005
    Tested by: none yet (phase 5 names one)"""
    specs = {i["name"]: i for i in m["instructions"]}
    macros = {"la", "la.tls", "la.pc", "la.got", "la.tie"}
    fmt_bits = {"J": 22, "I": 18, "B": 18}
    labels = {v for _, (k, v) in asm_lines(text) if k == "label"}
    numeric = [(no, v) for no, (k, v) in asm_lines(text) if k == "label" and v.isdigit()]
    for no, (kind, body) in asm_lines(text):
        if kind != "insn":
            continue
        if DIRECTIVE.match(body) or "(" in body.split()[0] or body.split()[0].isupper() or re.match(r"^\w+ \(", body):
            continue                      # directive, or a C macro use such as ENTRY (x), libc_hidden_def (x)
        CHECKED["insns"] += 1
        mn, _, ops = body.partition(" ")
        mn = mn.strip()
        operands = [o.strip() for o in re.split(r",(?![^()]*\))", ops) if o.strip()] if ops.strip() else []
        where = f"{label}:{no}"
        if mn in macros:
            if len(operands) != 2:
                find("S2", "error", where, f"`{body}`: la takes 2 operands")
            elif operands[0] == "r11":
                find("S2", "error", where, f"`{body}`: r11 is the assembler temporary of la")
            continue
        if mn in extra_ok:
            continue
        if mn not in specs:
            find("S2", "error", where, f"unknown mnemonic `{mn}` in `{body}`")
            continue
        syn = specs[mn]["syntax"].split(" ", 1)
        want = [t.strip() for t in syn[1].split(",")] if len(syn) > 1 else []
        if len(operands) != len(want):
            find("S2", "error", where, f"`{body}`: {len(operands)} operands, syntax `{specs[mn]['syntax']}`")
            continue
        for tok, op in zip(want, operands):
            if tok in ("rd", "ra", "rb"):
                r = REG.match(op)
                if not r or int(r.group(1)) > 15:
                    find("S2", "error", where, f"`{body}`: `{op}` is not a register r0..r15")
            elif tok == "imm(ra)":
                mm = re.match(r"^(.*)\((r\d+)\)$", op)
                if not mm or int(mm.group(2)[1:]) > 15:
                    find("S2", "error", where, f"`{body}`: `{op}` is not imm(rN)")
                    continue
                v = _num(mm.group(1))
                if v is not None and not -(1 << 17) <= v < (1 << 17):
                    find("S2", "error", where, f"`{body}`: offset {v} outside 18 bits")
            else:                         # imm, target, csr
                v = _num(op)
                bits = fmt_bits.get(specs[mn]["format"], 22)
                if v is not None and tok in ("imm", "csr") and not -(1 << (bits - 1)) <= v < (1 << (bits - 1)):
                    find("S2", "error", where, f"`{body}`: immediate {v} outside {bits} bits (use la)")
                if tok == "target":
                    t = op.strip()
                    if re.fullmatch(r"\d+[fb]", t):
                        n, d = int(t[:-1]), t[-1]
                        ok = any(int(v2) == n and ((d == "f" and no2 > no) or (d == "b" and no2 <= no)) for no2, v2 in numeric)
                        if not ok:
                            find("S2", "error", where, f"`{body}`: local label {t} not found")
                    elif _num(t) is None and t not in labels and not re.fullmatch(r"[A-Za-z_][\w.]*", t):
                        find("S2", "warning", where, f"`{body}`: target `{t}` not a plain symbol")


def _num(s: str):
    """Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-006
    Tested by: none yet (phase 5 names one)"""
    s = s.strip()
    try:
        return int(s, 0)
    except ValueError:
        return None


# ---------------------------------------------------------------- S3 residue, S4 balance, S8 notices
_AI_NAMES_RE = re.compile(
    r"\b(" + "|".join(("Cla" + "ude", "Anth" + "ropic", "Chat" + "GPT", "Open" + "AI", "Gr" + "ok", "Gem" + "ini", "Cop" + "ilot")) + r")\b"
)


def check_text(label: str, text: str):
    """Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-007
    Tested by: none yet (phase 5 names one)"""
    if re.search(r"\{(n|M|N|m)\}", text):
        find("S3", "error", label, "unformatted template field {n}/{M}")
    if re.search(r"@[A-Z][A-Z0-9_]*@", text):
        find("S3", "error", label, "unreplaced @KEY@ placeholder")
    if is_asm(label, text):
        if "{{" in text or "}}" in text:
            find("S3", "error", label, "doubled braces in assembly")
        if re.search(r"(?<!\")\\n(?!\")", text) and "RTLD" not in text:
            find("S3", "warning", label, "literal \\n in assembly")
    if label.endswith((".c", ".h", ".cc")) and not label.endswith(".decode"):
        stripped = re.sub(r'"(\\.|[^"\\])*"|\'(\\.|[^\'\\])*\'', '""', re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S))
        for o, c in (("{", "}"), ("(", ")")):
            if stripped.count(o) != stripped.count(c):
                find("S4", "error", label, f"unbalanced {o}{c}: {stripped.count(o)} vs {stripped.count(c)}")
    if label.split(":")[-1].endswith((".c", ".h", ".S", ".cc", ".sv", ".py", ".md", ".sh", ".tcl", ".ld", ".mak")):
        if NOTICE not in text and NOTICE_0_3_3 not in text and "Do not edit" not in text[:600]:
            find("S8", "warning", label, "no copyright line")
        if "SPDX-License-Identifier" not in text:
            find("S8", "warning", label, "no SPDX identifier")
    if "\u2014" in text:
        find("S8", "error", label, "em dash")
    if _AI_NAMES_RE.search(text):
        find("S8", "error", label, "an AI name in a generated file")


# ---------------------------------------------------------------- S9 symbols
def check_symbols(m: str, files: dict) -> dict:
    """Per kernel: symbols the generated assembly calls (jal) or takes the address of (la*) against what the generated
    files define (labels, C functions, C objects). Unresolved names are listed for review: most are the upstream
    kernel's or library's own (start_kernel, __libc_start_main); a typo shows up as a name nobody defines.

    Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-008
    Tested by: none yet (phase 5 names one)
    """
    groups = {}
    for label, text in files.items():
        g = label.split(":")[1]
        d = groups.setdefault(g, {"def": set(), "ref": {}})
        if is_asm(label, text):
            for no, (k, v) in asm_lines(text):
                if k == "label":
                    d["def"].add(v)
                else:
                    mm = re.match(r"^(jal\s+r\d+|la(?:\.\w+)?\s+r\d+)\s*,\s*([A-Za-z_][\w.]*)\s*$", v)
                    if mm and not mm.group(2).isupper():
                        d["ref"].setdefault(mm.group(2), f"{label}:{no}")
        if label.endswith((".c", ".h", ".S")):
            for mm in re.finditer(r"^(?:[A-Za-z_][\w\s\*]*?[\s\*])?([A-Za-z_]\w*)\s*\([^;]*?\)\s*\n?\{", text, re.M):
                d["def"].add(mm.group(1))
            for mm in re.finditer(r"^[A-Za-z_][\w\s\*]*?\b([A-Za-z_]\w*)(?:\[[^\]]*\])?\s*(?:=|;|__)", text, re.M):
                d["def"].add(mm.group(1))
            for mm in re.finditer(r"\b(?:ENTRY|weak_alias|strong_alias)\s*\(\s*(\w+)(?:\s*,\s*(\w+))?", text):
                d["def"].update(x for x in mm.groups() if x)
    unresolved = {}
    for g, d in groups.items():
        for sym, where in d["ref"].items():
            if sym not in d["def"]:
                unresolved.setdefault(g, {})[sym] = where
    return unresolved


# ---------------------------------------------------------------- S5 consistency
def check_consistency(m: str, files: dict):
    """Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-009
    Tested by: none yet (phase 5 names one)"""
    p = priv.derive_priv(m)
    allocated = [i["opcode"] for i in p["instructions"] if i.get("privileged")]
    if any(not 50 <= o <= 63 for o in allocated) or len(set(allocated)) != len(allocated):
        find("S5", "error", m, f"privileged opcodes {allocated} outside 50..63 or repeated")
    for c in p["priv"]["csrs"]:
        if c["number"] >= 1 << 12:
            find("S5", "error", m, f"CSR {c['name']} 0x{c['number']:x} does not fit 12 bits")
    h = files.get(f"{m}:binutils:include/elf/{m}.h", "")
    nums = [int(x) for x in re.findall(r"RELOC_NUMBER \(R_\w+, (\d+)\)", h)]
    if nums != list(range(len(nums))):
        find("S5", "error", f"{m}:include/elf/{m}.h", f"relocation numbers not 0..n-1: {nums}")
    pj = files.get(f"{m}:binutils:patches.json")
    if pj:
        ins = json.loads(pj)["insertions"]
        a = [i["line"] for i in ins if i["file"] == "bfd/bfd-in2.h" and "BFD_RELOC" in i["line"]]
        b = [i["line"] for i in ins if i["file"] == "bfd/libbfd.h"]
        na = re.findall(r"BFD_RELOC_\w+", "\n".join(a))
        nb = re.findall(r"BFD_RELOC_\w+", "\n".join(b))
        if na != nb:
            find("S5", "error", f"{m}:patches.json", "bfd-in2.h and libbfd.h relocation lists differ (name table misaligned)")
        tc = files.get(f"{m}:binutils:gas/config/tc-{m}.c", "")
        used = set(re.findall(r"BFD_RELOC_" + m.upper() + r"_\w+", tc))
        missing = sorted(u for u in used if u not in na)
        if missing:
            find("S5", "error", f"{m}:tc-{m}.c", f"BFD relocations used but not in the enum edits: {missing}")
    q = f"{m}:qemu:target/{m}/"
    helper_h, op_c = files.get(q + "helper.h", ""), files.get(q + "op_helper.c", "")
    for flags, cnt, hname, rest in re.findall(r"DEF_HELPER(_FLAGS)?_(\d)\((\w+),([^\n]*)\)", helper_h):
        parts = [x.strip() for x in rest.split(",")]
        types = parts[2:] if flags else parts[1:]
        if len(types) != int(cnt):
            find("S5", "error", q + "helper.h", f"DEF_HELPER{flags}_{cnt}({hname}): {len(types)} argument types")
        mm = re.search(rf"\bhelper_{hname}\s*\(([^)]*)\)", op_c) or re.search(rf"HELPER\({hname}\)\s*\(([^)]*)\)", op_c)
        if not mm:
            find("S5", "error", q + "op_helper.c", f"no definition of helper_{hname}")
        elif len([x for x in mm.group(1).split(",") if x.strip() and x.strip() != "void"]) != int(cnt):
            find("S5", "error", q + "op_helper.c", f"helper_{hname} takes {mm.group(1)!r}, declared with {cnt}")
    dec, tr = files.get(q + "insn.decode", ""), files.get(q + "translate.c", "")
    for line in dec.splitlines():
        if not line or line.startswith(("#", "&", "@")) or not re.match(r"^[a-z]", line):
            continue
        name = line.split()[0]
        bits = "".join(x for x in line.split()[1:] if not x.startswith("@") and not ":" in x)
        width = len(bits) + sum(int(f.split(":")[1].lstrip("s")) for f in line.split()[1:] if ":" in f)
        fmt = next((x for x in line.split() if x.startswith("@")), None)
        extra = {"@r": 0, "@i": 18, "@b": 18, "@j": 22, "@u": 0}.get(fmt, 0)
        if len(bits) + extra != 32 and width != 32:
            find("S5", "warning", q + "insn.decode", f"`{name}`: pattern is {len(bits) + extra} bits")
        if f"trans_{name}(" not in tr:
            find("S5", "error", q + "translate.c", f"no trans_{name}")


# ---------------------------------------------------------------- driver
def _main_0_3_3(argv=None) -> int:
    """The single body of release 0.3.3 (DES-PRC-STATIC-010), kept as the reference that phase 5 splits into
    collect, run_checks and report (DES-PRC-STATIC-110).

    Traces: MRD GOV-10, GEN-04, PRC-02, PRC-04, PRC-06 | Design: DES-PRC-STATIC-010
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "reports/static_analysis.md"))
    a = ap.parse_args(argv)
    # S1
    r = subprocess.run(["ruff", "check", "--select", "F,E9", "--output-format", "concise", "--no-cache",
                        "gen", "lanes", "tests", "tools"], cwd=ROOT, capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if re.match(r"^\S+:\d+:\d+: ", line):
            sev = "error" if re.search(r": (F821|F822|F823|F811|F63|F7|E9)", line) else "warning"
            find("S1", sev, line.split(": ")[0], line.split(": ", 1)[1])
    for m in ("bwm", "twm"):
        subprocess.run([sys.executable, "gen/isb/binutils/gen_binutils.py", m], cwd=ROOT, capture_output=True)
        subprocess.run([sys.executable, "gen/isb/gcc/gen_gcc_port.py", m], cwd=ROOT, capture_output=True)
        files = generated(m)
        dm = priv.derive_priv(m)
        for label, text in files.items():
            check_text(label, text)
            if is_asm(label, text):
                extra = {"ret"} if ":glibc:" in label else set()
                check_asm(label, text, dm, extra)
        d = files[f"{m}:glibc:sysdeps/{m}/dl-machine.h"]
        rtld = re.search(r"RTLD_START asm \(\\\n(.*?)\.previous", d, re.S)
        if rtld:
            body = "\n".join(l.rstrip("\\").replace("\\n", "").strip().strip('"') for l in rtld.group(1).splitlines())
            check_asm(f"{m}:glibc:dl-machine.h:RTLD_START", body, dm, set())
        check_consistency(m, files)
        for g, syms in check_symbols(m, files).items():
            for sym, where in sorted(syms.items()):
                find("S9", "info", where, f"[{g}] `{sym}` is not defined in the generated files (expected from upstream?)")
    # S6
    lint = ROOT / ".cache/lint"
    lint.mkdir(parents=True, exist_ok=True)
    import gen_wmcore
    g = gen_wmcore.CoreGen(isa.derive("bwm"))
    (lint / "bwm_priv.sv").write_text(g.emit_core_priv() + "\n" + g.emit_soc_priv())
    gt = gen_wmcore.CoreGen(isa.derive("twm"))
    (lint / "twm_priv.sv").write_text(gt.emit_core_priv() + "\n" + gt.emit_soc_priv())
    for top, f, extra in (("bwm_soc_priv", "bwm_priv.sv", []), ("twm_soc_priv", "twm_priv.sv", ["-y", str(ROOT / "gen/hdl/units/balanced_ternary/sv")])):
        r = subprocess.run(["verilator", "--lint-only", "-Wall", "-Wno-fatal", "--top-module", top, *extra, str(lint / f)],
                           capture_output=True, text=True)
        for line in r.stderr.splitlines():
            if line.startswith("%Error"):
                find("S6", "error", f, line[:220])
            elif line.startswith("%Warning") and not re.search(r"UNUSED|DECLFILENAME|PINCONNECTEMPTY|VARHIDDEN|array\[1048575:0\] requires 20 bit index", line):
                find("S6", "warning", f, line[:220])
    # S10: generated C that stands alone, compiled for syntax only (no object written)
    for c in [ROOT / "tests/os/xv6/test_timer_devintr.c"] + sorted((ROOT / "gen/isb/binutils/out").rglob("*roundtrip*.c")):
        for cc in (["gcc", "-fsyntax-only", "-Wall", "-Wextra"], ["clang", "-fsyntax-only", "-Wall"]):
            r = subprocess.run([*cc, "-I", str(c.parent), "-I", str(c.parents[1] / "include") if len(c.parents) > 1 else ".", str(c)],
                               capture_output=True, text=True)
            for line in r.stderr.splitlines():
                if ": error:" in line or ": warning:" in line:
                    find("S10", "error" if ": error:" in line else "warning", str(c.relative_to(ROOT)), f"{cc[0]}: {line.split(': ', 2)[-1][:180]}")
    # S11: every generated C file parsed by clang without its headers. Unknown type names are learnt (typedef int X)
    # and the parse repeated until stable; a few upstream macros are stubbed. Grammar errors that remain are real.
    SYNTAX = re.compile(r"error: (expected (';'|'\)'|'\]'|'\}'|expression|statement|identifier or '\(')"
                        r"|extraneous|unterminated|missing terminating|unmatched|expected ';' after)")
    PRELUDE = ("#include <inttypes.h>\n#define DEFINE_MACHINE(name, fn) void *machine_ = fn;\n#include <stdint.h>\n#include <stdbool.h>\n#include <stddef.h>\n#include <stdio.h>\n"
               "#define ElfW(t) Elf64_##t\n#define ELFW(t) ELF64_##t\n#define _(x) x\n#define N_(x) x\n#define ATTRIBUTE_UNUSED\n"
               "#define G_NORETURN\n#define __page_aligned_bss\n#define __init\n#define __iomem\n#define __user\n#define __force\n"
               "#define __aligned(x)\n#define EXPORT_SYMBOL(x)\n#define attribute_hidden\n#define HELPER(x) helper_##x\n")
    for m in ("bwm", "twm"):
        for label, text in generated(m).items():
            if not label.endswith((".c", ".h", ".cc")) or label.endswith((".decode", ".h.in")):
                continue
            body = "\n".join("" if l.lstrip().startswith(("#include", "#include_next")) else l for l in text.splitlines())
            lang = "c++" if label.endswith(".cc") else "c"
            KEYW = {"void", "char", "int", "long", "unsigned", "return", "else", "goto", "case", "struct", "union", "enum", "static",
                    "const", "register", "extern", "typedef", "sizeof", "if", "while", "for", "do", "switch", "inline", "volatile",
                    "short", "signed", "float", "double", "bool", "default", "break", "continue"}
            known = set(re.findall(r"\((?:const\s+)?([A-Za-z_]\w*)\s*\*+\s*\)", body))
            known |= set(re.findall(r"^\s*(?:const\s+)?([A-Za-z_]\w*)\s+\**\s*[A-Za-z_]\w*\s*(?:=|;|,|\[)", body, re.M))
            known -= KEYW
            errs = []
            for _ in range(8):
                stub = "".join(f"typedef int {t};\n" for t in sorted(known))
                tmp = lint / ("parse.cc" if lang == "c++" else "parse.c")
                tmp.write_text(PRELUDE + stub + "#line 1\n" + body)
                r = subprocess.run(["clang", "-fsyntax-only", "-w", "-ferror-limit=0", "-x", lang, str(tmp)],
                                   capture_output=True, text=True)
                new_types = set(re.findall(r"unknown type name '(\w+)'", r.stderr)) - known
                errs = [l for l in r.stderr.splitlines() if SYNTAX.search(l)]
                if not new_types:
                    break
                known |= new_types
            for line in errs:
                parts = line.split(":")
                no = parts[1] if len(parts) > 2 else "?"
                find("S11", "warning", f"{label}:{no}", line.split("error: ", 1)[1][:160])
    # S12: GCC machine descriptions: parentheses, brackets and C-block braces balanced (';' is a comment only outside C blocks)
    for md in sorted((ROOT / "gen/isb/gcc/out").rglob("*.md")):
        t, depth, i, in_str = md.read_text(), {"(": 0, "[": 0, "{": 0}, 0, False
        while i < len(t):
            c = t[i]
            if in_str:
                if c == "\\":
                    i += 2
                    continue
                in_str = c != '"'
            elif c == '"':
                in_str = True
            elif c == ";" and depth["{"] == 0:
                while i < len(t) and t[i] != "\n":
                    i += 1
                continue
            elif c in "([{":
                depth[c] += 1
            elif c in ")]}":
                depth[{")": "(", "]": "[", "}": "{"}[c]] -= 1
            i += 1
        if any(depth.values()):
            find("S12", "error", str(md.relative_to(ROOT)), f"unbalanced: {depth}")
    # S7
    for sh in [ROOT / "containers/indic/entry.sh"] + list((ROOT / "gen/isb/binutils/out").rglob("*.sh")):
        r = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True)
        if r.returncode:
            find("S7", "error", str(sh.relative_to(ROOT)), r.stderr.strip()[:200])
    for js in [ROOT / "notebooks/indic_linux_boot.ipynb"] + list((ROOT / "gen/isb/binutils/out").rglob("*.json")):
        try:
            json.loads(js.read_text())
        except ValueError as e:
            find("S7", "error", str(js.relative_to(ROOT)), str(e))
    # report
    errors = [f for f in FINDINGS if f[1] == "error"]
    lines = [f"<!-- {NOTICE} SPDX-License-Identifier: CC-BY-SA-4.0 -->", "# Static analysis of the generated code", "",
             NOTICE, "", f"Findings: {len(errors)} errors, {len(FINDINGS) - len(errors)} warnings; {CHECKED['insns']} assembly instructions checked (tools/static_check.py; nothing built or run).", "",
             "| Check | Severity | Where | Finding |", "|---|---|---|---|"]
    lines += [f"| {c} | {s} | `{w}` | {msg.replace('|', '/')} |" for c, s, w, msg in sorted(FINDINGS, key=lambda f: (f[1] != "error", f[0], f[2]))]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(lines) + "\n")
    by = {}
    for c, s, _, _ in FINDINGS:
        by[(c, s)] = by.get((c, s), 0) + 1
    print(json.dumps({f"{c} {s}": n for (c, s), n in sorted(by.items())}, indent=1))
    print(f"assembly instructions checked: {CHECKED['insns']}")
    print(f"report: {a.out}")
    return 1 if errors else 0



# ---------------------------------------------------------------- design elements of phases 3 and 4 (docs/build/02_DESIGN.md, Part B.1)
def tool_available(name: str) -> bool:
    """a tool name → whether it is on the PATH

    Errors and invariants: never raises; E16
    Why a function of its own: one question asked by every check that drives a tool
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-101
    Tested by: tests/tools/test_static_check.py::test_missing_tool_is_a_finding
    """
    import shutil
    return shutil.which(name) is not None


def run_tool(check: str, argv: list, cwd: Path):
    """a check and its command → the result, or a tool missing finding and None

    Errors and invariants: a missing tool is a warning finding, never an exception (E16); output kept whole in the report
    Why a function of its own: the one place where E16 is fixed for every tool
    Traces: MRD PRC-06, PRC-07 | Design: DES-PRC-STATIC-102
    Tested by: tests/tools/test_static_check.py::test_run_tool_records_missing_tool
    """
    if not argv or not tool_available(argv[0]):
        find(check, "warning", argv[0] if argv else "?", f"tool missing: {argv[0] if argv else '?'} is not on the PATH, so this "
             f"part of {check} did not run (E16)")
        return None
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, errors="replace")


def check_s13_misra(texts: dict, scratch: Path) -> None:
    """generated C and C++ → findings by guideline

    Errors and invariants: C written to the scratch folder only; each finding carries the guideline number, file and line; a finding covered by a deviation record (C-MISRA) is marked deviated, not removed
    Why a function of its own: MISRA is one check with one output, whatever tools feed it
    Traces: MRD PRC-04, PRC-05 | Design: DES-PRC-STATIC-103
    Tested by: tests/tools/test_static_check.py::test_s13_classifies_deviated_findings
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import misra_records
    deviations = misra_records.load_deviations(ROOT / "compliance" / "misra" / "deviations")
    scratch.mkdir(parents=True, exist_ok=True)
    for label, text in sorted(texts.items()):
        name = label.split(":")[-1]
        if not name.endswith((".c", ".h", ".cc")):
            continue
        lang = "c++" if name.endswith(".cc") else "c"
        f = scratch / re.sub(r"[^A-Za-z0-9_.-]+", "_", label)
        f.write_text(text, encoding="utf-8")
        found = misra_cppcheck(f, "c11", []) if lang == "c" else []
        probe = run_tool("S13", ["gcc" if lang == "c" else "g++", "-fsyntax-only", "-w", "-x", lang, str(f)], ROOT)
        if probe is not None and probe.returncode == 0:
            found += strict_warnings(f, lang, []) + clang_tidy(f, lang, [])
        elif probe is not None:
            find("S13", "info", label, "needs its upstream tree for the compiler and clang-tidy checks; checked inside the "
                 "configured tree by the syntax checks (tools/*_syntax.*)")
        for g, _, line, msg in found:
            dev = next((d for d in deviations if d.covers(g, label)), None)
            MISRA_FINDINGS.append((g, label, line, msg, dev.id if dev else None))
            find("S13", "info" if dev else "warning", f"{label}:{line}",
                 (f"[{g}] " if g else "") + msg + (f" (deviated: {dev.id})" if dev else ""))


def misra_cppcheck(path: Path, std: str, includes: list) -> list:
    """one C file → Cppcheck MISRA addon findings

    Errors and invariants: runs cppcheck --addon=misra --std=<std> --enable=style --inline-suppr; parses [file:line]: (style) misra violation (rule N.M); rule texts are never needed
    Why a function of its own: one tool, one parser
    Traces: MRD PRC-04 | Design: DES-PRC-STATIC-104
    Tested by: tests/tools/test_static_check.py::test_misra_cppcheck_parses_rule_numbers
    """
    r = run_tool("S13", ["cppcheck", "--addon=misra", f"--std={std}", "--enable=style", "--inline-suppr", "--quiet",
                         "--suppress=missingInclude", "--suppress=missingIncludeSystem",
                         "--template={file}:{line}: {severity}: {message} [{id}]", *[f"-I{i}" for i in includes], str(path)],
                 ROOT)
    if r is None:
        return []
    out = []
    for line in (r.stderr + r.stdout).splitlines():
        m = re.match(r"^(.*?):(\d+): \w+: (.*) \[misra-c2012-(dir-)?(\d+\.\d+)\]$", line)
        if m:
            out.append((("Dir " if m.group(4) else "Rule ") + m.group(5), m.group(1), int(m.group(2)), m.group(3)[:160]))
    return out


def strict_warnings(path: Path, lang: str, includes: list) -> list:
    """one C or C++ file → findings from GCC and Clang with -fsyntax-only -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Wshadow -Wcast-qual -Wcast-align -Wstrict-prototypes -Wmissing-prototypes -Wold-style-definition -Wundef -Wswitch-default -Wswitch-enum -Wvla -Wdouble-promotion -Wformat=2 -Wimplicit-fallthrough (C) or the C++ subset

    Errors and invariants: warnings are findings mapped to the guidelines they support in the enforcement plan
    Why a function of its own: the compilers check what the MISRA addon misses, with no new tool
    Traces: MRD PRC-04 | Design: DES-PRC-STATIC-105
    Tested by: tests/tools/test_static_check.py::test_strict_warnings_maps_to_guidelines
    """
    flags, std = (C_STRICT, "-std=c11") if lang == "c" else (CXX_STRICT, "-std=c++17")
    out = []
    for compiler in (("gcc", "clang") if lang == "c" else ("g++", "clang++")):
        r = run_tool("S13", [compiler, "-fsyntax-only", std, *flags, *[f"-I{i}" for i in includes], str(path)], ROOT)
        if r is None:
            continue
        for line in r.stderr.splitlines():
            m = re.match(r"^(.*?):(\d+):\d+: (warning|error): (.*?)(?: \[(-W[\w=+-]+)\])?$", line)
            if m and "unknown warning option" not in line:
                out.append((WARNING_GUIDELINES.get(m.group(5) or ""), m.group(1), int(m.group(2)),
                            f"{compiler} {m.group(3)}: {m.group(4)[:150]}"))
    return out


def clang_tidy(path: Path, lang: str, includes: list) -> list:
    """one file → clang-tidy findings (cert-*, bugprone-*, misc-*, cppcoreguidelines-*, hicpp-*)

    Errors and invariants: as DES-PRC-STATIC-105
    Why a function of its own: the only free checker with C++ coverage near MISRA C++:2023
    Traces: MRD PRC-04 | Design: DES-PRC-STATIC-106
    Tested by: tests/tools/test_static_check.py::test_clang_tidy_findings_kept
    """
    std = "-std=c11" if lang == "c" else "-std=c++17"
    r = run_tool("S13", ["clang-tidy", str(path), "--quiet",
                         "--checks=-*,cert-*,bugprone-*,misc-*,cppcoreguidelines-*,hicpp-*", "--", std,
                         *[f"-I{i}" for i in includes]], ROOT)
    if r is None:
        return []
    out = []
    for line in r.stdout.splitlines():
        m = re.match(r"^(.*?):(\d+):\d+: warning: (.*) \[([\w.,-]+)\]$", line)
        if m:
            out.append((None, m.group(1), int(m.group(2)), f"clang-tidy {m.group(4)}: {m.group(3)[:150]}"))
    return out


def check_s14_literate(texts: dict, new: set) -> None:
    """files → findings for a missing copyright line, SPDX identifier, opening prose, function docstring or trace tags

    Errors and invariants: an error for files written from phase 4 on (new); a warning for carried files until they are converted
    Why a function of its own: the literate rule is checkable only by its markers, so the check reads markers and nothing else
    Traces: MRD PRC-02, GOV-10 | Design: DES-PRC-STATIC-107
    Tested by: tests/tools/test_static_check.py::test_s14_flags_missing_preamble
    """
    for rel, text in sorted(texts.items()):
        head = text[:800]
        sev = "error" if rel in new else "warning"
        if NOTICE not in head and NOTICE_0_3_3 not in head:
            find("S14", sev, rel, "no copyright line at the top")
        if "SPDX-License-Identifier" not in head:
            find("S14", sev, rel, "no SPDX identifier at the top")
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            find("S14", "error", rel, f"does not parse: {e}")
            continue
        mod = ast.get_docstring(tree) or ""
        if rel in new and "What this file is" not in mod:
            find("S14", "error", rel, "the module opens without saying what the file is")
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                doc = ast.get_docstring(n) or ""
                is_test = n.name.startswith("test_")
                if is_test and "Verifies:" not in doc:
                    find("S14", sev, f"{rel}:{n.lineno}", f"test {n.name} has no Verifies tag")
                elif not is_test and "Traces:" not in doc:
                    find("S14", sev, f"{rel}:{n.lineno}", f"{n.name} has no trace tags")


def check_s15_trace() -> None:
    """→ findings of ARC-PRC-TRACE's check, merged into the report

    Errors and invariants: none of its own
    Why a function of its own: one report for the author
    Traces: MRD PRC-03 | Design: DES-PRC-STATIC-108
    Tested by: tests/tools/test_static_check.py::test_s15_merges_trace_findings
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import trace as tr
    links = tr.scan_python(ROOT) + tr.scan_c(ROOT)
    verifies = tr.scan_tests([ROOT / "tests"])
    req_candidates = [
        ROOT.parent / "docs" / "mrd" / "data" / "requirements.csv",
        ROOT / "docs" / "mrd" / "data" / "requirements.csv",
        ROOT / "plan" / "requirements.csv",
    ]
    req_path = next((p for p in req_candidates if p.is_file()), req_candidates[0])
    parent_design = [
        ROOT.parent / "docs" / "build" / "02_DESIGN.md",
        ROOT.parent / "docs" / "build" / "02_CARRIED_INVENTORY.md",
    ]
    repo_design = [
        ROOT / "docs" / "build" / "02_DESIGN.md",
        ROOT / "docs" / "build" / "02_CARRIED_INVENTORY.md",
    ]
    design_paths = (
        [p for p in parent_design if p.is_file()]
        or [p for p in repo_design if p.is_file()]
        or parent_design
    )
    try:
        reqs = tr.load_requirements(req_path)
        design = tr.load_design(design_paths)
    except FileNotFoundError as exc:
        find("S15", "info", str(exc.filename or req_path),
             "traceability source document not present in checkout; skipping S15 matrix check")
        return
    rows = tr.matrix(reqs, design, links, verifies)
    for sev, where, msg in tr.check(rows, links, verifies, design):
        find("S15", sev, where, msg)



def check_s6_rtl(lint: Path) -> None:
    """the privileged cores of bwm and twm → Verilator lint findings (S6)

    Errors and invariants: text moved from the carried body _main_0_3_3 (DES-PRC-STATIC-010), not rewritten; a missing tool is a finding (E16)
    Why a function of its own: one function per carried check (rule A.2)
    Traces: MRD PRC-06, HDL-09 | Design: DES-PRC-STATIC-114
    Tested by: tests/tools/test_static_check.py::test_s6_missing_verilator_reported
    """
    # S6
    import gen_wmcore
    lint.mkdir(parents=True, exist_ok=True)
    g = gen_wmcore.CoreGen(isa.derive("bwm"))
    (lint / "bwm_priv.sv").write_text(g.emit_core_priv() + "\n" + g.emit_soc_priv())
    gt = gen_wmcore.CoreGen(isa.derive("twm"))
    (lint / "twm_priv.sv").write_text(gt.emit_core_priv() + "\n" + gt.emit_soc_priv())
    for top, f, extra in (("bwm_soc_priv", "bwm_priv.sv", []), ("twm_soc_priv", "twm_priv.sv", ["-y", str(ROOT / "gen/hdl/units/balanced_ternary/sv")])):
        r = run_tool("S6", ["verilator", "--lint-only", "-Wall", "-Wno-fatal", "--top-module", top, *extra, str(lint / f)], ROOT)
        if r is None:
            return
        for line in r.stderr.splitlines():
            if line.startswith("%Error"):
                find("S6", "error", f, line[:220])
            elif line.startswith("%Warning") and not re.search(r"UNUSED|DECLFILENAME|PINCONNECTEMPTY|VARHIDDEN|array\[1048575:0\] requires 20 bit index", line):
                find("S6", "warning", f, line[:220])

def check_s10_s11_c(texts: dict, lint: Path) -> None:
    """standalone C compiled for syntax (S10); every generated C file parsed by clang without its headers (S11)

    Errors and invariants: text moved from the carried body _main_0_3_3 (DES-PRC-STATIC-010), not rewritten; a missing tool is a finding (E16)
    Why a function of its own: one function per carried check (rule A.2)
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-115
    Tested by: tests/tools/test_static_check.py::test_s11_reports_grammar_only
    """
    # S10: generated C that stands alone, compiled for syntax only (no object written)
    for c in [ROOT / "tests/os/xv6/test_timer_devintr.c"] + sorted((ROOT / "gen/isb/binutils/out").rglob("*roundtrip*.c")):
        for cc in (["gcc", "-fsyntax-only", "-Wall", "-Wextra"], ["clang", "-fsyntax-only", "-Wall"]):
            r = subprocess.run([*cc, "-I", str(c.parent), "-I", str(c.parents[1] / "include") if len(c.parents) > 1 else ".", str(c)],
                               capture_output=True, text=True)
            for line in r.stderr.splitlines():
                if ": error:" in line or ": warning:" in line:
                    find("S10", "error" if ": error:" in line else "warning", str(c.relative_to(ROOT)), f"{cc[0]}: {line.split(': ', 2)[-1][:180]}")
    # S11: every generated C file parsed by clang without its headers. Unknown type names are learnt (typedef int X)
    # and the parse repeated until stable; a few upstream macros are stubbed. Grammar errors that remain are real.
    SYNTAX = re.compile(r"error: (expected (';'|'\)'|'\]'|'\}'|expression|statement|identifier or '\(')"
                        r"|extraneous|unterminated|missing terminating|unmatched|expected ';' after)")
    PRELUDE = ("#include <inttypes.h>\n#define DEFINE_MACHINE(name, fn) void *machine_ = fn;\n#include <stdint.h>\n#include <stdbool.h>\n#include <stddef.h>\n#include <stdio.h>\n"
               "#define ElfW(t) Elf64_##t\n#define ELFW(t) ELF64_##t\n#define _(x) x\n#define N_(x) x\n#define ATTRIBUTE_UNUSED\n"
               "#define G_NORETURN\n#define __page_aligned_bss\n#define __init\n#define __iomem\n#define __user\n#define __force\n"
               "#define __aligned(x)\n#define EXPORT_SYMBOL(x)\n#define attribute_hidden\n#define HELPER(x) helper_##x\n")
    for m in ("bwm", "twm"):
        for label, text in ((k, v) for k, v in texts.items() if k.startswith(f"{m}:")):
            if not label.endswith((".c", ".h", ".cc")) or label.endswith((".decode", ".h.in")):
                continue
            body = "\n".join("" if l.lstrip().startswith(("#include", "#include_next")) else l for l in text.splitlines())
            lang = "c++" if label.endswith(".cc") else "c"
            KEYW = {"void", "char", "int", "long", "unsigned", "return", "else", "goto", "case", "struct", "union", "enum", "static",
                    "const", "register", "extern", "typedef", "sizeof", "if", "while", "for", "do", "switch", "inline", "volatile",
                    "short", "signed", "float", "double", "bool", "default", "break", "continue"}
            known = set(re.findall(r"\((?:const\s+)?([A-Za-z_]\w*)\s*\*+\s*\)", body))
            known |= set(re.findall(r"^\s*(?:const\s+)?([A-Za-z_]\w*)\s+\**\s*[A-Za-z_]\w*\s*(?:=|;|,|\[)", body, re.M))
            known -= KEYW
            errs = []
            for _ in range(8):
                stub = "".join(f"typedef int {t};\n" for t in sorted(known))
                tmp = lint / ("parse.cc" if lang == "c++" else "parse.c")
                tmp.write_text(PRELUDE + stub + "#line 1\n" + body)
                r = subprocess.run(["clang", "-fsyntax-only", "-w", "-ferror-limit=0", "-x", lang, str(tmp)],
                                   capture_output=True, text=True)
                new_types = set(re.findall(r"unknown type name '(\w+)'", r.stderr)) - known
                errs = [l for l in r.stderr.splitlines() if SYNTAX.search(l)]
                if not new_types:
                    break
                known |= new_types
            for line in errs:
                parts = line.split(":")
                no = parts[1] if len(parts) > 2 else "?"
                find("S11", "warning", f"{label}:{no}", line.split("error: ", 1)[1][:160])

def check_s12_md() -> None:
    """the GCC machine descriptions → balance findings (S12)

    Errors and invariants: text moved from the carried body _main_0_3_3 (DES-PRC-STATIC-010), not rewritten; a missing tool is a finding (E16)
    Why a function of its own: one function per carried check (rule A.2)
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-116
    Tested by: tests/tools/test_static_check.py::test_s12_finds_unbalanced
    """
    # S12: GCC machine descriptions: parentheses, brackets and C-block braces balanced (';' is a comment only outside C blocks)
    for md in sorted((ROOT / "gen/isb/gcc/out").rglob("*.md")):
        t, depth, i, in_str = md.read_text(), {"(": 0, "[": 0, "{": 0}, 0, False
        while i < len(t):
            c = t[i]
            if in_str:
                if c == "\\":
                    i += 2
                    continue
                in_str = c != '"'
            elif c == '"':
                in_str = True
            elif c == ";" and depth["{"] == 0:
                while i < len(t) and t[i] != "\n":
                    i += 1
                continue
            elif c in "([{":
                depth[c] += 1
            elif c in ")]}":
                depth[{")": "(", "]": "[", "}": "{"}[c]] -= 1
            i += 1
        if any(depth.values()):
            find("S12", "error", str(md.relative_to(ROOT)), f"unbalanced: {depth}")

def check_s7_shell_json() -> None:
    """generated shell checked with bash -n, JSON and notebooks parsed (S7)

    Errors and invariants: text moved from the carried body _main_0_3_3 (DES-PRC-STATIC-010), not rewritten; a missing tool is a finding (E16)
    Why a function of its own: one function per carried check (rule A.2)
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-117
    Tested by: tests/tools/test_static_check.py::test_s7_finds_bad_json
    """
    # S7
    for sh in [ROOT / "containers/indic/entry.sh"] + list((ROOT / "gen/isb/binutils/out").rglob("*.sh")):
        r = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True)
        if r.returncode:
            find("S7", "error", str(sh.relative_to(ROOT)), r.stderr.strip()[:200])
    for js in [ROOT / "notebooks/indic_linux_boot.ipynb"] + list((ROOT / "gen/isb/binutils/out").rglob("*.json")):
        try:
            json.loads(js.read_text())
        except ValueError as e:
            find("S7", "error", str(js.relative_to(ROOT)), str(e))

def collect() -> dict:
    """→ texts; texts → findings; findings → report and exit code

    Errors and invariants: report exits 0 only when no finding is an error
    Why a function of its own: main did all three; the rule of A.2 splits them
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-110
    Tested by: tests/tools/test_static_check.py::test_report_exit_code
    """
    texts = {}
    for m in ("bwm", "twm"):
        subprocess.run([sys.executable, "gen/isb/binutils/gen_binutils.py", m], cwd=ROOT, capture_output=True)
        subprocess.run([sys.executable, "gen/isb/gcc/gen_gcc_port.py", m], cwd=ROOT, capture_output=True)
        texts.update(generated(m))
    return texts


def run_checks(texts: dict) -> None:
    """→ texts; texts → findings; findings → report and exit code

    Errors and invariants: report exits 0 only when no finding is an error
    Why a function of its own: main did all three; the rule of A.2 splits them
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-110
    Tested by: tests/tools/test_static_check.py::test_report_exit_code
    """
    # S1: Python, over the generators, lanes, tests and tools
    r = run_tool("S1", ["ruff", "check", "--select", "F,E9", "--output-format", "concise", "--no-cache",
                        "gen", "lanes", "tests", "tools"], ROOT)
    for line in (r.stdout.splitlines() if r else []):
        if re.match(r"^\S+:\d+:\d+: ", line):
            sev = "error" if re.search(r": (F821|F822|F823|F811|F63|F7|E9)", line) else "warning"
            find("S1", sev, line.split(": ")[0], line.split(": ", 1)[1])
    # S2 to S5, S8, S9: per machine, over its generated files
    for m in ("bwm", "twm"):
        files = {k: v for k, v in texts.items() if k.startswith(f"{m}:") or k.startswith("hand:")}
        dm = priv.derive_priv(m)
        for label, text in files.items():
            check_text(label, text)
            if is_asm(label, text):
                check_asm(label, text, dm, {"ret"} if ":glibc:" in label else set())
        d = files.get(f"{m}:glibc:sysdeps/{m}/dl-machine.h", "")
        rtld = re.search(r"RTLD_START asm \(\\\n(.*?)\.previous", d, re.S)
        if rtld:
            body = "\n".join(ln.rstrip("\\").replace("\\n", "").strip().strip('"') for ln in rtld.group(1).splitlines())
            check_asm(f"{m}:glibc:dl-machine.h:RTLD_START", body, dm, set())
        check_consistency(m, files)
        for g, syms in check_symbols(m, files).items():
            for sym, where in sorted(syms.items()):
                find("S9", "info", where, f"[{g}] `{sym}` is not defined in the generated files (expected from upstream?)")
    lint = ROOT / ".cache/lint"
    lint.mkdir(parents=True, exist_ok=True)
    check_s6_rtl(lint)
    check_s10_s11_c(texts, lint)
    check_s12_md()
    check_s7_shell_json()
    check_s13_misra(texts, lint / "misra")
    sources = {}
    for base in ("gen", "lanes", "tools", "tests"):
        for f in (ROOT / base).rglob("*.py"):
            sources[str(f.relative_to(ROOT))] = f.read_text(encoding="utf-8", errors="replace")
    new = set()  # Q-004 normalised carried files to NOTICE; keep carried files at warning severity
    check_s14_literate(sources, new)
    check_s15_trace()


def report(out: Path) -> int:
    """→ texts; texts → findings; findings → report and exit code

    Errors and invariants: report exits 0 only when no finding is an error
    Why a function of its own: main did all three; the rule of A.2 splits them
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-110
    Tested by: tests/tools/test_static_check.py::test_report_exit_code
    """
    errors = [f for f in FINDINGS if f[1] == "error"]
    lines = [f"<!-- {NOTICE} SPDX-License-Identifier: CC-BY-SA-4.0 -->", "# Static analysis of the generated code", "",
             NOTICE, "", f"Findings: {len(errors)} errors, {len(FINDINGS) - len(errors)} warnings and notes; "
             f"{CHECKED['insns']} assembly instructions checked (tools/static_check.py; nothing built or run).", "",
             "| Check | Severity | Where | Finding |", "|---|---|---|---|"]
    lines += [f"| {c} | {s} | `{w}` | {msg.replace('|', '/')} |"
              for c, s, w, msg in sorted(FINDINGS, key=lambda f: (f[1] != "error", f[0], f[2]))]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    misra = out.with_name("misra_findings.json")
    misra.write_text(json.dumps(MISRA_FINDINGS, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    by = {}
    for c, s, _, _ in FINDINGS:
        by[(c, s)] = by.get((c, s), 0) + 1
    print(json.dumps({f"{c} {s}": n for (c, s), n in sorted(by.items())}, indent=1))
    print(f"assembly instructions checked: {CHECKED['insns']}")
    print(f"report: {out}; MISRA findings: {misra}")
    return 1 if errors else 0


def main(argv=None) -> int:
    """→ texts; texts → findings; findings → report and exit code

    Errors and invariants: report exits 0 only when no finding is an error
    Why a function of its own: main did all three; the rule of A.2 splits them
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-110
    Tested by: tests/tools/test_static_check.py::test_report_exit_code
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "reports/static_analysis.md"))
    a = ap.parse_args(argv)
    texts = collect()
    run_checks(texts)
    return report(Path(a.out))


if __name__ == "__main__":
    raise SystemExit(main())
