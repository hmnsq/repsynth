# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""QEMU targets of instances of any radix (gen/isb/gen_qemu.py, render_radix; DES-REPR-113; MRD ISB-01, REP-02,
REP-03): generated into a patch set of their own, built against the pinned QEMU 10.2.1, and run.

The run test assembles a program with the instance's own assembler (gen/isb/iss.py), runs it on the generated
qemu-system-<name>, and reads the results the program writes to the UART: every ALU instruction on operands loaded
from memory (their stored patterns), its result stored back, then the result bytes sent out one by one. Each result
must equal the representation's (gen/isb/representation.py) and the simulator's run of the same program. A second
program loads a pattern holding an invalid code and must end in the machine's fault (exit code 99).

The QEMU build is named by REPSYNTH_QEMU_RADIX_BUILD (a build directory holding qemu-system-<name>); without it the
run test skips, naming what is missing. To build: apply gen/isb/targets/qemu_patches_radix.json to a copy of the
pinned tree (gen/isb/patch.py), configure with --target-list=<name>-softmmu,... --without-default-features
--enable-tcg --disable-docs --disable-install-blobs, then ninja qemu-system-<name>.
"""
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen" / "isb"))
import gen_qemu  # noqa: E402
import isa  # noqa: E402
import iss  # noqa: E402
import wordlib  # noqa: E402

NAMES = sorted(isa.radix_instances())
DATA, OUT = 0x4000, 0xC000
UART, EXIT = 0x10000000, 0x10100000


def test_radix_targets_generated():
    """Verifies: render_radix, files_for, _pattern_memory_helpers | Design: DES-REPR-113 | MRD ISB-01, REP-02

    Behaviour checked: every instance of any radix has its QEMU tree, with the word library of wordlib.py (equal to the
    one gen_radix.py writes beside its reference) and pattern memory helpers; its patch set is its own, with unique
    architecture bits; the carried patch set names none of them; every generated file is current.
    """
    files = gen_qemu.render()
    radix = json.loads(files["gen/isb/targets/qemu_patches_radix.json"])
    carried = json.loads(files["gen/isb/targets/qemu_patches.json"])
    assert sorted(radix["specs"]) == NAMES and not set(carried["specs"]) & set(NAMES)
    bits = [isa.qemu_arch_bit(n) for n in NAMES]
    assert len(set(bits)) == len(bits)
    for n in NAMES:
        T = f"gen/isb/targets/{n}/qemu/target/{n}"
        assert files[f"{T}/wm_word.c"] == (ROOT / isa.ref_dir(n) / "wm_word.c").read_text(encoding="utf-8")
        assert "wm_load_pattern(&t, b)" in files[f"{T}/op_helper.c"]
    assert subprocess.run([sys.executable, str(ROOT / "gen/isb/gen_qemu.py"), "--check"], cwd=ROOT).returncode == 0


def _qemu(name):
    d = os.environ.get("REPSYNTH_QEMU_RADIX_BUILD")
    if not d:
        pytest.skip("REPSYNTH_QEMU_RADIX_BUILD names no QEMU build of the instances of any radix")
    exe = Path(d) / f"qemu-system-{name}"
    if not exe.is_file():
        pytest.skip(f"{exe} is not built")
    return exe


def _const(reg, value, tmp="r12"):
    """load a value up to 2^42 with li and one mul (li takes 22 signed bits)"""
    if -(1 << 21) <= value < 1 << 21:
        return [f"li {reg}, {value}"]
    hi, lo = divmod(value, 1 << 20)
    assert lo == 0 and hi < 1 << 21
    return [f"li {reg}, {hi}", f"li {tmp}, {1 << 20}", f"mul {reg}, {reg}, {tmp}"]


def _program(m, cases):
    """the ALU program: for each case (op, a, b), ld the operands' patterns, apply op, st the result; then send the
    result bytes to the UART and exit through the finisher"""
    mach = iss.Machine(m)
    wb, stride = mach.word_bytes, 32
    text = ["f:", f"li r1, {DATA}", f"li r2, {OUT}"]
    data = bytearray(2 * stride * len(cases))
    for i, (op, a, b) in enumerate(cases):
        oa, ob = 2 * stride * i, 2 * stride * i + stride
        data[oa:oa + wb] = mach.rep.encode(a).to_bytes(wb, "little")
        data[ob:ob + wb] = mach.rep.encode(b).to_bytes(wb, "little")
        text += [f"ld r3, {oa}(r1)", f"ld r4, {ob}(r1)"]
        text.append(f"{op} r5, r3" if op in ("neg", "from_int") else f"{op} r5, r3, r4")
        text.append(f"st r5, {stride * i}(r2)")
    nbytes = stride * len(cases)
    text += ["dump:"] + _const("r7", UART) + [f"li r10, {nbytes}", "li r8, 1", f"li r11, {OUT}",
             "1:", "lb r6, 0(r11)", "sb r6, 0(r7)", "add r11, r11, r8", "sub r10, r10, r8", "bne r10, r0, 1b"]
    text += _const("r13", EXIT) + ["li r14, 21845", "sw r14, 0(r13)", "2:", "jal r0, 2b"]
    image, labels = iss.assemble(m, "\n".join(text))
    assert len(image) <= DATA, "the program overruns its data"
    full = bytearray(DATA + len(data))
    full[:len(image)] = image
    full[DATA:] = data
    return bytes(full), labels, nbytes, stride


def _cases(m):
    rep = isa.representation_of(m)
    rnd = random.Random(rep.radix % 9973 + rep.digits)
    lo, hi = rep.vmin, rep.vmax
    pts = [lo, lo + 1, -1, 0, 1, 2, hi - 1, hi, (1 << 63) - 1, -(1 << 63)] + [rnd.randint(lo, hi) for _ in range(8)]
    pts = [p for p in pts if lo <= p <= hi]
    out = []
    for a in pts:
        b = rnd.choice(pts)
        out += [(op, a, b) for op in ("add", "sub", "mul", "cmp")]
        k = rnd.randrange(rep.digits)
        out += [("shl", a, k), ("shr", a, k), ("neg", a, 0), ("from_int", a, 0)]
    return rep, out


def _expected(m, rep, op, a, b):
    if op == "cmp":
        return rep.wrap(rep.cmp(a, b))
    if op == "from_int":       # the register's host bits: the low 64 bits of its limbs read as one binary number
        pl = wordlib.placement(rep, m["host"]["limb_bits"])
        u = 0
        for j, x in enumerate(wordlib.to_limbs(rep, pl, rep.encode(a))):
            if j * pl.limb_bits < 64:
                u |= x << (j * pl.limb_bits)
        u &= (1 << 64) - 1
        return rep.from_int(u)
    return getattr(rep, op)(a, b) if op not in ("neg",) else rep.neg(a)


@pytest.mark.parametrize("name", NAMES)
def test_qemu_runs_radix_programs(name, tmp_path):
    """Verifies: the generated QEMU target (translate.c, op_helper.c, wm_word.c, board.c) | Design: DES-REPR-113 | MRD ISB-01, REP-02, REP-03

    Behaviour checked: on the range's ends, the signed 64-bit ends and seeded values, each of add, sub, mul, cmp, shl,
    shr, neg and from_int run on QEMU gives the representation's result and the simulator's, bit for bit in memory;
    the word store and load move the stored pattern; a word load of an invalid pattern ends in the fault (exit 99).
    """
    exe = _qemu(name)
    m = isa.derive(name)
    rep, cases = _cases(m)
    image, labels, nbytes, stride = _program(m, cases)
    (tmp_path / "img.bin").write_bytes(image)
    run = subprocess.run([str(exe), "-M", f"{name}-board", "-display", "none", "-monitor", "none", "-serial", "stdio",
                          "-kernel", str(tmp_path / "img.bin")], capture_output=True, timeout=120)
    assert run.returncode == 0, run.stderr.decode(errors="replace")[-2000:]
    got = run.stdout
    assert len(got) == nbytes, (len(got), nbytes)
    # the simulator, on the same image, up to the dump
    mach = iss.Machine(m, 1 << 16)
    iss.load(mach, image)
    while mach.pc != labels["dump"]:
        mach.step()
    wb = mach.word_bytes
    for i, (op, a, b) in enumerate(cases):
        q = got[stride * i:stride * i + wb]
        assert rep.decode(int.from_bytes(q, "little")) == _expected(m, rep, op, a, b), (name, op, a, b)
        assert q == bytes(mach.mem[OUT + stride * i:OUT + stride * i + wb]), (name, op, a, b, "simulator")
    if rep.unit_radix != 1 << rep.digit_bits:
        bad = bytearray(iss.assemble(m, f"li r1, {DATA}\nld r3, 0(r1)\n1:\njal r0, 1b\n")[0])
        bad += bytes(DATA - len(bad)) + ((1 << rep.digit_bits) - 1).to_bytes(wb, "little")
        (tmp_path / "bad.bin").write_bytes(bytes(bad))
        run = subprocess.run([str(exe), "-M", f"{name}-board", "-display", "none", "-monitor", "none",
                              "-serial", "null", "-kernel", str(tmp_path / "bad.bin")], capture_output=True, timeout=60)
        assert run.returncode == m["fault_exit_code"], (run.returncode, run.stderr[-500:])
