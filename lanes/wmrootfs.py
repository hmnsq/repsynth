# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the root filesystem lane (ARC-ROOTFS): the staging roots of the other lanes merged into one root and made into an ext4 image for a virtio disk (SELF-02, SELF-05).

What goes in it, and what must not: merging, the minimal /etc, and the image. What must not: the initramfs of the first-login lane, which stays as it is.

Why this resolution: the image is assembled from roots made elsewhere; assembling is one concern with three steps.
Architecture and design: ARC-ROOTFS; DES-ROOTFS-101 to DES-ROOTFS-103.
"""
from __future__ import annotations


import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def merge(stages: list, out: Path):
    """the staging roots of D.5, the glibc and libstdc++ shared libraries, BusyBox, the encoding's locale, and E.8's packages → one root

    Errors and invariants: a path provided by two stages is refused, naming both
    Why a function of its own: it is one element of the design.
    Traces: MRD SELF-02 | Design: DES-ROOTFS-101
    Tested by: tests/os/test_rootfs.py::test_merge_refuses_conflict
    """
    import os
    import shutil
    # Directories are shared between stages; a file or a link may come from one stage only. Every stage is read before
    # anything is written, so a conflict leaves the output untouched.
    owner = {}
    for stage in map(Path, stages):
        if not stage.is_dir():
            raise FileNotFoundError("stage %s does not exist" % stage)
        for dirpath, dirnames, filenames in os.walk(stage):
            links = [d for d in dirnames if (Path(dirpath) / d).is_symlink()]
            for name in filenames + links:
                rel = (Path(dirpath) / name).relative_to(stage)
                if rel in owner:
                    raise FileExistsError("%s is provided by two stages: %s and %s" % (rel, owner[rel], stage))
                owner[rel] = stage
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for rel, stage in sorted(owner.items()):
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        shutil.copy2(stage / rel, dst, follow_symlinks=False)
    return out


def image(root: Path, size_mib: int):
    """→ root.ext4 by mke2fs -t ext4 -d <root> (e2fsprogs 1.47.4), no root privilege

    Errors and invariants: none beyond the types.
    Why a function of its own: mke2fs -d builds an image without mounting
    Traces: MRD SELF-02, SELF-05 | Design: DES-ROOTFS-102
    Tested by: tests/os/test_rootfs.py::test_image_lists_tools
    """
    import os
    import shutil
    import subprocess
    # mke2fs -d copies the tree into a new image without mounting it. It records each file's owner as it finds it, so
    # the files must look owned by root: under fakeroot they do. Without fakeroot (and not as root) the image would
    # carry the builder's user identifier; that is refused, not accepted silently.
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError("no root tree at %s" % root)
    if size_mib <= 0:
        raise ValueError("image size %r MiB is not positive" % (size_mib,))
    if shutil.which("mke2fs") is None:
        raise RuntimeError("mke2fs (e2fsprogs) is not installed")
    wrap = []
    if os.geteuid() != 0:
        if shutil.which("fakeroot") is None:
            raise RuntimeError("fakeroot is not installed: the image's files would be owned by user %d, not by root" % os.geteuid())
        wrap = ["fakeroot"]
    img = root.parent / "root.ext4"
    if img.exists():
        img.unlink()
    log = root.parent / "image.log"
    with log.open("a") as f:
        cmd = wrap + ["mke2fs", "-q", "-t", "ext4", "-L", "root", "-d", str(root), "-F", str(img), "%dM" % size_mib]
        f.write("$ %s\n" % " ".join(cmd))
        f.flush()
        if subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, check=False).returncode:
            raise RuntimeError("mke2fs failed; see %s" % log)
    return img


def etc_files(m: str):
    """→ /etc/passwd, group, shadow (root with no password, as the initramfs), fstab, hostname, apt/sources.list.d/local.list

    Errors and invariants: none beyond the types.
    Why a function of its own: it is one element of the design.
    Traces: MRD SELF-04 | Design: DES-ROOTFS-103
    Tested by: tests/os/test_rootfs.py::test_etc_files_minimal
    """
    # The same accounts as the first-login initramfs (root with no password), the root on the first virtio disk, and
    # the local package repository marked trusted until it is signed (AD-05).
    return {
        "etc/passwd": "root::0:0:root:/root:/bin/sh\n",
        "etc/group": "root:x:0:\n",
        "etc/shadow": "root::0:0:99999:7:::\n",
        "etc/fstab": "/dev/vda / ext4 defaults 0 1\nproc /proc proc defaults 0 0\nsysfs /sys sysfs defaults 0 0\n"
                     "devtmpfs /dev devtmpfs defaults 0 0\n",
        "etc/hostname": "%s\n" % m,
        "etc/apt/sources.list.d/local.list": "deb [trusted=yes] file:/var/local/repo local main\n"
                                             "deb-src [trusted=yes] file:/var/local/repo local main\n",
    }


def main(argv: list | None = None) -> int:
    """the lane's command → its steps in order: the minimal /etc, the merged root, the ext4 image

    Errors and invariants: exit status 1 at the first step that fails, naming the step; the steps never run out of order
    Why a function of its own: the lane's entry point, the head of the chain from command to steps to outputs (the spine)
    Traces: MRD SELF-02 | Design: DES-ROOTFS-104
    Tested by: tests/os/test_rootfs.py::test_main_runs_steps_in_order
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("m")
    ap.add_argument("--step", default="all", choices=["etc", "merge", "image", "all"])
    ap.add_argument("--size-mib", type=int, default=1024, help="size of the ext4 image")
    ap.add_argument("--stage", action="append", default=[], help="a further staging root to merge (repeatable)")
    a = ap.parse_args(argv)
    work = ROOT / ".cache" / "wmrootfs" / a.m
    etc_stage, root = work / "etc-stage", work / "root"

    def etc(m: str) -> Path:
        for rel, text in etc_files(m).items():
            (etc_stage / rel).parent.mkdir(parents=True, exist_ok=True)
            (etc_stage / rel).write_text(text, encoding="utf-8")
        return etc_stage

    def merged(m: str) -> Path:
        # the staging root of the cross-native lane (ARC-SELFHOST, DES-SELFHOST-107), the minimal /etc, and any
        # further stage named on the command line (the glibc and libstdc++ libraries, BusyBox, the locale, the packages)
        import shutil
        if root.exists():
            shutil.rmtree(root)   # the lane's own earlier output; nothing else is removed
        return merge([ROOT / ".cache" / "wmselfhost" / m / "stage", etc_stage, *map(Path, a.stage)], root)

    steps = {"etc": etc, "merge": merged, "image": lambda m: image(root, a.size_mib)}
    for name in (list(steps) if a.step == "all" else [a.step]):
        try:
            print(name, steps[name](a.m))
        except (OSError, RuntimeError, ValueError) as e:
            print("%s: %s" % (name, e), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
