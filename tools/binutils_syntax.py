# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Syntax-only check of the generated binutils port of one word machine against binutils 2.47's real headers.
The header insertions the generator specifies are applied to copies; nothing is compiled to an object or run."""
import json, re, shutil, subprocess, sys
from pathlib import Path
m = sys.argv[1]
R = Path("/home/user/build/repsynth"); C = R / ".cache"; SRC = C / "binutils-derived"; BLD = C / "binutils-build"
OUT = R / "gen/isb/binutils/out" / m
B = C / f"lint/bu-{m}"
shutil.rmtree(B, ignore_errors=True)
copies = {"bfd/bfd-in2.h": BLD / "bfd/bfd.h", "bfd/libbfd.h": SRC / "bfd/libbfd.h", "include/elf/common.h": SRC / "include/elf/common.h",
          "opcodes/disassemble.h": SRC / "opcodes/disassemble.h"}
dest = {"bfd/bfd-in2.h": B / "bfd/bfd.h", "bfd/libbfd.h": B / "bfd/libbfd.h", "include/elf/common.h": B / "include/elf/common.h",
        "opcodes/disassemble.h": B / "opcodes/disassemble.h"}
for k, src in copies.items():
    dest[k].parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dest[k])
for ins in json.loads((OUT / "patches.json").read_text())["insertions"]:
    if ins["file"] in dest:
        p = dest[ins["file"]]
        lines = p.read_text().splitlines(keepends=True)
        hits = [i for i, l in enumerate(lines) if re.search(ins["after"], l)]
        if not hits:
            print(f"ANCHOR MISSING in {ins['file']}: {ins['after']}")
            continue
        lines.insert(hits[0] + 1, ins["line"] + "\n")
        p.write_text("".join(lines))
(B / "gas").mkdir(parents=True, exist_ok=True)
(B / "gas/targ-cpu.h").write_text(f'#include "tc-{m}.h"\n')
(B / "gas/obj-format.h").write_text('#include "obj-elf.h"\n')
(B / "gas/targ-env.h").write_text('#include "te-generic.h"\n')
inc_common = ["-I", str(B / "include"), "-I", str(OUT / "include"), "-I", str(SRC / "include")]
jobs = {
    "bfd": (["-DHAVE_CONFIG_H", "-I", str(B / "bfd"), "-I", str(BLD / "bfd"), "-I", str(SRC / "bfd")] + inc_common,
            [OUT / f"bfd/elf32-{m}.c", OUT / f"bfd/elf64-{m}.c", OUT / f"bfd/cpu-{m}.c"]),
    "opcodes": (["-DHAVE_CONFIG_H", "-I", str(B / "opcodes"), "-I", str(BLD / "opcodes"), "-I", str(SRC / "opcodes"),
                 "-I", str(B / "bfd"), "-I", str(BLD / "bfd"), "-I", str(SRC / "bfd")] + inc_common,
                [OUT / f"opcodes/{m}-opc.c", OUT / f"opcodes/{m}-dis.c"]),
    "gas": (["-DHAVE_CONFIG_H", "-I", str(SRC), "-I", str(B / "gas"), "-I", str(OUT / "gas/config"), "-I", str(BLD / "gas"), "-I", str(SRC / "gas"),
             "-I", str(SRC / "gas/config"), "-I", str(B / "bfd"), "-I", str(BLD / "bfd"), "-I", str(SRC / "bfd")] + inc_common,
            [OUT / f"gas/config/tc-{m}.c"]),
}
for name, (flags, files) in jobs.items():
    for f in files:
        r = subprocess.run(["gcc", "-fsyntax-only", "-Wall", "-Wno-unused-function", *flags, str(f)], capture_output=True, text=True)
        lines = [l for l in r.stderr.splitlines() if " error: " in l or " warning: " in l]
        print(f"=== {f.relative_to(OUT)}: {sum(' error: ' in l for l in lines)} errors, {sum(' warning: ' in l for l in lines)} warnings")
        for l in lines[:25]:
            print("   ", l.replace(str(OUT) + "/", "").replace(str(SRC) + "/", "SRC/")[:230])
