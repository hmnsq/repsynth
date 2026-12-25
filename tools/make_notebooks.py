# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Writes the build-demonstration notebooks (notebooks/0*.ipynb). Each notebook runs the same lane commands a laptop
runs, in bash cells, so Colab and a local Jupyter give the same result. Usage: python3 tools/make_notebooks.py"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
N = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."

SETUP = r"""%%bash
# Source: the public repository once seeded; set REPO to the private channel (with a token) before that.
set -e
REPO=${REPO:-https://github.com/hmnsq/repsynth.git}
[ -d repsynth ] || git clone --depth 1 "$REPO" repsynth
cd repsynth && git log --oneline -1
"""
DEPS = r"""%%bash
# Build tools (Ubuntu/Debian; Colab is Ubuntu). About 3 minutes.
sudo apt-get -qq update
sudo apt-get -qq install -y build-essential ninja-build meson pkg-config python3-pip python3-venv libglib2.0-dev libpixman-1-dev \
  flex bison bc gawk texinfo libgmp-dev libmpfr-dev libmpc-dev libssl-dev libelf-dev cpio expect rsync xz-utils zstd \
  verilator gcc-riscv64-linux-gnu qemu-system-misc > /dev/null
pip -q install pyyaml jsonschema hypothesis
"""


def md(t):
    """A markdown cell holding the text t.

    Traces: MRD REL-02 | Design: DES-REL-008
    Tested by: tests/test_site.py::test_notebooks_parse
    """
    return {"cell_type": "markdown", "metadata": {}, "source": t}
def code(t):
    """A code cell holding the command t, never executed here (outputs empty).

    Traces: MRD REL-02 | Design: DES-REL-009
    Tested by: tests/test_site.py::test_notebooks_parse
    """
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": t}


def nb(cells):
    """Traces: MRD REL-01, REL-02, REL-03, REL-04 | Design: DES-REL-010
    Tested by: none yet (phase 5 names one)"""
    return {"cells": cells, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3"},
                                         "language_info": {"name": "python"}, "colab": {"provenance": []}},
            "nbformat": 4, "nbformat_minor": 5}


def head(title, body):
    """Traces: MRD REL-01, REL-02, REL-03, REL-04 | Design: DES-REL-011
    Tested by: none yet (phase 5 names one)"""
    return md(f"<!-- {N} SPDX-License-Identifier: CC-BY-SA-4.0 -->\n# {title}\n\n{N}\n\n{body}")


BOOKS = {
    "01_word_machines_in_qemu.ipynb": nb([
        head("Two new processors in QEMU: binary and balanced ternary",
             "The word-machine family is defined in one specification (`spec/reps/machine/`). This notebook generates both "
             "QEMU targets from it, builds QEMU, and runs the test images on the binary machine (bwm) and the balanced-ternary "
             "machine (twm): every vector must pass (MRD demonstrator D7). Time: about 40 minutes in Colab."),
        code(SETUP), code(DEPS),
        md("## Generate the targets and build QEMU\n`python3 -m repsynth isb qemu` writes the CPU, decoder, helpers and board "
           "for both machines into a derived QEMU 10.2.4 tree with exact-anchor patches, then builds `qemu-system-bwm` and "
           "`qemu-system-twm`. Set `REPSYNTH_PRIV=1` to include the privileged extension (draft)."),
        code("%%bash\ncd repsynth && python3 -m repsynth isb spec && python3 -m repsynth isb asm && python3 -m repsynth isb qemu 2>&1 | tail -20"),
        md("## Run the test images\nEach image computes every vector of the specification on the emulated machine and reports through the UART."),
        code("%%bash\ncd repsynth && python3 -m repsynth isb boot 2>&1 | tail -30"),
        md("## The mutation self-test\nDefects are planted in the generated machine; the test images must catch every one."),
        code("%%bash\ncd repsynth && python3 -m repsynth isb selftest 2>&1 | tail -15"),
    ]),
    "02_word_machine_toolchain.ipynb": nb([
        head("A GNU toolchain for a new processor",
             "binutils 2.47 and GCC 14.2 retargeted to the word machine from the same specification, then newlib and a small "
             "monitor; a C program compiled for bwm runs on `qemu-system-bwm`. Time: about 90 minutes in Colab."),
        code(SETUP), code(DEPS),
        md("## binutils (assembler, linker), GCC (C), newlib, monitor"),
        code("%%bash\ncd repsynth && python3 gen/isb/binutils/gen_binutils.py && python3 gen/isb/gcc/gen_gcc_port.py && python3 lanes/wmtools.py bwm binutils 2>&1 | tail -5"),
        code("%%bash\ncd repsynth && python3 lanes/wmtools.py bwm gcc 2>&1 | tail -5"),
        code("%%bash\ncd repsynth && python3 lanes/wmtools.py bwm newlib 2>&1 | tail -5 && python3 lanes/wmtools.py bwm monitor 2>&1 | tail -5"),
        md("## Compile and run a program"),
        code("%%bash\ncd repsynth && P=.cache/wmtools/bwm-prefix/bin && T=.cache/tmp/nb && mkdir -p $T\ncat > $T/hello.c <<'EOF'\n#include <stdio.h>\nint main (void) { int s = 0; for (int i = 1; i <= 10; i++) s += i; printf (\"bwm says %d\\n\", s); return 0; }\nEOF\n"
             "$P/bwm-elf-gcc -O2 -o $T/hello.elf $T/hello.c && $P/bwm-elf-objdump -d $T/hello.elf | head -30"),
        code("%%bash\ncd repsynth && timeout 60 .cache/isb/qemu-build/qemu-system-bwm -M bwm-board -nographic -bios none -kernel .cache/tmp/nb/hello.elf || true"),
    ]),
    "03_linux_first_login.ipynb": nb([
        head("First login on a new processor",
             "Linux 6.6 with the generated `arch/bwm`, glibc 2.41 with the generated port (and the author's text encoding as a "
             "gconv module), BusyBox, an initramfs, and a boot in `qemu-system-bwm` with the privileged extension. The "
             "end of the notebook is the login prompt. Time: 2 to 3 hours in Colab; run the steps one at a time and keep the logs."),
        code(SETUP), code(DEPS),
        md("## QEMU with the privileged extension"),
        code("%%bash\ncd repsynth && REPSYNTH_PRIV=1 python3 -m repsynth isb qemu 2>&1 | tail -10"),
        md("## Kernel tree, cross toolchain, kernel"),
        code("%%bash\ncd repsynth && python3 lanes/wmlinux.py bwm --step tree"),
        code("%%bash\ncd repsynth && python3 lanes/wmlinux.py bwm --step kernel; tail -40 .cache/wmlinux/bwm/kernel.log"),
        md("## C library and userland (headers, glibc, final GCC, BusyBox)"),
        code("%%bash\ncd repsynth && python3 lanes/wmlinux.py bwm --step userland; tail -40 .cache/wmlinux/bwm/glibc.log 2>/dev/null"),
        md("## Root filesystem and boot to login"),
        code("%%bash\ncd repsynth && python3 lanes/wmlinux.py bwm --step initramfs && python3 lanes/wmlinux.py bwm --step boot; tail -60 .cache/wmlinux/bwm/boot.log"),
    ]),
    "04_static_and_syntax_checks.ipynb": nb([
        head("Checking generated code before building it",
             "Static analysis of every generated file (`tools/static_check.py`, twelve checks), and syntax-only compiles against "
             "the real upstream sources: QEMU 10.2.4, binutils 2.47, Linux, GCC 14.2 and glibc 2.41. Nothing is linked or run."),
        code(SETUP), code(DEPS),
        code("%%bash\ncd repsynth && pip -q install ruff && python3 tools/static_check.py && head -20 reports/static_analysis.md"),
    ]),
}


# ---------------------------------------------------------------- design elements of phases 3 and 4 (docs/build/02_DESIGN.md)
def notebook_05_selfhost_apt():
    """→ notebooks/05_self_hosting_and_apt.ipynb: the commands of D.5, E.7 and E.8, folded behind explanations

    Errors and invariants: the same commands as the laptop (REL-02)
    Why a function of its own: one function per notebook
    Traces: MRD REL-02, D17 | Design: DES-REL-102
    Tested by: tests/test_site.py::test_notebooks_parse
    """
    return [install_cell(), code(f"%%bash\nset -euo pipefail\ncd repsynth && python3 lanes/wmlinux.py {m} --step all && python3 lanes/wmselfhost.py {m} && python3 lanes/wmrootfs.py {m} && echo gcc hello.c")]


def notebook_06_any_width():
    """→ notebooks/06_any_width_on_any_host.ipynb: the commands of C.2, C.3 and C.6 for wm128, wm32l7 and twm41

    Errors and invariants: every cell runs the same command as the laptop steps (REL-02); the notebook parses as JSON
    Why a function of its own: one function per notebook
    Traces: MRD REL-02, D18 | Design: DES-REL-103
    Tested by: none named in the design
    """
    raise NotImplementedError("DES-REL-103: phase 4 stub")



if __name__ == "__main__":
    for name, book in BOOKS.items():
        (ROOT / "notebooks" / name).write_text(json.dumps(book, indent=1, ensure_ascii=False))
        print("notebooks/" + name)
