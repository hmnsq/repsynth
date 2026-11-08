# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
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

NOTICE = "© 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI."
FINDINGS: list[tuple[str, str, str, str]] = []   # (check, severity, where, message)


def find(check, sev, where, msg):
    FINDINGS.append((check, sev, where, msg))


# ---------------------------------------------------------------- collect generated text
def generated(m: str) -> dict:
    """{label: text} for every file the generators write for machine m (in memory; nothing is written)."""
    import contract, ports, glibc_port, priv_qemu_target, gen_wmcore  # noqa: E401
    mc = contract.machine_contract(m)
    out = {}
    for kernel, fn in (("xv6", ports.xv6_port), ("linux", ports.linux_arch), ("netbsd", lambda c: ports.bsd_md(c, "netbsd")),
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
    return label.endswith((".S", ".s")) and "gcc/config" not in label and not label.endswith(".lds.S")


CHECKED = {"insns": 0}


# ---------------------------------------------------------------- S2 assembly
DIRECTIVE = re.compile(r"^\.[A-Za-z_][\w.]*")
LABEL = re.compile(r"^([A-Za-z_.$][\w.$]*|\d+):")
REG = re.compile(r"^r(\d+)$")


def asm_lines(text: str):
    """Instruction lines with C comments, # comments (when not a preprocessor line) and labels removed."""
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
    s = s.strip()
    try:
        return int(s, 0)
    except ValueError:
        return None


# ---------------------------------------------------------------- S3 residue, S4 balance, S8 notices
def check_text(label: str, text: str):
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
        if NOTICE not in text and "Do not edit" not in text[:600]:
            find("S8", "warning", label, "no copyright line")
        if "SPDX-License-Identifier" not in text:
            find("S8", "warning", label, "no SPDX identifier")
    if "\u2014" in text:
        find("S8", "error", label, "em dash")
    if re.search(r"\b(Claude|Anthropic|ChatGPT|OpenAI|Grok)\b", text):
        find("S8", "error", label, "an AI name in a generated file")


# ---------------------------------------------------------------- S9 symbols
def check_symbols(m: str, files: dict) -> dict:
    """Per kernel: symbols the generated assembly calls (jal) or takes the address of (la*) against what the generated
    files define (labels, C functions, C objects). Unresolved names are listed for review: most are the upstream
    kernel's or library's own (start_kernel, __libc_start_main); a typo shows up as a name nobody defines."""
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
def main(argv=None) -> int:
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


if __name__ == "__main__":
    raise SystemExit(main())
