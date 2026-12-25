# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the syntax-only check of the generated binutils port of one word machine against the real
headers of the pinned binutils 2.47. The header insertions the generator specifies are applied to copies; nothing is
compiled to an object or run.

How: the pinned tree comes from tools/upstream.py and is never written to. The headers binutils generates (bfd.h,
the config.h of bfd, opcodes and gas) come from a configure of that tree for a target it already knows (riscv64-elf),
made once in the lint folder; only bfd.h is made, nothing is compiled.

Changed in phase 5 (E19, DES-PRC-STATIC-113): every path was absolute in the earlier container (<HOST_PATH>) and
the trees were local copies; now the source is the pin and the folders are derived from this file's place.
What must not go in it: any write into the pinned tree; any absolute path of one machine.
Usage: python3 -I tools/binutils_syntax.py <machine>      (REPSYNTH_LINT overrides the lint folder, .cache/lint)
Traces: MRD PRC-06 | Design: DES-PRC-STATIC-113
Tested by: tests/tools/test_upstream.py::test_scripts_read_pins
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

m = sys.argv[1]
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "tools"))
import upstream  # found from this file's place, after the path is set
SRC = upstream.tree("binutils")
LINT = Path(os.environ.get("REPSYNTH_LINT", R / ".cache" / "lint"))
BLD = LINT / "binutils-build"
OUT = R / "gen/isb/binutils/out" / m
B = LINT / f"bu-{m}"
if not (BLD / "bfd/bfd.h").exists():
    # the generated headers, once: configure for a target the pinned tree knows, configure the three directories,
    # make bfd.h; a failure is reported with its log and stops the check
    BLD.mkdir(parents=True, exist_ok=True)
    for cmd in ([str(SRC / "configure"), "--target=riscv64-elf", "--disable-nls", "--disable-werror", "--disable-gdb",
                 "--disable-gdbserver", "--disable-sim", "--disable-gprofng"],
                ["make", "configure-bfd", "configure-opcodes", "configure-gas"],
                ["make", "-C", "bfd", "bfd.h"]):
        r = subprocess.run(cmd, cwd=BLD, capture_output=True, text=True, check=False)
        (BLD / "prepare.log").open("a").write("$ " + " ".join(cmd) + "\n" + r.stdout + r.stderr)
        if r.returncode:
            sys.exit(f"preparing the binutils headers failed at {cmd[0]} {cmd[1]}; see {BLD / 'prepare.log'}")
if B.exists():
    shutil.rmtree(B)   # this check's own scratch copies of four headers, made again on each run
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
