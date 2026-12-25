# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Release ISO (item D): a Debian live image for x86-64 laptops, built by reuse with live-build, carrying the
author's text encoding through every layer that does not need a rebuilt C library:
  - the charmap and the locale built from it (gen/text/glibc.py; LANG set system-wide);
  - the console font and keymap generated from the table (gen/text/console.py; set by console-setup at boot);
  - iconv over the charmap (glibc's iconv program reads charmap files: `iconv -f <charmap>`), wrapped as `indic-iconv`;
  - repsynth with its lanes and the Colab notebook, QEMU, the RISC-V cross compiler and gdb-multiarch;
  - the Docker image's RISC-V Linux boot files when present (the `indic-boot` command boots them in QEMU).
The gconv module (iconv() inside programs) needs glibc rebuilt for the distribution's version; that remains the
Docker image's and the word-machine lane's job, and is stated in the image's README.

Usage (on a Debian or Ubuntu laptop with live-build installed, as root):
  python3 lanes/iso.py config [--encoding spec/reps/text/swap_ab.yaml]   # writes .cache/iso/config/
  python3 lanes/iso.py build                                             # lb build in that folder (about 30 min)
Paired tests: tests/test_iso.py (written, not run)."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gen.text import console, encoding, glibc  # noqa: E402

W = ROOT / ".cache/iso/config"
NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
FONT_SOURCE = Path("/usr/share/consolefonts/Lat15-Fixed16.psf.gz")
PACKAGES = ["locales", "kbd", "console-setup", "fonts-noto-core", "python3", "python3-yaml", "python3-pip", "git",
            "qemu-system-misc", "gcc-riscv64-linux-gnu", "gdb-multiarch", "build-essential", "live-boot", "systemd-sysv"]


def lb_config_cmd() -> list:
    """Traces: MRD REL-01, REL-02, REL-03, REL-04 | Design: DES-REL-001
    Tested by: tests/test_iso.py::test_files"""
    return ["lb", "config", "--distribution", "bookworm", "--architectures", "amd64", "--binary-images", "iso-hybrid",
            "--iso-application", "repsynth Indic stack", "--iso-publisher", "AyeAI", "--iso-volume", "REPSYNTH_0_3_3",
            "--bootappend-live", "boot=live components quiet"]


def files(t, font_source: Path = FONT_SOURCE) -> dict:
    """{path inside the live-build config: bytes or text} for an encoding table t.

    Traces: MRD REL-01, REL-02, REL-03, REL-04 | Design: DES-REL-002
    Tested by: tests/test_iso.py::test_files
    """
    cs = t.charset_name
    out = {}
    out["config/package-lists/indic.list.chroot"] = "\n".join(PACKAGES) + "\n"
    out[f"config/includes.chroot/usr/share/i18n/charmaps/{cs}"] = glibc.charmap(t)
    out["config/includes.chroot/etc/default/locale"] = f"LANG=POSIX.{cs}\n"
    out["config/includes.chroot/etc/profile.d/indic.sh"] = f"# {NOTICE}\n# SPDX-License-Identifier: GPL-3.0-only\nexport LANG=POSIX.{cs}\nexport LOCPATH=/usr/lib/locale\n"
    if font_source.exists():
        out[f"config/includes.chroot/usr/share/consolefonts/{cs}.psfu"] = console.font(t, font_source)
    out[f"config/includes.chroot/usr/share/keymaps/{cs}.map"] = console.keymap(t)
    out["config/includes.chroot/etc/default/console-setup"] = f'# {NOTICE}\nACTIVE_CONSOLES="/dev/tty[1-6]"\nCHARMAP="UTF-8"\nFONT="{cs}.psfu"\n'
    out["config/includes.chroot/usr/local/bin/indic-iconv"] = (
        f"#!/bin/sh\n# {NOTICE}\n# SPDX-License-Identifier: GPL-3.0-only\n# iconv through the encoding's charmap: indic-iconv to|from < input\n"
        f'C=/usr/share/i18n/charmaps/{cs}\ncase "$1" in to) exec iconv -f UTF-8 -t "$C" ;; from) exec iconv -f "$C" -t UTF-8 ;; *) echo "indic-iconv to|from" >&2; exit 2 ;; esac\n')
    out["config/includes.chroot/usr/local/bin/indic-boot"] = (
        f"#!/bin/sh\n# {NOTICE}\n# SPDX-License-Identifier: GPL-3.0-only\n# boot the RISC-V Indic Linux of the Docker image (boot files in /opt/indic-boot)\n"
        'exec qemu-system-riscv64 -M virt -m 256M -nographic -kernel /opt/indic-boot/Image -initrd /opt/indic-boot/initramfs.cpio.gz -append "console=ttyS0 rdinit=/init"\n')
    out["config/hooks/normal/9000-indic-locale.hook.chroot"] = (
        f"#!/bin/sh\n# {NOTICE}\n# SPDX-License-Identifier: GPL-3.0-only\nset -e\n"
        f"localedef -f /usr/share/i18n/charmaps/{cs} -i POSIX /usr/lib/locale/POSIX.{cs} || localedef -f /usr/share/i18n/charmaps/{cs} -i C /usr/lib/locale/POSIX.{cs}\n"
        f"loadkeys -b /usr/share/keymaps/{cs}.map > /dev/null 2>&1 || true\n"
        "chmod +x /usr/local/bin/indic-iconv /usr/local/bin/indic-boot\n"
        "git clone -q --depth 1 https://github.com/hmnsq/repsynth.git /opt/repsynth || true\n")
    out["config/includes.chroot/opt/README-indic.txt"] = (
        f"{NOTICE}\nrepsynth 0.3.3 live image. The locale, console font, keymap and iconv use the encoding {cs}.\n"
        "iconv() inside programs needs the gconv module, which needs glibc rebuilt: use the Docker image repsynth-indic for that.\n"
        "Commands: indic-iconv to|from, indic-boot (needs /opt/indic-boot from the Docker image's export).\n")
    return out


def config(encoding_spec: str, boot_dir: Path | None = None) -> Path:
    """Traces: MRD REL-01, REL-02, REL-03, REL-04 | Design: DES-REL-003
    Tested by: none yet (phase 5 names one)"""
    t = encoding.load(ROOT / encoding_spec)
    if W.exists():
        shutil.rmtree(W)
    W.mkdir(parents=True)
    subprocess.run(lb_config_cmd(), cwd=W, check=True)
    for rel, data in files(t).items():
        p = W / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        (p.write_bytes if isinstance(data, bytes) else p.write_text)(data)
        if rel.endswith((".chroot", "indic-iconv", "indic-boot")) and "hooks" in rel or rel.endswith(("indic-iconv", "indic-boot")):
            p.chmod(0o755)
    if boot_dir and (boot_dir / "Image").exists():
        d = W / "config/includes.chroot/opt/indic-boot"
        d.mkdir(parents=True, exist_ok=True)
        for f in ("Image", "initramfs.cpio.gz"):
            shutil.copy2(boot_dir / f, d / f)
    return W


def build() -> Path:
    """Traces: MRD REL-01, REL-02, REL-03, REL-04 | Design: DES-REL-004
    Tested by: none yet (phase 5 names one)"""
    if subprocess.run(["lb", "build"], cwd=W).returncode:
        raise SystemExit("lb build failed; see the output above")
    return next(W.glob("*.iso"))


def main(argv=None) -> int:
    """Traces: MRD REL-01, REL-02, REL-03, REL-04 | Design: DES-REL-005
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms"""
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["config", "build"])
    ap.add_argument("--encoding", default="spec/reps/text/swap_ab.yaml")
    ap.add_argument("--boot", default=str(Path.home() / "work/indic-out"), help="folder with Image and initramfs.cpio.gz (Docker export)")
    a = ap.parse_args(argv)
    print(config(a.encoding, Path(a.boot)) if a.step == "config" else build())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
