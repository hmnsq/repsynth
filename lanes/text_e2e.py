# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""WP-A3 and WP-A6: a new text encoding through glibc's own iconv, then boot to first login with it.

Usage: python3 lanes/text_e2e.py [--spec spec/reps/text/swap_ab.yaml] [--step glibc|busybox|image|boot|all]

glibc   clone glibc 2.39 (the version of the pinned cross sysroot) into .cache/text_e2e/glibc-src; add the generated
        gconv module (gen/text/glibc.py gconv_module_source) as iconvdata/<name>.c, register it in iconvdata/Makefile
        (modules list) and iconvdata/gconv-modules (anchors read from glibc 2.39, beside ISO-8859-1); configure for
        riscv64-linux-gnu with the cross compiler and build; install into a staging root. A gconv module must be built
        here: glibc mangles the step function pointers that a module built outside its tree would have to call.
busybox fetch BusyBox 1.36.1, build it statically for riscv64 (getty, login, sh, poweroff).
image   an initramfs: BusyBox, the staged glibc (libc, iconv modules, gconv-modules), the locale built by localedef
        from the generated charmap, root with an empty password, getty on the serial console, and e2e_check: a static
        program calling iconv_open("<CHARSET>", "UTF-8") on "ABBA abba" and printing the bytes in hexadecimal.
boot    qemu-system-riscv64 -M virt with the P4.7 kernel; expect waits for "login:", logs in as root, runs e2e_check
        and compares the bytes with Table.encode (for swap_ab: 42 41 41 42 20 62 61 61 62), then powers off.

Acceptance (A6): the first login succeeds and e2e_check prints exactly the table's bytes. Results go to
reports/text/e2e.json. Every step records commands, exit codes and log paths; nothing is assumed to pass."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gen.text import encoding, glibc  # noqa: E402

W = ROOT / ".cache/text_e2e"
GLIBC_URL, GLIBC_TAG = "https://github.com/bminor/glibc.git", "glibc-2.39"
BUSYBOX_URL = "https://busybox.net/downloads/busybox-1.36.1.tar.bz2"
KERNEL = ROOT / ".cache/linux-build/arch/riscv/boot/Image"
CROSS = "riscv64-linux-gnu-"


def run(cmd, cwd=None, log=None, env=None, timeout=7200) -> int:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-018
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms"""
    with open(log, "a") if log else subprocess.DEVNULL as f:
        if log:
            f.write(f"$ {cmd if isinstance(cmd, str) else ' '.join(map(str, cmd))}\n")
            f.flush()
        return subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), stdout=f, stderr=subprocess.STDOUT, env=env, timeout=timeout).returncode


def insert_after(path: Path, pattern: str, line: str) -> None:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-019
    Tested by: none yet (phase 5 names one)"""
    text = path.read_text().splitlines(keepends=True)
    hits = [i for i, l in enumerate(text) if re.search(pattern, l)]
    if not hits:
        raise RuntimeError(f"anchor /{pattern}/ not found in {path}: read the file and update the lane")
    if any(line.strip() == l.strip() for l in text):
        return
    at = hits[0]
    while text[at].rstrip("\n").endswith("\\"):      # never split a backslash-continued make variable
        at += 1
    text.insert(at + 1, line + "\n")
    path.write_text("".join(text))


def step_glibc(t) -> dict:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-020
    Tested by: none yet (phase 5 names one)"""
    src, bld, stage, log = W / "glibc-src", W / "glibc-build", W / "stage", W / "glibc.log"
    if not src.exists():
        if run(["git", "clone", "-q", "--depth", "1", "--branch", GLIBC_TAG, GLIBC_URL, str(src)], log=log):
            return {"ok": False, "step": "clone", "log": str(log)}
    mod = t.charset_name
    (src / "iconvdata" / f"{mod}.c").write_text(glibc.gconv_module_source(t))
    insert_after(src / "iconvdata/Makefile", r"^\s*modules\s*:?=", f"modules += {mod}")
    insert_after(src / "iconvdata/gconv-modules", r"^module\s+INTERNAL\s+ISO-8859-1//", f"module\t{mod}//\t\tINTERNAL\t\t{mod}\t1\nmodule\tINTERNAL\t\t{mod}//\t\t{mod}\t1")
    bld.mkdir(parents=True, exist_ok=True)
    # Ubuntu's compilers define _FORTIFY_SOURCE by default; glibc must not be built with it (misc/syslog.c fails)
    env = dict(os.environ, CC=f"{CROSS}gcc", CXX=f"{CROSS}g++", CFLAGS="-g -O2 -U_FORTIFY_SOURCE")
    steps = [[str(src / "configure"), "--host=riscv64-linux-gnu", "--prefix=/usr", "--disable-werror", "--enable-kernel=4.15"],
             ["make", "-j3"], ["make", f"install_root={stage}", "install"]]
    for s in steps:
        rc = run(s, cwd=bld, log=log, env=env)
        if rc:
            return {"ok": False, "step": s[0] if s[0] != "make" else " ".join(s), "exit": rc, "log": str(log)}
    return {"ok": (stage / "usr/lib/gconv" / f"{mod}.so").exists(), "module": f"usr/lib/gconv/{mod}.so", "log": str(log)}


def step_busybox() -> dict:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-021
    Tested by: none yet (phase 5 names one)"""
    d, log = W / "busybox", W / "busybox.log"
    if not d.exists():
        W.mkdir(parents=True, exist_ok=True)
        if run(f"curl -sSL {BUSYBOX_URL} | tar -xj -C {W} && mv {W}/busybox-1.36.1 {d}", log=log):
            return {"ok": False, "step": "fetch", "log": str(log)}
    rc = run(f"make CROSS_COMPILE={CROSS} defconfig && sed -i 's/^# CONFIG_STATIC is not set/CONFIG_STATIC=y/; s/^CONFIG_TC=y/# CONFIG_TC is not set/' .config "
             f"&& make CROSS_COMPILE={CROSS} -j3 busybox", cwd=d, log=log)
    return {"ok": rc == 0 and (d / "busybox").exists(), "log": str(log)}


CHECK_C = r'''/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: GPL-3.0-only
   e2e_check: convert "ABBA abba" from UTF-8 with glibc's iconv to the encoding named on the command line. */
#include <iconv.h>
#include <stdio.h>
#include <string.h>
int main (int argc, char **argv)
{
  char in[] = "ABBA abba", out[64], *ip = in, *op = out;
  size_t il = strlen (in), ol = sizeof out;
  iconv_t cd = iconv_open (argc > 1 ? argv[1] : "AYE-SWAP-AB", "UTF-8");
  if (cd == (iconv_t) -1) { perror ("iconv_open"); return 2; }
  if (iconv (cd, &ip, &il, &op, &ol) == (size_t) -1) { perror ("iconv"); return 3; }
  printf ("E2E");
  for (char *p = out; p < op; p++) printf (" %02x", (unsigned char) *p);
  printf ("\n");
  return 0;
}
'''


def step_image(t) -> dict:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-022
    Tested by: none yet (phase 5 names one)"""
    root, log = W / "rootfs", W / "image.log"
    if root.exists():
        shutil.rmtree(root)
    for d in ("bin", "sbin", "etc", "dev", "proc", "sys", "root", "usr/lib/locale", "usr/bin"):
        (root / d).mkdir(parents=True, exist_ok=True)
    stage = W / "stage"
    if stage.exists():
        run(f"cp -a {stage}/. {root}/", log=log)
    shutil.copy2(W / "busybox/busybox", root / "bin/busybox")
    for app in ("sh", "getty", "login", "poweroff", "mount", "ls", "cat", "echo"):
        p = root / ("sbin" if app in ("getty", "poweroff") else "bin") / app
        if not p.exists():
            p.symlink_to("/bin/busybox")
    (root / "init").write_text("#!/bin/sh\nmount -t proc proc /proc\nmount -t sysfs sys /sys\nmount -t devtmpfs dev /dev\nexec /bin/busybox init\n")
    (root / "init").chmod(0o755)
    (root / "etc/inittab").write_text("::respawn:/sbin/getty -L 115200 ttyS0 vt100\n::ctrlaltdel:/sbin/poweroff\n")
    (root / "etc/passwd").write_text("root::0:0:root:/root:/bin/sh\n")
    (root / "etc/group").write_text("root:x:0:\n")
    (root / "etc/profile").write_text(f"export LANG=POSIX.{t.charset_name}\nexport LOCPATH=/usr/lib/locale\n")
    cm = glibc.write(t, W / "charmap")
    loc = glibc.build_locale(cm, root / "usr/lib/locale")
    (W / "image.log").open("a").write(f"localedef exit {loc.returncode}\n{loc.stderr[-1500:]}\n")
    (W / "e2e_check.c").write_text(CHECK_C)
    sysroot = ["--sysroot", str(stage)] if (stage / "usr/include/iconv.h").exists() else []
    rc = run([f"{CROSS}gcc", *sysroot, "-O2", "-o", str(root / "usr/bin/e2e_check"), str(W / "e2e_check.c")], log=log)
    if rc:
        return {"ok": False, "step": "e2e_check", "log": str(log)}
    img = W / "initramfs.cpio.gz"
    rc = run(f"cd {root} && find . | cpio -o -H newc 2>/dev/null | gzip -9 > {img}", log=log)
    return {"ok": rc == 0, "initramfs": str(img), "size": img.stat().st_size if img.exists() else 0, "log": str(log)}


def step_boot(t) -> dict:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-023
    Tested by: none yet (phase 5 names one)"""
    want = " ".join(f"{b:02x}" for b in t.encode("ABBA abba"))
    script = W / "boot.exp"
    script.write_text(f"""set timeout 240
spawn qemu-system-riscv64 -M virt -m 256M -nographic -kernel {KERNEL} -initrd {W / 'initramfs.cpio.gz'} -append "console=ttyS0 rdinit=/init"
expect "login:" {{ send "root\\r" }} timeout {{ puts "E2E_FAIL no login prompt"; exit 2 }}
expect "#" {{ send "/usr/bin/e2e_check {t.charset_name}\\r" }} timeout {{ puts "E2E_FAIL no shell"; exit 3 }}
expect -re "E2E( \\[0-9a-f\\]+)+" {{ set got $expect_out(0,string) }} timeout {{ puts "E2E_FAIL no output"; exit 4 }}
send "poweroff\\r"
expect eof
puts "GOT $got"
""")
    r = subprocess.run(["expect", str(script)], capture_output=True, text=True, timeout=600)
    m = re.search(r"GOT E2E((?: [0-9a-f]{2})+)", r.stdout)
    got = m.group(1).strip() if m else None
    return {"ok": got == want, "got": got, "want": want, "expect_exit": r.returncode, "tail": r.stdout[-800:]}


def main(argv=None) -> int:
    """Traces: MRD INT-19, TXT-01, TXT-02, TXT-03 | Design: DES-TXT-024
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms"""
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", default="spec/reps/text/swap_ab.yaml")
    ap.add_argument("--step", default="all", choices=["glibc", "busybox", "image", "boot", "all"])
    a = ap.parse_args(argv)
    W.mkdir(parents=True, exist_ok=True)
    t = encoding.load(ROOT / a.spec)
    res = {}
    order = ["glibc", "busybox", "image", "boot"] if a.step == "all" else [a.step]
    for s in order:
        res[s] = {"glibc": lambda: step_glibc(t), "busybox": step_busybox, "image": lambda: step_image(t), "boot": lambda: step_boot(t)}[s]()
        print(s, json.dumps(res[s])[:400])
        if not res[s]["ok"]:
            break
    out = ROOT / "reports/text/e2e.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1) + "\n")
    return 0 if all(v["ok"] for v in res.values()) and len(res) == len(order) else 1


if __name__ == "__main__":
    raise SystemExit(main())
