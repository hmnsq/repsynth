# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Paired tests of DES-WM-INST (vector generation stability across widths)."""
from __future__ import annotations

import copy
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from repsynth import numeric, software  # noqa: E402


class _OracleRef:
    """Pure-Python adapter matching RefLib.fn() using the independent numeric oracles."""

    def __init__(self, sid: str, spec: dict):
        self.sid = sid
        self.spec = spec

    def fn(self, op: dict, digits: int):
        oracle = numeric.oracle_for(self.sid, self.spec, digits)
        return lambda a, b: oracle.op(op["name"], a, b)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_new_widths_leave_old_files(tmp_path):
    """Checks: vector generation | Design: DES-WM-INST-104 | MRD REP-02, D18

    Behaviour checked: regenerating existing widths leaves committed vector files byte-for-byte
    unchanged; adding new widths (41 trits for balanced_ternary, 128 bits for binary_integer)
    writes only the new width files and leaves pre-existing width files untouched with identical
    data rows.
    Command: python3 -m pytest tests/test_vectors.py::test_new_widths_leave_old_files
    """
    # Copy committed conformance/vectors into tmp_path so the repository tree is never mutated.
    work_vec = tmp_path / "conformance" / "vectors"
    shutil.copytree(ROOT / "conformance" / "vectors", work_vec)

    # 1. Regenerating all existing widths must be byte-for-byte identical to the committed files.
    pre_digests: dict[str, str] = {}
    for sid in ("balanced_ternary", "binary_integer", "packed_decimal"):
        spec = numeric.spec_of(sid, ROOT)
        ref = _OracleRef(sid, spec)
        for w in spec["domain"]["widths"]:
            for op in spec["operations"]:
                dst = numeric.vector_path(sid, op["name"], w["digits"], tmp_path)
                assert dst.is_file(), f"missing existing vector file: {dst}"
                pre_digests[str(dst.relative_to(tmp_path))] = _sha256(dst)
                content = "\n".join(numeric.vector_lines(sid, spec, op, w["digits"], ref)) + "\n"
                changed = software.write_if_changed(dst, content)
                assert not changed, f"regenerating existing width modified {dst.name}"

    # 2. Adding new widths (41 digits for balanced_ternary, 128 bits for binary_integer) writes
    #    distinct new files and leaves every pre-existing vector file untouched on disk.
    additions = [
        ("balanced_ternary", {"digits": 41, "register_bits": 84}),
        ("binary_integer", {"digits": 128, "register_bits": 128}),
    ]
    for sid, new_width in additions:
        base_spec = numeric.spec_of(sid, ROOT)
        ext_spec = copy.deepcopy(base_spec)
        ext_spec["domain"]["widths"].append(new_width)
        ref = _OracleRef(sid, ext_spec)

        # Write only the new width's files into tmp_path.
        new_digits = new_width["digits"]
        for op in ext_spec["operations"]:
            new_path = numeric.vector_path(sid, op["name"], new_digits, tmp_path)
            assert not new_path.exists()
            lines = numeric.vector_lines(sid, ext_spec, op, new_digits, ref)
            changed = software.write_if_changed(new_path, "\n".join(lines) + "\n")
            assert changed and new_path.is_file()
            head, rows = numeric.read_vectors(new_path)
            assert head["spec"] == sid
            assert head["op"] == op["name"]
            assert head["width"].startswith(f"{new_digits} ")
            assert len(rows) > 0

        # Confirm that every existing width's data rows computed under ext_spec match the
        # committed rows identically.
        for w in base_spec["domain"]["widths"]:
            for op in base_spec["operations"]:
                old_path = numeric.vector_path(sid, op["name"], w["digits"], tmp_path)
                _, old_rows = numeric.read_vectors(old_path)
                ext_lines = numeric.vector_lines(sid, ext_spec, op, w["digits"], ref)
                ext_data_rows = [
                    [int(tok, 16) for tok in ln.split()]
                    for ln in ext_lines
                    if not ln.startswith("#")
                ]
                assert ext_data_rows == old_rows, f"data rows drifted for {sid}/{op['name']}.{w['digits']}"

    # 3. Every pre-existing file's digest on disk must be completely unchanged.
    for rel, digest in pre_digests.items():
        assert _sha256(tmp_path / rel) == digest, f"existing vector file mutated: {rel}"
