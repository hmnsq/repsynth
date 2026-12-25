# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of DES-WM-QEMU-105, DES-WM-QEMU-106, and DES-WM-QEMU-107."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import priv  # noqa: E402
import priv_qemu  # noqa: E402
import priv_qemu_target  # noqa: E402

MACHINES = ("bwm", "twm")


def _extract_trap_enter(p: dict) -> str:
    n = p["name"]
    _, c = priv_qemu.emit_helpers(p)
    start = c.index("#define STATUS_MIE")
    _, end = priv_qemu_target._func_span(c, f"void {n}_trap_enter(", "op_helper.c")
    return c[start:end]


def _build_irq_harness(p: dict, body_c: str) -> str:
    n, N = p["name"], p["name"].upper()
    trap_enter = _extract_trap_enter(p)
    exec_irq = priv_qemu_target.emit_exec_interrupt(p)
    irq_lines = priv_qemu_target.emit_cpu_irq_lines(p)
    return f"""#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define CPU_INTERRUPT_HARD 0x0002

typedef void (*qemu_irq_handler)(void *opaque, int n, int level);

typedef struct {{
    uint64_t pc;
    uint64_t mode;
    uint64_t csr_status;
    uint64_t csr_ie;
    uint64_t csr_tvec;
    uint64_t csr_epc;
    uint64_t csr_cause;
    uint64_t csr_tval;
    uint64_t csr_ip;
}} CPU{N}State;

typedef struct {{
    CPU{N}State env;
    int interrupt_request;
}} CPUState;

static inline CPUState *CPU(void *opaque) {{ return (CPUState *)opaque; }}
static inline void *DEVICE(CPUState *cs) {{ return (void *)cs; }}
static inline CPU{N}State *cpu_env(CPUState *cs) {{ return &cs->env; }}

static struct {{
    void *dev;
    qemu_irq_handler handler;
    int nlines;
}} g_gpio;

static void qdev_init_gpio_in(void *dev, qemu_irq_handler handler, int n) {{
    g_gpio.dev = dev;
    g_gpio.handler = handler;
    g_gpio.nlines = n;
}}

static void cpu_interrupt(CPUState *cs, int mask) {{
    cs->interrupt_request |= mask;
}}

static void cpu_reset_interrupt(CPUState *cs, int mask) {{
    cs->interrupt_request &= ~mask;
}}

{trap_enter}

{exec_irq}

{irq_lines}

int main(void) {{
    CPUState cs;
    memset(&cs, 0, sizeof(cs));
    memset(&g_gpio, 0, sizeof(g_gpio));
    cs.env.mode = 3ULL;
    cs.env.pc = 0x400ULL;
    cs.env.csr_tvec = 0x1000ULL;
    {n}_cpu_init_irq_lines(&cs);
    assert(g_gpio.dev == (void *)&cs);
    assert(g_gpio.handler == {n}_cpu_set_irq);
    assert(g_gpio.nlines == 2);
{body_c}
    return 0;
}}
"""


def _compile_and_run_c(source: str, label: str) -> None:
    cc = shutil.which("gcc") or shutil.which("cc")
    assert cc, "host C compiler is required"
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        src = d / f"{label}.c"
        exe = d / label
        src.write_text(source)
        subprocess.run(
            [cc, "-std=gnu11", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Werror", "-O2", str(src), "-o", str(exe)],
            check=True,
            capture_output=True,
            text=True,
        )
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
        assert run.returncode == 0, f"{label} failed: {run.stderr}"


def test_external_interrupt_taken():
    """Verifies: emit_cpu_irq_lines | Design: DES-WM-QEMU-105 | MRD WMS-01, SELF-05

    Behaviour checked: CPU code registers 2 GPIO input lines; cpu_set_irq sets or clears ip.MTIP (line 0) or
    ip.MEIP (line 1) and raises/lowers CPU_INTERRUPT_HARD accordingly.
    Command: python3 -m pytest tests/isb/test_irq_image.py::test_external_interrupt_taken
    """
    for n in MACHINES:
        p = priv.derive_priv(n)
        code = priv_qemu_target.emit_cpu_irq_lines(p)
        assert f"qdev_init_gpio_in(DEVICE(cs), {n}_cpu_set_irq, 2);" in code
        assert "1ULL << 7" in code and "1ULL << 11" in code

        body = f"""
    /* Assert external interrupt line 1 (MEIP, bit 11). */
    {n}_cpu_set_irq(&cs, 1, 1);
    assert(cs.env.csr_ip == (1ULL << 11));
    assert((cs.interrupt_request & CPU_INTERRUPT_HARD) != 0);

    /* Masked by ie.MEIE == 0: line remains pending, exec_interrupt returns false. */
    cs.env.csr_status = 1ULL << 3;
    cs.env.csr_ie = 0ULL;
    assert(!{n}_cpu_exec_interrupt(&cs, cs.interrupt_request));
    assert(cs.env.pc == 0x400ULL);

    /* Enable ie.MEIE: external interrupt (cause 11) is taken and ip stays level-asserted. */
    cs.env.csr_ie = 1ULL << 11;
    assert({n}_cpu_exec_interrupt(&cs, cs.interrupt_request));
    assert(cs.env.csr_cause == ((1ULL << 63) | 11ULL));
    assert(cs.env.csr_epc == 0x400ULL);
    assert(cs.env.pc == 0x1000ULL);
    assert((cs.env.csr_status & (1ULL << 3)) == 0ULL);
    assert((cs.env.csr_status & (1ULL << 7)) != 0ULL);
    assert(cs.env.csr_ip == (1ULL << 11));

    /* Deassert external line 1: ip clears and CPU_INTERRUPT_HARD lowers. */
    {n}_cpu_set_irq(&cs, 1, 0);
    assert(cs.env.csr_ip == 0ULL);
    assert((cs.interrupt_request & CPU_INTERRUPT_HARD) == 0);

    /* Timer line 0 sets/clears MTIP (bit 7); out-of-range lines are ignored. */
    {n}_cpu_set_irq(&cs, 0, 1);
    assert(cs.env.csr_ip == (1ULL << 7));
    assert((cs.interrupt_request & CPU_INTERRUPT_HARD) != 0);
    {n}_cpu_set_irq(&cs, 2, 1);
    {n}_cpu_set_irq(&cs, -1, 1);
    assert(cs.env.csr_ip == (1ULL << 7));
    {n}_cpu_set_irq(&cs, 0, 0);
    assert(cs.env.csr_ip == 0ULL);
    assert((cs.interrupt_request & CPU_INTERRUPT_HARD) == 0);
"""
        _compile_and_run_c(_build_irq_harness(p, body), f"{n}_ext_irq")


def test_external_before_timer():
    """Verifies: emit_exec_interrupt | Design: DES-WM-QEMU-106 | MRD WMS-01

    Behaviour checked: cpu_exec_interrupt computes pending = ip & ie; when status.MIE and pending, takes
    the external interrupt (11) before the timer (7), never modifying ip.
    Command: python3 -m pytest tests/isb/test_irq_image.py::test_external_before_timer
    """
    for n in MACHINES:
        p = priv.derive_priv(n)
        code = priv_qemu_target.emit_exec_interrupt(p)
        assert "uint64_t pending = env->csr_ip & env->csr_ie;" in code
        assert code.index("11ULL") < code.index("7ULL")

        body = f"""
    /* Raise both timer (line 0) and external (line 1) simultaneously. */
    {n}_cpu_set_irq(&cs, 0, 1);
    {n}_cpu_set_irq(&cs, 1, 1);
    assert(cs.env.csr_ip == ((1ULL << 7) | (1ULL << 11)));
    cs.env.csr_status = 1ULL << 3;
    cs.env.csr_ie = (1ULL << 7) | (1ULL << 11);

    /* External (11) must be taken before timer (7); ip must remain untouched. */
    assert({n}_cpu_exec_interrupt(&cs, cs.interrupt_request));
    assert(cs.env.csr_cause == ((1ULL << 63) | 11ULL));
    assert(cs.env.csr_ip == ((1ULL << 7) | (1ULL << 11)));

    /* With status.MIE now 0, no further interrupt is taken. */
    assert(!{n}_cpu_exec_interrupt(&cs, cs.interrupt_request));

    /* Clear external line 1, re-enable MIE: timer (7) is taken next. */
    {n}_cpu_set_irq(&cs, 1, 0);
    cs.env.csr_status = 1ULL << 3;
    cs.env.pc = 0x500ULL;
    assert({n}_cpu_exec_interrupt(&cs, cs.interrupt_request));
    assert(cs.env.csr_cause == ((1ULL << 63) | 7ULL));
    assert(cs.env.csr_epc == 0x500ULL);
    assert(cs.env.csr_ip == (1ULL << 7));

    /* Both lines asserted, but MEIE masked: timer (7) is taken. */
    {n}_cpu_set_irq(&cs, 1, 1);
    cs.env.csr_status = 1ULL << 3;
    cs.env.csr_ie = 1ULL << 7;
    assert({n}_cpu_exec_interrupt(&cs, cs.interrupt_request));
    assert(cs.env.csr_cause == ((1ULL << 63) | 7ULL));

    /* Without CPU_INTERRUPT_HARD, exec_interrupt returns false. */
    cs.env.csr_status = 1ULL << 3;
    assert(!{n}_cpu_exec_interrupt(&cs, 0));
"""
        _compile_and_run_c(_build_irq_harness(p, body), f"{n}_irq_prio")


def _find_qemu_compile_commands() -> Path | None:
    candidates: list[Path] = []
    env_build = os.environ.get("REPSYNTH_ISB_QEMU_BUILD")
    if env_build:
        ep = Path(env_build)
        candidates.extend([ep, ep / "compile_commands.json", ep / "qemu-build/compile_commands.json"])
    candidates.extend([
        ROOT / ".cache/isb/qemu-build/compile_commands.json",
    ])
    for candidate in candidates:
        if candidate.is_file() and candidate.name == "compile_commands.json":
            return candidate
    return None


def test_board_parts_compile():
    """Verifies: emit_board_memory and board part emitters | Design: DES-WM-QEMU-107 | MRD SELF-05, D17

    Behaviour checked: all board parts derive addresses and IRQ lines from C-BOARD (UART on PIC line 0, CLINT on
    CPU line 0, goldfish PIC on CPU line 1, 8 modern virtio-mmio slots on PIC lines 1 to 8) and compile cleanly
    against the QEMU 10.2.1 headers when the external QEMU build tree is present.
    Command: python3 -m pytest tests/isb/test_irq_image.py::test_board_parts_compile
    """
    generated_boards: list[tuple[str, str]] = []
    for n in MACHINES:
        p = priv.derive_priv(n)
        b = priv.board_map(n)
        N = n.upper()

        parts = [
            priv_qemu_target.emit_board_memory(p),
            priv_qemu_target.emit_board_uart(p),
            priv_qemu_target.emit_board_finisher(p),
            priv_qemu_target.emit_board_clint(p),
            priv_qemu_target.emit_board_pic(p),
            priv_qemu_target.emit_board_virtio(p),
            priv_qemu_target.emit_board_init(p),
        ]
        board_c = priv_qemu_target.emit_board(p)
        assert board_c == "".join(parts)

        # Verify C-BOARD wiring invariants across the generated parts unconditionally.
        assert f"#define {N}_UART_LINE {b['uart']['line']}" in parts[0]
        assert f"#define {N}_CLINT_CPU_LINE {b['clint']['cpu_line']}" in parts[0]
        assert f"#define {N}_PIC_CPU_LINE {b['pic']['cpu_line']}" in parts[0]
        assert f"#define {N}_VIRTIO_COUNT {len(b['virtio'])}" in parts[0]
        assert f"#define {N}_VIRTIO_LINE0 {b['virtio'][0]['line']}" in parts[0]
        assert f"qdev_get_gpio_in(pic, {N}_UART_LINE)" in parts[1]
        assert f"qdev_get_gpio_in(DEVICE(cpu), {N}_CLINT_CPU_LINE)" in parts[3]
        assert "qdev_new(TYPE_GOLDFISH_PIC)" in parts[4]
        assert f"sysbus_mmio_map(sbd, 0, {N}_PIC_BASE);" in parts[4]
        assert f"sysbus_connect_irq(sbd, 0, qdev_get_gpio_in(DEVICE(cpu), {N}_PIC_CPU_LINE));" in parts[4]
        assert "qdev_new(TYPE_VIRTIO_MMIO)" in parts[5]
        assert 'qdev_prop_set_bit(dev, "force-legacy", false);' in parts[5]
        assert f"qdev_get_gpio_in(pic, {N}_VIRTIO_LINE0 + i)" in parts[5]
        generated_boards.append((n, board_c))

    cc_db_path = _find_qemu_compile_commands()
    if cc_db_path is None:
        pytest.skip("QEMU 10.2.1 build tree compile_commands.json not present; C-board emitter checks passed")
    cc_db = json.loads(cc_db_path.read_text())

    for n, board_c in generated_boards:
        # Compile the generated board.c directly against the QEMU 10.2.1 build tree headers.
        entry = next(e for e in cc_db if f"hw/{n}/board.c" in e.get("file", ""))
        cmd = shlex.split(entry["command"])
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = d / f"{n}_board.c"
            obj = d / f"{n}_board.o"
            src.write_text(board_c)
            compile_cmd = []
            i = 0
            while i < len(cmd):
                if cmd[i] == "-o":
                    compile_cmd.extend(["-o", str(obj)])
                    i += 2
                elif cmd[i] in ("-MF", "-MQ"):
                    i += 2
                elif cmd[i] == "-MD":
                    i += 1
                elif cmd[i].endswith(f"hw/{n}/board.c"):
                    compile_cmd.append(str(src))
                    i += 1
                else:
                    compile_cmd.append(cmd[i])
                    i += 1
            res = subprocess.run(compile_cmd, cwd=entry["directory"], capture_output=True, text=True, timeout=60)
            assert res.returncode == 0, f"hw/{n}/board.c failed to compile: {res.stderr}"
            assert obj.is_file() and obj.stat().st_size > 0
