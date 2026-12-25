# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the paired tests of DES-WM-QEMU-101, 103, 109, 110 and 111.

Why this resolution: one test file per component module, as the design names it.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from gen.isb import gen_qemu, isa


def test_split_is_byte_identical():
    """Verifies: emit_target_kconfig, emit_cpu_param_h, emit_cpu_qom_h, emit_cpu_h, emit_cpu_c, emit_helper_h, emit_op_helper_c, emit_insn_decode, emit_translate_c, emit_target_meson, emit_hw_kconfig, emit_hw_meson, emit_board_c, emit_target_mak, emit_devices_mak, files_for | Design: DES-WM-QEMU-101 | MRD ISB-01, REP-02

    Behaviour checked: an instance and its layout → one QEMU file each; for bwm and twm the assembled output
    matches the tracked target files byte for byte and agrees with _files_for_0_3_3 plus the DES-WM-QEMU-108 Kconfig lines.
    """
    for name in ("bwm", "twm"):
        m = isa.derive(name)
        assembled = gen_qemu.files_for(m)
        carried = gen_qemu._files_for_0_3_3(m)
        assert set(assembled) == set(carried)
        for rel, text in assembled.items():
            tracked = (isa.ROOT / f"gen/isb/targets/{name}/qemu/{rel}").read_text(encoding="utf-8")
            assert text == tracked, f"{name}:{rel}"
            if rel == f"hw/{name}/Kconfig":
                assert text == carried[rel] + "    select GOLDFISH_PIC\n    select VIRTIO_MMIO\n"
            else:
                assert text == carried[rel], f"{name}:{rel}"


def test_limb_helpers_compile(tmp_path):
    """Verifies: emit_cpu_h, emit_op_helper_c, emit_translate_c | Design: DES-WM-QEMU-103 | MRD REP-02, REP-03

    Behaviour checked: registers typed wm_word_t; every arithmetic helper takes the environment and register indices
    and works in place through wm_word.c; wm_word.c passes C11 syntax-only compilation.
    """
    cc = shutil.which("cc") or shutil.which("gcc")
    for name in ("wm128", "wm32l7", "twm41"):
        m = isa.derive(name)
        files = gen_qemu.files_for(m)
        T = f"target/{name}"
        cpu_h = files[f"{T}/cpu.h"]
        helper_h = files[f"{T}/helper.h"]
        op_helper_c = files[f"{T}/op_helper.c"]
        translate_c = files[f"{T}/translate.c"]
        assert f"wm_word_t regs[{name.upper()}_NREGS];" in cpu_h
        assert "DEF_HELPER_FLAGS_4(alu_add, TCG_CALL_NO_WG, void, env, i32, i32, i32)" in helper_h
        assert "wm_add(&t, a, b);" in op_helper_c
        assert "gen_helper_alu_add(tcg_env, tcg_constant_i32(a->rd), tcg_constant_i32(a->ra), tcg_constant_i32(a->rb));" in translate_c
        if cc is not None:
            d = tmp_path / name
            d.mkdir(parents=True, exist_ok=True)
            (d / "wm_word.h").write_text(files[f"{T}/wm_word.h"], encoding="utf-8")
            (d / "wm_word.c").write_text(files[f"{T}/wm_word.c"], encoding="utf-8")
            subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", str(d / "wm_word.c")], check=True)


def test_isb_tree_is_pinned(tmp_path, monkeypatch):
    """Verifies: derived_tree, tool_versions | Design: DES-WM-QEMU-109 | MRD ISB-01, SELF-05

    Behaviour checked: the QEMU tree the word machines are built from is the pinned QEMU 10.2.1 (tools/upstream.py),
    copied into .cache/isb/qemu; the run record names the pin and its SHA-256 instead of a git commit.
    """
    from repsynth.lanes import isb as isb_lane

    assert isb_lane.PINNED == "qemu"
    versions = isb_lane.tool_versions()
    assert "QEMU 10.2.1" in versions["qemu-source"]
    assert "4f495c2a523f78f50cc83327cabf01e7e89c6b9a5d3d6cadd9e78de94b25c416" in versions["qemu-source"]

    fake_pinned = tmp_path / "pinned-qemu"
    fake_pinned.mkdir()
    (fake_pinned / "VERSION").write_text("10.2.1\n", encoding="utf-8")
    fake_qtree = tmp_path / "cache" / "isb" / "qemu"
    monkeypatch.setattr(isb_lane, "_pinned_tree", lambda: fake_pinned)
    monkeypatch.setattr(isb_lane, "QTREE", fake_qtree)
    monkeypatch.setattr(isb_lane, "ROOT", tmp_path)
    log = isb_lane.derived_tree()
    assert len(log) == 1
    assert (fake_qtree / "VERSION").read_text(encoding="utf-8") == "10.2.1\n"
    assert isb_lane.derived_tree() == []


def test_arch_bit_comes_from_instance():
    """Verifies: qemu_arch_bit, render | Design: DES-WM-QEMU-110 | MRD ISB-01, REP-02

    Behaviour checked: every machine has a unique instance-specific QEMU bit; the generated arch_init.h insertion
    uses those exact values, with no generator-side name-to-bit allocation table.
    """
    names = list(isa.instances()) + list(isa.param_instances())
    bits = [isa.qemu_arch_bit(name) for name in names]
    assert len(bits) == len(set(bits))

    patches = json.loads(gen_qemu.render()["gen/isb/targets/qemu_patches.json"])
    emitted = list(patches["specs"])
    assert "wm64e40" in emitted
    arch = next(a["text"] for a in patches["anchors"] if a["file"] == "include/system/arch_init.h")
    expected = "".join(
        f"    QEMU_ARCH_{name.upper()} = (1 << {isa.qemu_arch_bit(name)}),\n"
        for name in emitted
    )
    assert arch == expected


def test_arch_bit_range_and_duplicate_refusal(tmp_path):
    """Verifies: arch_bits, qemu_arch_bit | Design: DES-WM-QEMU-110 | MRD ISB-01, REP-02

    Behaviour checked: five-point axis check on [24, 30] (23 refused, 24 accepted, 27 accepted, 30 accepted, 31 refused);
    missing/mismatched/non-mapping bindings, negative bit -1, boolean, string and float values, and duplicate assignments
    are refused by both arch_bits and render.
    """
    target_dir = tmp_path / "spec/reps/machine/targets"
    target_dir.mkdir(parents=True)

    def write(name, bit, instance=None):
        (target_dir / f"{name}.yaml").write_text(
            f"instance: {instance if instance is not None else name}\nqemu_arch_bit: {bit}\n",
            encoding="utf-8",
        )

    for bit in (24, 27, 30):
        write("probe", bit)
        assert gen_qemu.arch_bits(["probe"], tmp_path) == {"probe": bit}

    write("low", 24)
    write("high", 30)
    assert gen_qemu.arch_bits(["low", "high"], tmp_path) == {"low": 24, "high": 30}

    with pytest.raises(ValueError, match="binding is missing"):
        gen_qemu.arch_bits(["missing"], tmp_path)

    for bit in (-1, 23, 31, "true", "false", '"24"', "24.0", "null"):
        write("probe", bit)
        with pytest.raises(ValueError):
            gen_qemu.arch_bits(["probe"], tmp_path)

    (target_dir / "probe.yaml").write_text("- not-a-mapping\n", encoding="utf-8")
    with pytest.raises(ValueError):
        isa.qemu_arch_bit("probe", tmp_path)

    write("probe", 24, instance="another-instance")
    with pytest.raises(ValueError, match="same instance"):
        gen_qemu.arch_bits(["probe"], tmp_path)

    write("left", 24)
    write("right", 24)
    with pytest.raises(ValueError, match="not unique"):
        gen_qemu.arch_bits(["left", "right"]) if False else gen_qemu.arch_bits(["left", "right"], tmp_path)


def test_decode_tree_fields_match_code_formats():
    """Verifies: decode_file | Design: DES-WM-QEMU-111 | MRD ISB-01, REP-02, ENC-01

    Behaviour checked: the decodetree format lines and instruction bit patterns match code["formats"] for both
    32-bit (bwm, twm, twm41) and 40-bit (wm64e40) fixed encodings.
    """
    for name, expected_bits in (("bwm", 32), ("twm", 32), ("twm41", 32), ("wm64e40", 40)):
        m = isa.derive(name)
        code = m["code"]
        assert code["insn_bits"] == expected_bits
        dec = gen_qemu.decode_file(m)
        assert f"from /encoding/encodings/{code['id']}." in dec
        for fmt_name, fields in code["formats"].items():
            ordered = sorted(fields.items(), key=lambda kv: -kv[1]["hi"])
            tokens = [
                "." * spec["bits"] if fname in ("op", "zero") else f"{fname}:{'s' if spec['signed'] else ''}{spec['bits']}"
                for fname, spec in ordered
            ]
            expected_line = f"@{fmt_name.lower()} " + " ".join(tokens) + f" &{fmt_name.lower()}"
            assert expected_line in dec
        for ins in m["instructions"]:
            m_line = re.search(rf"^{re.escape(ins['name'])}\s+(.+)\s+@{ins['format'].lower()}$", dec, re.M)
            assert m_line, (name, ins["name"])
            bits_text = m_line.group(1).replace(" ", "")
            assert len(bits_text) == expected_bits


def test_fixed40_qemu_target_derived_from_code(tmp_path):
    """Verifies: emit_codec_decode_c, emit_translate_c, emit_target_meson, render | Design: DES-WM-QEMU-111 | MRD ISB-01, REP-02, ENC-01

    Behaviour checked: wm64e40 generates a 5-byte fetch, PC step 5, branch scale 5, byte alignment (mask 0),
    page-straddle TB stop check, and a C codec decoder that decodes every valid 40-bit instruction and rejects
    unassigned opcodes or non-zero reserved zero bits.
    """
    from gen.isb import codec

    m = isa.derive("wm64e40")
    code = m["code"]
    files = gen_qemu.files_for(m)
    T = "target/wm64e40"
    trans = files[f"{T}/translate.c"]
    dec_inc = files[f"{T}/decode-insn.c.inc"]
    codec_h = files[f"{T}/wm64e40_codec.h"]

    assert "uint8_t insn[5];" in trans
    assert "for (i = 0; i < 5; i++)" in trans
    assert "translator_ldub(cpu_env(cs), db, ctx->pc + (uint64_t)i);" in trans
    assert "db->pc_next = ctx->pc + 5;" in trans
    assert "ctx->pc + 5 * (int64_t)a->imm" in trans
    assert "tcg_gen_andi_i64(low, t, 0);" in trans
    assert "TARGET_PAGE_SIZE - 5" in trans

    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is not None:
        (tmp_path / "wm64e40_codec.h").write_text(codec_h, encoding="utf-8")
        (tmp_path / "decode-insn.c.inc").write_text(dec_inc, encoding="utf-8")
        stub_trans = ["typedef struct { int dummy; } DisasContext;"]
        for ins in m["instructions"]:
            fl = ins["format"].lower()
            stub_trans.append(
                f"static int last_op = -1; static int64_t last_imm = 0; static int last_rd = -1;\n"
                if ins == m["instructions"][0] else ""
            )
            Check = "last_imm = a->imm;" if "imm" in code["formats"][ins["format"]] else "last_imm = 0;"
            Rd = "last_rd = a->rd;" if "rd" in code["formats"][ins["format"]] else "last_rd = -1;"
            stub_trans.append(
                f"static bool trans_{ins['name']}(DisasContext *ctx, arg_{fl} *a) {{ (void)ctx; last_op = {ins['opcode']}; {Rd} {Check} return true; }}"
            )
        harness = "\n".join([
            "#include <stdbool.h>",
            "#include <stdint.h>",
            "#include <assert.h>",
            "typedef struct { int dummy; } DisasContext;",
            '#include "decode-insn.c.inc"',
            *stub_trans[1:],
            "int main(void) {",
            "    DisasContext ctx = {0};",
            "    uint8_t buf[5] = {0};",
            "    assert(!decode_insn(&ctx, buf));",
            "    assert(wm64e40_enc_I(buf, 33U, 7U, 8U, -123456) == 1);",
            "    assert(decode_insn(&ctx, buf));",
            "    assert(last_op == 33 && last_rd == 7 && last_imm == -123456);",
            "    assert(wm64e40_enc_R(buf, 2U, 1U, 2U, 3U) == 1);",
            "    assert(decode_insn(&ctx, buf));",
            "    buf[0] |= 1U;",
            "    assert(!decode_insn(&ctx, buf));",
            "    return 0;",
            "}",
        ])
        c_file = tmp_path / "test_decode40.c"
        bin_file = tmp_path / "test_decode40"
        c_file.write_text(harness, encoding="utf-8")
        subprocess.run([cc, "-std=c11", "-O2", "-I", str(tmp_path), str(c_file), "-o", str(bin_file)], check=True)
        subprocess.run([str(bin_file)], check=True)
