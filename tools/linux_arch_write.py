# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the writer of the Linux tree that the static checks of the port read: the lane's copy of the
pinned Linux 6.14.0 with arch/<m>/ written by its one producer (lanes/wmlinux.py kernel_tree, DES-LANE-LINUX-102).
It prints the tree's path, for tools/linux_prepare.sh.

What must not go in it: a second composition of arch/<m>/ (the carried script wrote gen/os/ports.linux_arch, which
writes some files two or three times, finding F-07, and then the lane's defconfig over the port's); any write into the
pinned tree; any absolute path of one machine (E19).

Why this resolution: the check reads the tree the build reads. Changed in phase 5 for E19 and DES-PRC-STATIC-113.
Usage: python3 -I tools/linux_arch_write.py [machine]      (default bwm)
Traces: MRD PRC-06, WMS-03 | Design: DES-PRC-STATIC-113, DES-LANE-LINUX-102
Tested by: tests/tools/test_upstream.py::test_scripts_read_pins
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lanes"))
import wmlinux  # the lane, found from this file's place (after the path is set)

if __name__ == "__main__":
    print(wmlinux.kernel_tree(sys.argv[1] if len(sys.argv) > 1 else "bwm"))
