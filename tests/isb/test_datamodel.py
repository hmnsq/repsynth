# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of gen/isb/datamodel.py (AD-19; DES-DATA-201 to DES-DATA-205), written in phase 4 as skeletons that
refuse. Work item WI-DATA-01 fills them at the points of each axis named in docs/build/02_DESIGN.md, part C.5b.
"""


def test_definition_of_bwm_equals_today():
    """Verifies: definition | Design: DES-DATA-201 | MRD REP-02

    Behaviour checked: for bwm and twm the derived word_bytes, accesses, address_bits and register roles equal the constants the generators hold today (8 bytes; 8, 4 and 1 byte accesses; 64; the wm16 roles)
    """
    import copy
    import sys
    from pathlib import Path
    import pytest
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "isb"), str(root / "gen" / "os")]
    import datamodel
    import isa
    for n in ("bwm", "twm"):
        d = isa.derive(n)["data"]
        assert (d["register_bits"], d["memory_word_bits"], d["word_bytes"], d["byte_order"], d["address_bits"]) == (64, 64, 8, "little", 64)
        assert [(a["instruction"], a["direction"], a["bytes"], a["word"]) for a in d["accesses"]] == [
            ("ld", "load", 8, True), ("st", "store", 8, True), ("sb", "store", 1, False), ("sw", "store", 4, False), ("lb", "load", 1, False)]
        assert d["abi"] == "wm16" and d["registers"]["count"] == 16
        datamodel.require(isa.derive(n), "a consumer", "WI-X")        # accepted: the model the consumers were written for
    # what a register can hold of an address: all 64 bits in binary, under 2^51 in 32 trits (finding F-26)
    assert isa.derive("bwm")["data"]["addressable_bits"] == 64 and isa.derive("twm")["data"]["addressable_bits"] == 50
    with pytest.raises(datamodel.UnsupportedDataModel, match="WI-X"):
        datamodel.require(isa.derive("wm128"), "a consumer", "WI-X")


def test_storage_axis():
    """Verifies: definition | Design: DES-DATA-201 | MRD REP-02, REP-01

    Behaviour checked: storage bits at 63, 64 and 65 give 8, 8 and 9 bytes; the declared instances (32 bits in 7-bit limbs, 82 bits for 41 trits, 128 bits) give their own; a width of 0 is refused
    """
    import copy
    import sys
    from pathlib import Path
    import pytest
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "isb"), str(root / "gen" / "os")]
    import datamodel
    import isa
    # the declared instances: the register and the memory word are different widths when core and memory differ
    want = {"bwm": (64, 64, 8), "twm": (64, 64, 8), "twm41": (82, 64, 8), "wm128": (128, 128, 16), "wm32l7": (32, 32, 4), "wm64e40": (64, 64, 8)}
    for n, (reg, mem, nbytes) in want.items():
        d = isa.derive(n)["data"]
        assert (d["register_bits"], d["memory_word_bits"], d["word_bytes"]) == (reg, mem, nbytes), n
        assert [a["bytes"] for a in d["accesses"] if a["word"]] == [nbytes, nbytes], n
    # the byte boundary at its points: one bit below, on it, one above; and the lower bound of the axis
    m = isa.derive("bwm")
    for bits, nbytes in ((63, 8), (64, 8), (65, 9), (8, 1), (1, 1)):
        probe = copy.deepcopy(m)
        probe["host"]["value_bits"] = bits
        probe["instructions"] = [i for i in probe["instructions"] if i["name"] in ("ld", "st")]
        assert datamodel.definition(probe)["word_bytes"] == nbytes, bits
    zero = copy.deepcopy(m)
    zero["host"]["value_bits"] = 0
    with pytest.raises(datamodel.DataModelError):
        datamodel.definition(zero)
    # a sub-word access wider than the memory word is refused (32-bit store on a 16-bit word); equal to it is accepted
    narrow = copy.deepcopy(m)
    narrow["host"]["value_bits"] = 16
    with pytest.raises(datamodel.DataModelError, match="sw"):
        datamodel.definition(narrow)
    assert isa.derive("wm32l7")["data"]["word_bytes"] == 4


def test_refuses_bad_roles():
    """Verifies: definition | Design: DES-DATA-201 | MRD WMS-04

    Behaviour checked: a role on a register outside the count, two roles on one register, and an access wider than the word are each refused by name
    """
    import copy
    import sys
    from pathlib import Path
    import pytest
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "isb"), str(root / "gen" / "os")]
    import datamodel
    import isa
    m = isa.derive("bwm")
    good = datamodel.load_abi("wm16")
    datamodel.check_roles(good, 16)
    def bad(change, count=16):
        abi = copy.deepcopy(good)
        change(abi)
        with pytest.raises(datamodel.DataModelError):
            datamodel.check_roles(abi, count)
    bad(lambda a: None, count=15)                                             # ra is register 15: one below the needed count
    datamodel.check_roles(good, 17)                                           # one above: accepted
    bad(lambda a: a["registers"].__setitem__("sp", 16))                       # a role outside the registers
    bad(lambda a: a["registers"].__setitem__("sp", -1))
    bad(lambda a: a["registers"].__setitem__("sp", a["registers"]["ra"]))     # two special roles on one register
    bad(lambda a: a["registers"].__setitem__("zero", 1))                      # the zero register as an argument
    bad(lambda a: a["registers"]["args"].append(1))                           # an argument register twice
    bad(lambda a: a["registers"]["callee_saved"].append(2))                   # callee-saved and argument
    bad(lambda a: a["syscall"].__setitem__("number_reg", 1))                  # the number register among the arguments
    with pytest.raises(datamodel.DataModelError):
        datamodel.definition(m, register_count=8)


def test_wm16_equals_carried_abi():
    """Verifies: spec/reps/machine/abi/wm16.yaml | Design: DES-DATA-202 | MRD WMS-04

    Behaviour checked: the declared convention equals contract.ABI and the contract's syscall entry of today, value for value
    """
    import copy
    import sys
    from pathlib import Path
    import pytest
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "isb"), str(root / "gen" / "os")]
    import datamodel
    import isa
    import contract
    abi = datamodel.load_abi("wm16")
    assert dict(count=16, **abi["registers"]) == contract.ABI
    assert abi["syscall"] == {"instruction": "ecall", "number_reg": 8, "arg_regs": [1, 2, 3, 4, 5, 6], "ret_reg": 1}


def test_instance_selects_abi():
    """Verifies: isa.derive | Design: DES-DATA-203 | MRD REP-02

    Behaviour checked: an instance without an abi parameter gets wm16; one that names another file gets that file's roles; a file with a role outside the register count is refused
    """
    import copy
    import sys
    from pathlib import Path
    import pytest
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "isb"), str(root / "gen" / "os")]
    import datamodel
    import isa
    import yaml
    for n in ("bwm", "twm", "twm41", "wm128", "wm32l7", "wm64e40"):
        assert isa.derive(n)["data"]["abi"] == "wm16", n
    other = copy.deepcopy(datamodel.load_abi("wm16"))
    other["id"] = "swapped"
    other["registers"]["callee_saved"] = [10, 11]
    d = datamodel.definition(isa.derive("bwm"), abi=other)
    assert d["abi"] == "swapped" and d["registers"]["callee_saved"] == [10, 11]
    # a convention named by path is read from that path; a file whose id is not its name is refused
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "abi").mkdir()
        (Path(t) / "abi" / "swapped.yaml").write_text(yaml.safe_dump(other), encoding="utf-8")
        assert datamodel.load_abi("abi/swapped.yaml", Path(t))["id"] == "swapped"
        (Path(t) / "abi" / "wrong.yaml").write_text(yaml.safe_dump(other), encoding="utf-8")
        with pytest.raises(datamodel.DataModelError):
            datamodel.load_abi("abi/wrong.yaml", Path(t))


def test_limbs_axis():
    """DES-BUS-201: datamodel.limbs for widths 1, word - 1, word, word + 1, 2 * word and 128 on bwm (64-bit word:
    1, 1, 1, 2, 2, 2), wm128 (128-bit word: 1, 1, 1, 2, 2, 1), wm32l7 (32-bit word: 1, 1, 1, 2, 2, 4), and
    twm41 (64-bit memory word despite 82-bit register); width <= 0 or bool refused.
    Command: python3 -m pytest tests/isb/test_datamodel.py::test_limbs_axis
    """
    import sys
    from pathlib import Path
    import pytest

    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / "gen" / "isb"), str(root / "gen" / "os")]
    import datamodel
    import isa

    cases = [
        ("bwm", 64, [1, 1, 1, 2, 2, 2]),
        ("wm128", 128, [1, 1, 1, 2, 2, 1]),
        ("wm32l7", 32, [1, 1, 1, 2, 2, 4]),
        ("twm41", 64, [1, 1, 1, 2, 2, 2]),
    ]
    for name, word, expected in cases:
        m = isa.derive(name)
        assert m["data"]["memory_word_bits"] == word, name
        widths = [1, word - 1, word, word + 1, 2 * word, 128]
        got = [datamodel.limbs(m, w) for w in widths]
        assert got == expected, f"{name}: got {got}, expected {expected}"

    bwm = isa.derive("bwm")
    for bad in (0, -1, -64, False, True):
        with pytest.raises(datamodel.DataModelError):
            datamodel.limbs(bwm, bad)
