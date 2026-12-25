# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the generator of the target descriptor of a machine (architecture AD-23; design DES-LANE-DESC-101
and 102; contract stack/contracts/J5-paras-repsynth.md): one YAML file per instance, bridges/J5/targets/<name>.yaml,
that tells paras and Hindawi's stack script everything they need to build and run on the machine, as the target
descriptor schema states it. Nothing in it is typed: the triple comes from the GCC port's naming, the word and code
facts from C-DATA and C-ENCODING, the QEMU command from the Linux lane, and `evidence` only from the lane that built
and booted on the author's laptop (from_ac/Q-030).

Usage: python3 tools/target_descriptor.py <instance> [--check] [--out-dir DIR]

What must not go in it: a build, a boot, or any value a definition can give.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "gen" / "isb"))

DEFAULT_OUT_DIR = ROOT.parent / "bridges" / "J5" / "targets"

DESCRIPTOR_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "repsynth target descriptor (DES-LANE-DESC-101)",
    "type": "object",
    "required": ["schema_version", "name", "triple", "word", "encoding", "qemu", "generated"],
    "additionalProperties": True,
    "properties": {
        "schema_version": {"type": "string", "minLength": 1},
        "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
        "triple": {"type": "string", "pattern": "^[a-z][a-z0-9_]*-unknown-linux-gnu$"},
        "word": {
            "type": "object",
            "required": [
                "register_bits",
                "container_bits",
                "memory_word_bits",
                "word_bytes",
                "byte_order",
                "address_bits",
                "addressable_bits",
                "abi",
            ],
            "additionalProperties": True,
            "properties": {
                "register_bits": {"type": "integer", "minimum": 1},
                "container_bits": {"type": "integer", "minimum": 1},
                "memory_word_bits": {"type": "integer", "minimum": 1},
                "word_bytes": {"type": "integer", "minimum": 1},
                "byte_order": {"enum": ["little", "big"]},
                "address_bits": {"type": "integer", "minimum": 1},
                "addressable_bits": {"type": "integer", "minimum": 1},
                "abi": {"type": "string", "minLength": 1},
            },
        },
        "encoding": {
            "type": "object",
            "required": [
                "id",
                "class",
                "insn_bits",
                "insn_bytes",
                "byte_order",
                "pc_unit",
                "pc_step",
                "insn_align",
            ],
            "additionalProperties": True,
            "properties": {
                "id": {"type": "string", "minLength": 1},
                "class": {"type": "string", "minLength": 1},
                "insn_bits": {"type": "integer", "minimum": 1},
                "insn_bytes": {"type": "integer", "minimum": 1},
                "byte_order": {"enum": ["little", "big"]},
                "pc_unit": {"type": "string", "minLength": 1},
                "pc_step": {"type": "integer", "minimum": 1},
                "insn_align": {"type": "integer", "minimum": 1},
            },
        },
        "qemu": {
            "type": "object",
            "required": ["binary", "machine", "command"],
            "additionalProperties": True,
            "properties": {
                "binary": {"type": "string", "minLength": 1},
                "machine": {"type": "string", "minLength": 1},
                "command": {
                    "type": "array",
                    "minItems": 1,
                    "items": {"type": "string", "minLength": 1},
                },
            },
        },
        "generated": {
            "type": "object",
            "required": ["definitions_sha256"],
            "additionalProperties": True,
            "properties": {
                "definitions_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            },
        },
        "sysroot": {"type": "string", "minLength": 1},
        "toolchain_bin": {"type": "string", "minLength": 1},
        "evidence": {
            "type": "object",
            "required": ["host", "date", "build_log", "toolchain_sha256"],
            "additionalProperties": True,
            "properties": {
                "host": {"type": "string", "minLength": 1},
                "date": {"type": "string", "minLength": 1},
                "build_log": {"type": "string", "minLength": 1},
                "boot_log": {"type": ["string", "null"]},
                "toolchain_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            },
        },
    },
    "if": {"required": ["evidence"]},
    "then": {"required": ["sysroot", "toolchain_bin"]},
}


def validate_descriptor(doc: dict) -> None:
    """Validate a target descriptor dict against DESCRIPTOR_SCHEMA (Draft 2020-12)."""
    validator = jsonschema.Draft202012Validator(DESCRIPTOR_SCHEMA)
    validator.validate(doc)


def check_against_datamodel(doc: dict, name: str | None = None) -> None:
    """Refuse a descriptor whose `word` fields diverge from datamodel.definition(isa.derive(name))."""
    import datamodel
    import isa

    inst = name or doc["name"]
    expected = datamodel.definition(isa.derive(inst))
    word = doc.get("word", {})
    for key in (
        "register_bits",
        "container_bits",
        "memory_word_bits",
        "word_bytes",
        "byte_order",
        "address_bits",
        "addressable_bits",
        "abi",
    ):
        if word.get(key) != expected[key]:
            raise ValueError(
                f"{inst}: descriptor word.{key}={word.get(key)!r} does not match datamodel {expected[key]!r}"
            )


def verify_evidence(doc: dict) -> None:
    """Refuse a descriptor whose `evidence` references missing log files."""
    if "evidence" not in doc:
        return
    ev = doc["evidence"]
    build_log = Path(ev["build_log"])
    if not build_log.is_file():
        raise FileNotFoundError(f"{doc.get('name')}: evidence build_log does not exist: {build_log}")
    boot_log = ev.get("boot_log")
    if boot_log is not None and not Path(boot_log).is_file():
        raise FileNotFoundError(f"{doc.get('name')}: evidence boot_log does not exist: {boot_log}")


def build_descriptor(name: str) -> dict:
    """Construct the target descriptor dictionary for a declared word-machine instance (never writing `evidence`)."""
    import codec
    import datamodel
    import isa

    if name not in isa.instances():
        raise ValueError(f"{name}: unknown word-machine instance (no GCC port target)")
    m = isa.derive(name)
    dm = datamodel.definition(m)
    enc = codec.definition(m)
    defs_sha = hashlib.sha256(
        json.dumps(m, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    doc = {
        "schema_version": "1",
        "name": name,
        "triple": f"{name}-unknown-linux-gnu",
        "word": {
            "register_bits": dm["register_bits"],
            "container_bits": dm["container_bits"],
            "memory_word_bits": dm["memory_word_bits"],
            "word_bytes": dm["word_bytes"],
            "byte_order": dm["byte_order"],
            "address_bits": dm["address_bits"],
            "addressable_bits": dm["addressable_bits"],
            "abi": dm["abi"],
        },
        "encoding": {
            "id": enc["id"],
            "class": enc["class"],
            "insn_bits": enc["insn_bits"],
            "insn_bytes": enc["insn_bytes"],
            "byte_order": enc["byte_order"],
            "pc_unit": enc["pc_unit"],
            "pc_step": enc["pc_step"],
            "insn_align": enc["insn_align"],
        },
        "qemu": {
            "binary": f"qemu-system-{name}",
            "machine": f"{name}-board",
            "command": [f"qemu-system-{name}", "-M", f"{name}-board", "-nographic", "-bios", "none"],
        },
        "generated": {
            "definitions_sha256": defs_sha,
        },
    }
    validate_descriptor(doc)
    return doc


def emit(name: str, out_dir: Path | None = None) -> Path:
    """an instance name -> the path of its descriptor, validated against DESCRIPTOR_SCHEMA

    Errors and invariants: refuses an unknown instance; `evidence` is never written here
    (DES-LANE-DESC-102 writes it, from a lane)
    Why a function of its own: one producer of the descriptor, checked by --check
    Traces: MRD TCH-02, D15, D19 | Design: DES-LANE-DESC-101
    Tested by: tests/tools/test_target_descriptor.py::test_descriptor_schema_axis
    """
    doc = build_descriptor(name)
    target_dir = Path(out_dir) if out_dir is not None else DEFAULT_OUT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / f"{name}.yaml"
    out_path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return out_path


def main(argv: list | None = None) -> int:
    """the command line: <instance> [--check] [--out-dir DIR]; --check compares the tracked descriptor with a fresh one

    Traces: MRD TCH-02 | Design: DES-LANE-DESC-101
    Tested by: tests/tools/test_target_descriptor.py::test_descriptor_schema_axis
    """
    ap = argparse.ArgumentParser(description="Emit or check a RepSynth target descriptor YAML file.")
    ap.add_argument("instance", help="Word-machine instance name (for example bwm or twm)")
    ap.add_argument("--check", action="store_true", help="Compare fresh output byte-for-byte with the existing descriptor")
    ap.add_argument("--out-dir", type=Path, default=None, help="Output directory (defaults to bridges/J5/targets)")
    a = ap.parse_args(argv)

    target_dir = a.out_dir if a.out_dir is not None else DEFAULT_OUT_DIR
    if not a.check:
        out_path = emit(a.instance, out_dir=target_dir)
        print(out_path)
        return 0

    tracked = target_dir / f"{a.instance}.yaml"
    if not tracked.is_file():
        print("differs")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        fresh = emit(a.instance, out_dir=Path(tmp))
        if fresh.read_bytes() == tracked.read_bytes():
            print("identical")
            return 0
        print("differs")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
