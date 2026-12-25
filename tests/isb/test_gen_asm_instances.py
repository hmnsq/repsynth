# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Instance eligibility and codec-backed customasm round trips (WI-ASM-01).

Traces: MRD ISB-02, REP-02 | Architecture: ARC-WM-ASM
Design: DES-ENC-203, DES-ENC-205, DES-DATA-205
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from gen.isb import gen_asm

codec = gen_asm.codec
datamodel = gen_asm.datamodel
isa = gen_asm.isa


def _reg(token: str) -> int:
    match = re.fullmatch(r"r([0-9]+)", token)
    assert match, token
    return int(match.group(1))


def _listing_fields(instruction: dict, operands: list[str], pc: int, scale: int) -> tuple[dict, int | None]:
    fmt = instruction["format"]
    name = instruction["name"]
    if fmt == "R":
        assert len(operands) == 3
        return {"rd": _reg(operands[0]), "ra": _reg(operands[1]), "rb": _reg(operands[2])}, None
    if fmt == "U":
        assert len(operands) == 2
        return {"rd": _reg(operands[0]), "ra": _reg(operands[1])}, None
    if fmt == "I":
        assert len(operands) == 2
        match = re.fullmatch(r"(-?[0-9]+)\(r([0-9]+)\)", operands[1])
        if match:
            return {"rd": _reg(operands[0]), "ra": int(match.group(2)), "imm": int(match.group(1))}, None
        return {"rd": _reg(operands[0]), "imm": int(operands[1], 0)}, None
    if fmt == "B":
        assert len(operands) == 3
        target = int(operands[2], 0)
        delta = target - pc
        assert delta % scale == 0
        return {"ra": _reg(operands[0]), "rb": _reg(operands[1]), "imm": delta // scale}, target
    if fmt == "J" and name == "jal":
        assert len(operands) == 2
        target = int(operands[1], 0)
        delta = target - pc
        assert delta % scale == 0
        return {"rd": _reg(operands[0]), "imm": delta // scale}, target
    if fmt == "J":
        assert len(operands) == 2
        return {"rd": _reg(operands[0]), "imm": int(operands[1], 0)}, None
    raise AssertionError(f"unsupported format {fmt!r} for {name}")


def _check_round_trip(name: str) -> None:
    machine = isa.derive(name)
    generated = gen_asm.render(name)
    code = machine["code"]
    cpu = generated[f"gen/isb/targets/{name}/{name}.cpu.asm"]
    listing = generated[f"gen/isb/targets/{name}/roundtrip.asm"]
    expected = generated[f"gen/isb/targets/{name}/roundtrip.expect"]

    for instruction in machine["instructions"]:
        assert re.search(rf"^\s+{re.escape(instruction['name'])}\b", cpu, re.MULTILINE)

    source_lines = listing.splitlines()
    start = source_lines.index("#bank ram") + 1
    assembly = [line.strip() for line in source_lines[start:] if line.strip()]
    expected_rows = [line.split("#", 1)[0].strip() for line in expected.splitlines() if line and not line.lstrip().startswith("#")]
    assert len(assembly) == len(expected_rows) == 4 * len(machine["instructions"])

    by_name = {instruction["name"]: instruction for instruction in machine["instructions"]}
    pc = 0
    for source, expected_row in zip(assembly, expected_rows, strict=True):
        match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s+(.+)", source)
        assert match, source
        name_in_row, operand_text = match.groups()
        instruction = by_name[name_in_row]
        fields, target = _listing_fields(
            instruction,
            [part.strip() for part in operand_text.split(",")],
            pc,
            code["branch_scale"],
        )

        expected_parts = expected_row.split()
        assert expected_parts[1] == name_in_row
        expected_fields = {
            key: int(value)
            for key, value in (item.split("=", 1) for item in expected_parts[2:])
        }
        assert fields == expected_fields

        if target is not None:
            assert target == pc + code["branch_scale"] * expected_fields["imm"]

        encoded = codec.encode(code, instruction["format"], {"op": instruction["opcode"], **fields})
        decoded = codec.decode(code, instruction["format"], encoded)
        decoded_fields = {"op": instruction["opcode"]}
        for field in code["formats"][instruction["format"]]:
            if field != "op":
                decoded_fields[field] = fields.get(field, 0)
        assert decoded == decoded_fields

        oracle_word = int.from_bytes(encoded, code["byte_order"])
        assert expected_parts[0] == f"{oracle_word:0{2 * code['insn_bytes']}x}"
        assert len(expected_parts[0]) == 2 * code["insn_bytes"]
        pc += code["pc_step"]

    # The ALU instruction names and order are taken from the instance's numeric specification.
    for index, operation in enumerate(machine["numeric"]["operations"]):
        instruction = machine["instructions"][index]
        assert instruction["name"] == operation["name"]
        assert instruction["opcode"] == 1 + index


@pytest.mark.parametrize(
    ("name", "insn_bits", "insn_bytes"),
    [("twm41", 32, 4), ("wm64e40", 40, 5)],
)
def test_supported_instances_round_trip_from_their_definitions(name: str, insn_bits: int, insn_bytes: int) -> None:
    """Verifies: render | Design: DES-ENC-210 | MRD ISB-02, REP-02"""
    machine = isa.derive(name)
    code = machine["code"]
    assert code["class"] == "fixed"
    assert code["insn_bits"] == insn_bits
    assert code["insn_bytes"] == insn_bytes
    assert code["pc_step"] == insn_bytes
    assert code["branch_scale"] == insn_bytes
    assert machine["data"]["word_bytes"] == 8
    assert machine["data"]["abi"] == "wm16"
    _check_round_trip(name)


def test_unsupported_data_words_are_refused_and_excluded_from_default_check() -> None:
    """Verifies: render | Design: DES-ENC-210 | MRD ISB-02, REP-02"""
    for name, word_bytes in (("wm128", 16), ("wm32l7", 4)):
        machine = isa.derive(name)
        assert machine["data"]["word_bytes"] == word_bytes
        with pytest.raises(datamodel.UnsupportedDataModel, match="WI-ASM-01"):
            gen_asm.render(name)

    names = set(gen_asm._default_names(isa.ROOT))
    assert "twm41" in names
    assert "wm64e40" in names
    assert "wm128" not in names
    assert "wm32l7" not in names


def test_coded_stream_is_refused_and_excluded_from_default_check() -> None:
    """Verifies: render | Design: DES-ENC-210 | MRD ISB-02, ENC-01"""
    with pytest.raises(codec.UnsupportedEncoding, match="WI-ASM-01"):
        gen_asm.render("bwmh")
    assert "bwmh" not in gen_asm._default_names(isa.ROOT)


def test_generator_and_outputs_use_their_destination_licences() -> None:
    """Verifies: render | Design: DES-ENC-210 | MRD GOV-10, GEN-04"""
    copyright_notice = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
    generator_lines = Path(gen_asm.__file__).read_text(encoding="utf-8").splitlines()
    assert generator_lines[0] == f"# {copyright_notice}"
    assert generator_lines[1] == "# SPDX-License-Identifier: GPL-3.0-only"

    for name in ("twm41", "wm64e40"):
        for path, content in gen_asm.render(name).items():
            lines = content.splitlines()
            if path.endswith(".expect"):
                assert lines[0].endswith(f"# {copyright_notice}; SPDX-License-Identifier: CC-BY-SA-4.0")
            else:
                assert lines[0] == f"; {copyright_notice}"
                assert lines[1] == "; SPDX-License-Identifier: GPL-3.0-only"


def test_existing_base_machine_outputs_remain_byte_identical() -> None:
    """Verifies: render | Design: DES-ENC-210 | MRD ISB-02, GEN-01"""
    for name in ("bwm", "twm"):
        for path, generated in gen_asm.render(name).items():
            tracked = (isa.ROOT / path).read_text(encoding="utf-8")
            assert tracked == generated, path


@pytest.mark.parametrize("name", ["twm41", "wm64e40"])
def test_field_axis_five_points_per_instance(name: str) -> None:
    """Verifies: render, rules | Design: DES-ENC-210 | MRD ISB-02, REP-02, ENC-01"""
    machine = isa.derive(name)
    code = machine["code"]
    for fmt_name, fmt in code["formats"].items():
        for fname, fspec in fmt.items():
            lo, hi = fspec["min"], fspec["max"]
            mid = 0 if lo < 0 < hi else (lo + hi) // 2
            # Points 2, 3, 4: lower bound, interior (0 or midpoint), upper bound
            for val in (lo, mid, hi):
                fields = {k: 0 for k in fmt}
                fields[fname] = val
                encoded = codec.encode(code, fmt_name, fields)
                decoded = codec.decode(code, fmt_name, encoded)
                assert decoded[fname] == val
            # Points 1 and 5: one below minimum and one above maximum (refused)
            for bad in (lo - 1, hi + 1):
                fields = {k: 0 for k in fmt}
                fields[fname] = bad
                with pytest.raises(codec.EncodingError):
                    codec.encode(code, fmt_name, fields)


def test_twm41_roundtrip_values_agree_with_exact() -> None:
    """Verifies: render | Design: DES-ENC-210 | MRD ISB-02, REP-01, D16"""
    from gen.isb import exact

    machine = isa.derive("twm41")
    md = exact.Model.of(machine)
    generated = gen_asm.render("twm41")
    expected = generated["gen/isb/targets/twm41/roundtrip.expect"]
    rows = [line.split("#", 1)[0].strip() for line in expected.splitlines() if line and not line.lstrip().startswith("#")]
    assert len(rows) == 4 * len(machine["instructions"])
    for row in rows:
        parts = row.split()
        fields = {k: int(v) for k, v in (item.split("=", 1) for item in parts[2:])}
        if "imm" in fields:
            imm = fields["imm"]
            assert md.reg(imm) == imm
            pat = exact.to_pattern(md, imm)
            assert exact.from_pattern(md, pat) == imm
