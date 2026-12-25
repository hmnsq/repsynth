# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the one place where the harness obtains an upstream source tree (QEMU, binutils, GCC, glibc,
Linux, BusyBox, and the packages of the self-hosting and APT lanes) for the static checks and the lanes.

What goes in it: reading the pins (tools/pins.yaml), fetching an archive, verifying its SHA-256, unpacking it once
into the scratch cache. What must not: any build, configure or patch step; those belong to the lanes and checks that
call this module.

Why one file: every syntax and configure check and every lane needs the same three steps with the same refusal on a
checksum mismatch (DES-PRC-STATIC-111); held once, a pin changes in one place (AD-01, AD-13).
Architecture: ARC-PRC-STATIC. Design: DES-PRC-STATIC-111, DES-PRC-STATIC-112.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "tools" / "pins.yaml"


def pins() -> dict:
    """the pins of AD-13 and Part A.6: name, version, URL, SHA-256, the unpacked folder

    Errors and invariants: each entry complete; the URLs are those the testers' machines and this container both reach
    Why a function of its own: pins are data, read by the lanes and the checks alike
    Traces: MRD TCH-02 | Design: DES-PRC-STATIC-112
    Tested by: tests/tools/test_upstream.py::test_pins_complete
    """
    import yaml
    return {p["name"]: p for p in yaml.safe_load(PINS.read_text(encoding="utf-8"))["pins"]}


def tree(name: str) -> Path:
    """a pinned tool → its unpacked tree in the scratch cache

    Errors and invariants: fetches from the URL of pins.yaml, verifies SHA-256, unpacks once; a checksum mismatch raises and leaves nothing unpacked
    Why a function of its own: used by every syntax and configure check, so it is one function
    Traces: MRD PRC-06, TCH-02 | Design: DES-PRC-STATIC-111
    Tested by: tests/tools/test_upstream.py::test_checksum_mismatch_refused
    """
    import hashlib
    import os
    import tarfile
    import urllib.request
    pin = pins().get(name)
    if pin is None:
        raise LookupError(f"{name}: not pinned in {PINS.relative_to(ROOT)}")
    cache = Path(os.environ.get("REPSYNTH_UPSTREAM_CACHE", ROOT / ".cache" / "upstream"))
    tars, srcs = cache / "tar", cache / "src"
    tars.mkdir(parents=True, exist_ok=True)
    srcs.mkdir(parents=True, exist_ok=True)
    unpacked = srcs / pin["folder"]
    if unpacked.is_dir():
        return unpacked
    archive = tars / pin["url"].rsplit("/", 1)[1]
    if not archive.exists():
        part = archive.with_name(archive.name + ".part")
        with urllib.request.urlopen(pin["url"]) as r, part.open("wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        part.rename(archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != pin["sha256"]:
        rejected = archive.with_name(archive.name + ".rejected")
        archive.rename(rejected)   # kept, never deleted (BUILD_PROTOCOL.md section 5.3)
        raise ValueError(f"{name}: SHA-256 of {archive.name} is {digest}, the pin says {pin['sha256']}; kept as {rejected.name}")
    src = archive
    if pin.get("inner"):
        src = tars / Path(pin["inner"]).name
        if not src.exists():
            with tarfile.open(archive) as outer:
                member = outer.extractfile(pin["inner"])
                if member is None:
                    raise LookupError(f"{name}: {pin['inner']} is not in {archive.name}")
                src.write_bytes(member.read())
    with tarfile.open(src) as t:
        t.extractall(srcs, filter="data")
    if not unpacked.is_dir():
        raise LookupError(f"{name}: unpacking {src.name} did not give the folder {pin['folder']}")
    return unpacked


def main(argv: list | None = None) -> int:
    """a pinned name → its tree's path on standard output, for the shell scripts

    Errors and invariants: exit 1 with the reason when the tree cannot be had
    Why a function of its own: the shell scripts reach the pins through one command
    Traces: MRD PRC-06 | Design: DES-PRC-STATIC-118
    Tested by: tests/tools/test_upstream.py::test_main_prints_tree
    """
    import sys
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python3 tools/upstream.py <name>", file=sys.stderr)
        return 1
    try:
        print(tree(args[0]))
    except (LookupError, ValueError, OSError) as e:
        print(f"{args[0]}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
