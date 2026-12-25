# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC2 paired tests (written, not run in the design round). Run: python3 -m unittest tests/isb/test_priv.py -v"""
import copy
import sys
import unittest
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import isa  # noqa: E402
import priv  # noqa: E402


class Priv(unittest.TestCase):
    def test_base_family_unchanged(self):
        for n in ("bwm", "twm"):
            base = isa.derive(n)
            ext = priv.derive_priv(n)
            self.assertEqual(ext["instructions"][:len(base["instructions"])], base["instructions"])
            self.assertTrue(all(i.get("privileged") for i in ext["instructions"][len(base["instructions"]):]))

    def test_opcodes_free_and_unique(self):
        ext = priv.derive_priv("twm")
        ops = [i["opcode"] for i in ext["instructions"]]
        self.assertEqual(len(ops), len(set(ops)))
        self.assertTrue(all(50 <= i["opcode"] <= 63 for i in ext["instructions"] if i.get("privileged")))

    def test_planted_clash_refused(self):
        m = isa.derive("bwm")
        m = copy.deepcopy(m)
        m["instructions"] += [{"name": f"x{k}", "opcode": k} for k in range(50, 60)]
        with self.assertRaises(priv.PrivError):
            priv.allocate_opcodes(priv.load(), m)

    def test_csr_numbers_unique(self):
        nums = [c["number"] for c in priv.load()["csrs"]]
        self.assertEqual(len(nums), len(set(nums)))


if __name__ == "__main__":
    unittest.main(verbosity=2)


def test_devices_declared():
    """Verifies: wm_priv.yaml devices via derive_priv | Design: DES-WM-SPEC-101 | MRD WMS-01, SELF-05

    Behaviour checked: declares pic (goldfish_pic, 0x0C000000, size 0x1000, 32 inputs, external output),
    virtio (virtio-mmio, 0x10001000, stride 0x1000, size 0x200, count 8), lines (uart 0, virtio [1, 8]),
    cpu_lines (0: MTIP, 1: MEIP), clint, and ram_high.
    Command: python3 -m pytest tests/isb/test_priv.py::test_devices_declared
    """
    raw_devices = priv.load()["devices"]
    for name in ("bwm", "twm"):
        dv = priv.derive_priv(name)["priv"]["devices"]
        assert dv == raw_devices
        assert dv["pic"] == {
            "model": "goldfish_pic",
            "base": 0x0C000000,
            "size": 0x1000,
            "inputs": 32,
            "output": "external",
        }
        assert dv["virtio"] == {
            "model": "virtio-mmio",
            "base": 0x10001000,
            "stride": 0x1000,
            "size": 0x200,
            "count": 8,
        }
        assert dv["lines"] == {"uart": 0, "virtio": [1, 8]}
        assert dv["cpu_lines"] == {0: "MTIP", 1: "MEIP"}
        assert dv["clint"]["base"] == 0x02000000
        assert dv["clint"]["mtimecmp"] == 0x4000
        assert dv["clint"]["mtime"] == 0xBFF8
        assert dv["ram_high"] == {"base": 0x80000000}


def test_board_map_regions_disjoint(monkeypatch):
    """Verifies: board_map | Design: DES-WM-SPEC-102 | MRD WMS-01, SELF-05

    Behaviour checked: C-BOARD contains RAM, UART, finisher, CLINT, PIC, and eight virtio slots with
    disjoint address regions; overlapping regions, low ram_high, or oversized low RAM are refused.
    Command: python3 -m pytest tests/isb/test_priv.py::test_board_map_regions_disjoint
    """
    for name in ("bwm", "twm"):
        bm = priv.board_map(name)
        assert bm["name"] == name
        assert bm["ram"]["base"] == 0
        assert len(bm["virtio"]) == 8
        regions = bm["regions"]
        names = {r["name"] for r in regions}
        assert {"uart", "finisher", "clint", "pic"} | {f"virtio{i}" for i in range(8)} == names
        # Regions must be sorted by base, non-empty, and pairwise disjoint.
        bases = [r["base"] for r in regions]
        assert bases == sorted(bases)
        for r in regions:
            assert r["size"] > 0
        for a, b in zip(regions, regions[1:]):
            assert a["base"] + a["size"] <= b["base"], f"overlap: {a} and {b}"
        # Low RAM fits below lowest device; high RAM starts at or above highest device end.
        lowest_dev = regions[0]["base"]
        highest_end = max(r["base"] + r["size"] for r in regions)
        assert bm["ram"]["low_max"] == lowest_dev - bm["ram"]["base"]
        assert bm["ram"]["size"] <= bm["ram"]["low_max"]
        assert bm["ram"]["high_base"] >= highest_end

    # Negative check 1: overlapping device regions must raise PrivError naming both regions.
    base_p = priv.derive_priv("bwm")
    overlap_p = copy.deepcopy(base_p)
    overlap_p["priv"]["devices"]["pic"]["base"] = overlap_p["priv"]["devices"]["clint"]["base"] + 0x100
    monkeypatch.setattr(priv, "derive_priv", lambda _n: overlap_p)
    with pytest.raises(priv.PrivError, match=r"clint.*pic|pic.*clint"):
        priv.board_map("bwm")

    # Negative check 2: ram_high below device top must raise PrivError.
    low_high_p = copy.deepcopy(base_p)
    low_high_p["priv"]["devices"]["ram_high"]["base"] = 0x10000000
    monkeypatch.setattr(priv, "derive_priv", lambda _n: low_high_p)
    with pytest.raises(priv.PrivError, match="ram_high"):
        priv.board_map("bwm")

    # Negative check 3: default RAM size exceeding lowest device base must raise PrivError.
    big_ram_p = copy.deepcopy(base_p)
    big_ram_p["memory_map"]["ram"]["size"] = 0x04000000
    monkeypatch.setattr(priv, "derive_priv", lambda _n: big_ram_p)
    with pytest.raises(priv.PrivError, match="default RAM"):
        priv.board_map("bwm")


def test_board_map_lines_unique(monkeypatch):
    """Verifies: board_map | Design: DES-WM-SPEC-102 | MRD WMS-01, SELF-05

    Behaviour checked: every PIC line is unique and within PIC inputs, CLINT and PIC have distinct CPU lines
    (MTIP and MEIP), and duplicate, out-of-range, or mismatched lines are refused with PrivError.
    Command: python3 -m pytest tests/isb/test_priv.py::test_board_map_lines_unique
    """
    for name in ("bwm", "twm"):
        bm = priv.board_map(name)
        pic_lines = bm["pic_lines"]
        expected_devs = {"uart"} | {f"virtio{i}" for i in range(8)}
        assert set(pic_lines.keys()) == expected_devs
        vals = list(pic_lines.values())
        assert len(vals) == len(set(vals))
        assert all(0 <= line < bm["pic"]["inputs"] for line in vals)
        assert bm["uart"]["line"] == pic_lines["uart"]
        for slot in bm["virtio"]:
            assert slot["line"] == pic_lines[f"virtio{slot['slot']}"]
        assert bm["cpu_lines"] == {0: "MTIP", 1: "MEIP"}
        assert bm["clint"]["cpu_line"] == 0
        assert bm["pic"]["cpu_line"] == 1
        assert bm["clint"]["cpu_line"] != bm["pic"]["cpu_line"]

    base_p = priv.derive_priv("bwm")

    # Negative check 1: duplicate PIC line (uart collides with virtio0 on line 1).
    dup_line_p = copy.deepcopy(base_p)
    dup_line_p["priv"]["devices"]["lines"]["uart"] = 1
    monkeypatch.setattr(priv, "derive_priv", lambda _n: dup_line_p)
    with pytest.raises(priv.PrivError, match=r"uart.*virtio0|virtio0.*uart"):
        priv.board_map("bwm")

    # Negative check 2: PIC line outside declared inputs.
    oob_line_p = copy.deepcopy(base_p)
    oob_line_p["priv"]["devices"]["lines"]["uart"] = 32
    monkeypatch.setattr(priv, "derive_priv", lambda _n: oob_line_p)
    with pytest.raises(priv.PrivError, match="outside"):
        priv.board_map("bwm")

    # Negative check 3: virtio line range count mismatch.
    bad_range_p = copy.deepcopy(base_p)
    bad_range_p["priv"]["devices"]["lines"]["virtio"] = [1, 7]
    monkeypatch.setattr(priv, "derive_priv", lambda _n: bad_range_p)
    with pytest.raises(priv.PrivError, match="virtio lines"):
        priv.board_map("bwm")

    # Negative check 4: cpu_lines missing MEIP.
    bad_cpu_p = copy.deepcopy(base_p)
    bad_cpu_p["priv"]["devices"]["cpu_lines"] = {0: "MTIP"}
    monkeypatch.setattr(priv, "derive_priv", lambda _n: bad_cpu_p)
    with pytest.raises(priv.PrivError, match="MTIP and MEIP"):
        priv.board_map("bwm")


def test_validate_priv_catches_field_mismatch():
    """Verifies: validate_priv | Design: DES-WM-SPEC-103 | MRD WMS-01

    Behaviour checked: clean spec passes with no problems; duplicate causes, out-of-range or duplicate CSR numbers,
    missing or misnamed ip/ie fields, orphan ip/ie bits, and invalid cpu_lines are all reported.
    Command: python3 -m pytest tests/isb/test_priv.py::test_validate_priv_catches_field_mismatch
    """
    raw = priv.load()
    snapshot = copy.deepcopy(raw)
    assert priv.validate_priv(raw) == []
    assert raw == snapshot  # validate_priv is pure
    assert priv.validate_priv(priv.derive_priv("bwm")) == []

    # 1. Duplicate exception cause.
    p = copy.deepcopy(raw)
    p["traps"]["exceptions"]["breakpoint"] = p["traps"]["exceptions"]["illegal_instruction"]
    probs = priv.validate_priv(p)
    assert any("exception cause" in msg for msg in probs), probs

    # 2. Duplicate interrupt cause.
    p = copy.deepcopy(raw)
    p["traps"]["interrupts"]["external"] = p["traps"]["interrupts"]["timer"]
    probs = priv.validate_priv(p)
    assert any("interrupt cause" in msg for msg in probs), probs

    # 3. CSR number outside 12 bits.
    p = copy.deepcopy(raw)
    p["csrs"][0]["number"] = 0x1000
    probs = priv.validate_priv(p)
    assert any("does not fit 12 bits" in msg for msg in probs), probs

    # 4. Duplicate CSR number.
    p = copy.deepcopy(raw)
    p["csrs"][1]["number"] = p["csrs"][0]["number"]
    probs = priv.validate_priv(p)
    assert any("CSR number" in msg and "used twice" in msg for msg in probs), probs

    # 5. Missing interrupt bit in ip.
    p = copy.deepcopy(raw)
    ip_csr = next(c for c in p["csrs"] if c["name"] == "ip")
    del ip_csr["fields"]["MEIP"]
    probs = priv.validate_priv(p)
    assert any("external" in msg and "ip" in msg for msg in probs), probs

    # 6. Wrong field suffix in ie (MTIP instead of MTIE).
    p = copy.deepcopy(raw)
    ie_csr = next(c for c in p["csrs"] if c["name"] == "ie")
    ie_csr["fields"]["MTIP"] = ie_csr["fields"].pop("MTIE")
    probs = priv.validate_priv(p)
    assert any("ie bit 7" in msg and "MTIP" in msg for msg in probs), probs

    # 7. Orphan bit in ip not matching any interrupt cause.
    p = copy.deepcopy(raw)
    ip_csr = next(c for c in p["csrs"] if c["name"] == "ip")
    ip_csr["fields"]["MSIP"] = 3
    probs = priv.validate_priv(p)
    assert any("ip.MSIP" in msg for msg in probs), probs

    # 8. cpu_lines referencing a field absent from ip.
    p = copy.deepcopy(raw)
    p["devices"]["cpu_lines"][1] = "NO_SUCH_FIELD"
    probs = priv.validate_priv(p)
    assert any("NO_SUCH_FIELD" in msg for msg in probs), probs


def test_device_declaration_axis(tmp_path):
    """DES-DEV-201: priv.load_device on declarations derived from uart16550.yaml: registers of 1, 8, 32, and
    64 bits are permitted on bwm (64 = memory_word_bits), 128 bits is refused by name unless allow_limbs=True,
    two registers at one offset are refused, DMA width above addressable_bits is refused, and schema errors
    are refused with PrivError.
    Command: python3 -m pytest tests/isb/test_priv.py::test_device_declaration_axis
    """
    import yaml

    # Production uart16550 declaration loads cleanly with size 8.
    uart = priv.load_device("uart16550")
    assert uart["device"] == "uart16550"
    assert uart["size"] == 8

    base = yaml.safe_load((ROOT / "spec/reps/machine/devices/uart16550.yaml").read_text(encoding="utf-8"))

    # Five register-width points on bwm (64-bit memory word): 1, 8, 32, 64 permitted; 128 refused by name.
    for bits in (1, 8, 32, 64):
        doc = copy.deepcopy(base)
        doc["device"] = f"uart_b{bits}"
        doc["registers"][0]["bits"] = bits
        (tmp_path / f"uart_b{bits}.yaml").write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        loaded = priv.load_device(f"uart_b{bits}", root=tmp_path, machine="bwm")
        assert loaded["registers"][0]["bits"] == bits

    wide = copy.deepcopy(base)
    wide["device"] = "uart_b128"
    wide["registers"][0]["name"] = "WIDE_REG"
    wide["registers"][0]["bits"] = 128
    (tmp_path / "uart_b128.yaml").write_text(yaml.safe_dump(wide, sort_keys=False), encoding="utf-8")
    with pytest.raises(priv.PrivError, match="WIDE_REG"):
        priv.load_device("uart_b128", root=tmp_path, machine="bwm")
    # With DES-BUS-201 limb layout enabled, 128-bit register is permitted.
    loaded_wide = priv.load_device("uart_b128", root=tmp_path, machine="bwm", allow_limbs=True)
    assert loaded_wide["registers"][0]["bits"] == 128

    # Two registers at one offset must be refused naming both registers.
    dup = copy.deepcopy(base)
    dup["device"] = "uart_dup"
    dup["registers"][1]["offset"] = dup["registers"][0]["offset"]
    (tmp_path / "uart_dup.yaml").write_text(yaml.safe_dump(dup, sort_keys=False), encoding="utf-8")
    with pytest.raises(priv.PrivError, match="share offset"):
        priv.load_device("uart_dup", root=tmp_path, machine="bwm")

    # DMA width above addressable_bits (64 on bwm, 50 on twm) must be refused.
    dma_bad = copy.deepcopy(base)
    dma_bad["device"] = "uart_dma"
    dma_bad["dma_bits"] = 65
    (tmp_path / "uart_dma.yaml").write_text(yaml.safe_dump(dma_bad, sort_keys=False), encoding="utf-8")
    with pytest.raises(priv.PrivError, match="dma_bits"):
        priv.load_device("uart_dma", root=tmp_path, machine="bwm")

    # Schema violation (missing required key) must be refused with PrivError.
    bad_schema = copy.deepcopy(base)
    bad_schema["device"] = "uart_bad"
    del bad_schema["primitives"]
    (tmp_path / "uart_bad.yaml").write_text(yaml.safe_dump(bad_schema, sort_keys=False), encoding="utf-8")
    with pytest.raises(priv.PrivError, match="schema"):
        priv.load_device("uart_bad", root=tmp_path, machine="bwm")


def test_board_from_declarations_is_unchanged():
    """DES-DEV-202: board_map of bwm and twm built from the declarations equals, region by region and line by line,
    the expected board map dict from the fixed list.
    Command: python3 -m pytest tests/isb/test_priv.py::test_board_from_declarations_is_unchanged
    """
    expected_base = {
        "ram": {"base": 0, "size": 0x1000000, "low_max": 0x2000000, "high_base": 0x80000000},
        "regions": [
            {"name": "clint", "base": 0x02000000, "size": 0x10000},
            {"name": "pic", "base": 0x0C000000, "size": 0x1000},
            {"name": "uart", "base": 0x10000000, "size": 8},
            {"name": "virtio0", "base": 0x10001000, "size": 0x200},
            {"name": "virtio1", "base": 0x10002000, "size": 0x200},
            {"name": "virtio2", "base": 0x10003000, "size": 0x200},
            {"name": "virtio3", "base": 0x10004000, "size": 0x200},
            {"name": "virtio4", "base": 0x10005000, "size": 0x200},
            {"name": "virtio5", "base": 0x10006000, "size": 0x200},
            {"name": "virtio6", "base": 0x10007000, "size": 0x200},
            {"name": "virtio7", "base": 0x10008000, "size": 0x200},
            {"name": "finisher", "base": 0x10100000, "size": 0x1000},
        ],
        "uart": {"base": 0x10000000, "size": 8, "line": 0},
        "finisher": {"base": 0x10100000, "size": 0x1000},
        "clint": {"base": 0x02000000, "size": 0x10000, "mtimecmp": 0x4000, "mtime": 0xBFF8, "cpu_line": 0},
        "pic": {"model": "goldfish_pic", "base": 0x0C000000, "size": 0x1000, "inputs": 32, "cpu_line": 1},
        "virtio": [
            {"slot": i, "base": 0x10001000 + i * 0x1000, "size": 0x200, "line": 1 + i}
            for i in range(8)
        ],
        "pic_lines": {"uart": 0, **{f"virtio{i}": 1 + i for i in range(8)}},
        "cpu_lines": {0: "MTIP", 1: "MEIP"},
    }
    for name in ("bwm", "twm"):
        expected = {"name": name, **expected_base}
        assert priv.board_map(name) == expected, name
