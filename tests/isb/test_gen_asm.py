# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of the definition-driven reference assembler (WI-ASM-01).

The test exercises a 40-bit instance to prove that the assembler's field widths, branch scale,
program-counter step and round-trip bytes come from the fixed-width codec.
"""


def test_assembler_uses_codec_geometry_and_bytes(monkeypatch):
    """Verifies: render, rules | Design: DES-ENC-210 | MRD ISB-02, REP-02, ENC-01

    Behaviour checked: a 40-bit instance renders a five-byte round trip through codec.encode,
    and its branch expressions use the code definition's scale rather than a literal four.
    Command: python3 -m pytest tests/isb/test_gen_asm.py::test_assembler_uses_codec_geometry_and_bytes
    Not run by the implementer (BUILD_PROTOCOL.md section 5).
    """
    from gen.isb import gen_asm, gen_image, isa

    machine = isa.derive("wm64e40")
    code = machine["code"]
    calls = []
    encode = gen_asm.codec.encode

    def observed_encode(definition, fmt, values):
        calls.append((fmt, dict(values)))
        return encode(definition, fmt, values)

    monkeypatch.setattr(gen_asm.codec, "encode", observed_encode)
    generated = gen_asm.render("wm64e40")
    image_source = gen_image.render("wm64e40")
    cpu = generated["gen/isb/targets/wm64e40/wm64e40.cpu.asm"]
    expected = generated["gen/isb/targets/wm64e40/roundtrip.expect"]

    assert ".cache/isb/images/wm64e40/vectors.asm" in image_source
    assert calls
    assert len(calls) == 4 * len(machine["instructions"])
    assert f"% {code['branch_scale']} == 0" in cpu
    assert f"/ {code['branch_scale']}" in cpu
    encoded_rows = [line for line in expected.splitlines() if line]
    assert len(encoded_rows) == len(calls)
    assert all(len(line.split()[0]) == 2 * code["insn_bytes"] for line in encoded_rows)


def test_image_generator_refuses_coded_stream(monkeypatch):
    """Verifies: render | Design: DES-ENC-210 | MRD ISB-02, ENC-01"""
    from gen.isb import codec, gen_image

    monkeypatch.setattr(gen_image.isa, "derive", lambda name, root: {
        "name": name,
        "code": {"class": "coded"},
    })
    import pytest

    with pytest.raises(codec.EncodingError, match="fixed-width instruction encoding"):
        gen_image.render("coded_fixture")


def test_default_targets_include_only_fixed_encodings(monkeypatch, tmp_path):
    """Verifies: _default_names | Design: DES-ENC-210 | MRD ISB-02, ENC-01"""
    from gen.isb import gen_asm, gen_image

    names = {"bwm": "fixed", "bwmh": "coded", "wm64e40": "fixed", "coded_param": "coded"}
    monkeypatch.setattr(gen_asm.isa, "instances", lambda root: {"bwm": {}, "bwmh": {}})
    monkeypatch.setattr(gen_asm.isa, "param_instances", lambda root: ["wm64e40", "coded_param"])
    monkeypatch.setattr(
        gen_asm.isa,
        "derive",
        lambda name, root: {"code": {"class": names[name]}},
    )

    expected = ["bwm", "wm64e40"]
    assert gen_asm._default_names(tmp_path) == expected
    assert gen_image._default_names(tmp_path) == expected
