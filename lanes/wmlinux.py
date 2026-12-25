# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""G6 Linux first login on a word machine (docs/DESIGNS_OPEN_ITEMS.md G6): pinned Linux plus the generated
arch/<m> (gen/os/ports.py linux_arch), the kernel built with the RC3 toolchain, a BusyBox userland, an initramfs
carrying the text-encoding locale (as lane A6), and a QEMU boot to the login prompt on the RC2 machine.

Every function writes under .cache/wmlinux/<m>/ and returns a path or a transcript; nothing here is run in the design
round. Preconditions, stated plainly: RC2 adopted and implemented in QEMU (G1), the RC3 toolchain installed at
.cache/wmtools/<m>-prefix, and a Linux C library for <m> (D-005: no musl or glibc arch port exists yet; userland()
refuses with that message until a sysroot is placed at .cache/wmlinux/<m>/sysroot).

Usage: python3 lanes/wmlinux.py <m> [--encoding spec/reps/text/swap_ab.yaml] [--step tree|kernel|userland|initramfs|boot|all]
Paired tests: tests/os/test_wmlinux.py (written, not run)."""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "gen/os"))
import contract  # noqa: E402

# DES-LANE-LINUX-101: the constants LINUX, GLIBC and BUSYBOX are removed. The sources are the pins of
# tools/pins.yaml (Linux 6.14.0 by AD-13, glibc 2.41, BusyBox 1.36.1), fetched and verified by tools/upstream.py, so
# the lane, the static checks and the testers read one table and no version is written twice (E15 closed by data).
W = ROOT / ".cache/wmlinux"


def _pinned(name: str) -> Path:
    """a pinned name → the unpacked, verified tree of tools/upstream.py; the lane copies it and never writes into it

    Errors and invariants: LookupError for a name that is not pinned; ValueError for a checksum mismatch (upstream.tree)
    Why a function of its own: the three sources of the lane are reached the same way, through one table
    Traces: MRD TCH-02, WMS-03 | Design: DES-LANE-LINUX-101
    Tested by: tests/os/test_wmlinux.py::test_pins_from_table
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import upstream
    return upstream.tree(name)


def _pin_version(name: str) -> str:
    """a pinned name → its version string in tools/pins.yaml (for configure options that name a version)

    Errors and invariants: LookupError for a name that is not pinned
    Why a function of its own: the glibc and kernel versions given to configure come from the same table as the trees
    Traces: MRD TCH-02, WMS-03 | Design: DES-LANE-LINUX-101
    Tested by: tests/os/test_wmlinux.py::test_pins_from_table
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import upstream
    pin = upstream.pins().get(name)
    if pin is None:
        raise LookupError(f"{name}: not pinned in tools/pins.yaml")
    return str(pin["version"])


class WmLinuxError(RuntimeError):
    """Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-001
    Tested by: none yet (phase 5 names one)"""
    pass


def _work(m: str) -> Path:
    """Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-002
    Tested by: none yet (phase 5 names one)"""
    d = W / m
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cross(m: str) -> str:
    """Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-003
    Tested by: none yet (phase 5 names one)"""
    return str(ROOT / f".cache/wmtools/{m}-prefix/bin/{m}-elf-")


def _run(cmd, cwd=None, log: Path | None = None, env=None) -> int:
    """Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-004
    Tested by: tests/test_site.py::test_site_works_from_disk"""
    r = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, text=True, errors="replace", env=env)
    if log:
        with log.open("a") as f:
            f.write(f"$ {cmd}\nexit {r.returncode}\n{r.stdout[-4000:]}\n{r.stderr[-4000:]}\n")
    return r.returncode


def defconfig(m: str) -> str:
    """arch/<m>/configs/defconfig: the smallest kernel that reaches an initramfs shell on the serial console.

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-005
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    return "\n".join([
        "# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.", "# SPDX-License-Identifier: GPL-2.0-only",
        "CONFIG_BLK_DEV_INITRD=y", "CONFIG_RD_GZIP=y", "CONFIG_DEVTMPFS=y", "CONFIG_DEVTMPFS_MOUNT=y", "CONFIG_PROC_FS=y",
        "CONFIG_SYSFS=y", "CONFIG_TTY=y", "CONFIG_PRINTK=y", "CONFIG_BINFMT_ELF=y", "CONFIG_BINFMT_SCRIPT=y",
        "CONFIG_HZ_100=y", "CONFIG_SERIAL_8250=y", "CONFIG_SERIAL_8250_CONSOLE=y", "CONFIG_SERIAL_8250_NR_UARTS=1",
        "CONFIG_SERIAL_8250_RUNTIME_UARTS=1", "CONFIG_UNIX98_PTYS=y", "CONFIG_TMPFS=y", "CONFIG_FUTEX=y", "CONFIG_SHMEM=y", "# CONFIG_MODULES is not set", "# CONFIG_SMP is not set", "# CONFIG_NET is not set", ""])


def kernel_tree(m: str) -> Path:
    """Export pinned Linux into .cache/wmlinux/<m>/linux (fresh each call), write linux_arch(machine_contract(m))
    and the defconfig. Returns the tree. Raises WmLinuxError if the contract is incomplete.

    Changed in phase 5 (DES-LANE-LINUX-101, DES-LANE-LINUX-102): the tree is a copy of the pinned Linux 6.14.0, and
    every file of arch/<m>/, the defconfig included, comes from gen/os/linux.arch_files, one producer per file; the
    lane's defconfig(m) is no longer written over it.
    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-006, DES-LANE-LINUX-102
    Tested by: tests/os/test_wmlinux.py::test_kernel_tree_uses_one_producer
    """
    mc = contract.machine_contract(m)
    bad = contract.validate_contract(mc)
    if bad:
        raise WmLinuxError(f"{m}: machine contract incomplete: {bad}")
    d = _work(m)
    src, tree = _pinned("linux"), d / "linux"
    if tree.exists():
        shutil.rmtree(tree)          # the lane's own copy, rebuilt each call; the pinned tree is never touched
    shutil.copytree(src, tree, symlinks=True)
    import linux   # gen/os/linux (DES-LANE-LINUX-102): one producer per file, the defconfig included
    for path, text in linux.arch_files(mc).items():
        p = tree / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return tree


def build_kernel(m: str) -> Path:
    """make ARCH=<m> CROSS_COMPILE=<m>-elf- defconfig vmlinux in the tree. Returns vmlinux; raises with the log path
    on failure (the first failures are expected to name arch pieces linux_arch does not yet generate).

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-007
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    tree = _work(m) / "linux"
    if not tree.exists():
        raise WmLinuxError(f"{m}: run kernel_tree first")
    log = _work(m) / "kernel.log"
    if not (toolchain_bin(m) / f"{m}-linux-gnu-gcc").exists():
        toolchain(m)
    env = {"ARCH": m, "CROSS_COMPILE": f"{toolchain_bin(m)}/{m}-linux-gnu-"}   # ELF64 Linux triple (D-006)
    mk = ["make", f"ARCH={m}", f"CROSS_COMPILE={env['CROSS_COMPILE']}", "-j4"]
    if _run(mk + ["defconfig"], cwd=tree, log=log) or _run(mk + ["Image"], cwd=tree, log=log):
        raise WmLinuxError(f"{m}: kernel build failed; see {log}")
    return tree / f"arch/{m}/boot/Image"     # raw image: the board loads it at physical 0


def linux_headers(m: str) -> Path:
    """Linux UAPI headers of the word-machine arch into the sysroot (make headers_install). Returns the sysroot.

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-008
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    d = _work(m)
    tree, sysroot = d / "linux", d / "sysroot"
    if not tree.exists():
        kernel_tree(m)
    if _run(["make", f"ARCH={m}", "headers_install", f"INSTALL_HDR_PATH={sysroot / 'usr'}"], cwd=tree, log=d / "headers.log"):
        raise WmLinuxError(f"{m}: headers_install failed; see {d / 'headers.log'}")
    return sysroot


def toolchain(m: str) -> Path:
    """binutils and a stage-1 GCC for <m>-linux-gnu (lanes/wmtools.py with triple linux-gnu; D-006 ELF64, gap 5 TLS),
    with the sysroot. Returns the bin directory.

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-009
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    sys.path.insert(0, str(ROOT / "lanes"))
    import wmtools
    sysroot = _work(m) / "sysroot"
    b = wmtools.binutils(m, "linux-gnu")
    wmtools.gcc_stage1(m, "linux-gnu", [f"--with-sysroot={sysroot}", f"--with-glibc-version={_pin_version('glibc')}"])
    return b.prefix / "bin"


def glibc_static(m: str, encoding: str = "spec/reps/text/swap_ab.yaml") -> Path:
    """glibc 2.41 with the generated port (gen/os/glibc_port.py), configured for <m>-linux-gnu against the sysroot's
    Linux headers, built and installed into the sysroot. Static archives are what userland() links against.

    Changed in phase 5 (DES-LANE-LINUX-101): the tree is a copy of the pinned glibc 2.41, and the oldest kernel the
    library supports is the pinned Linux, the first kernel that has the word machine's architecture.
    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-010, DES-LANE-LINUX-101
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    sys.path.insert(0, str(ROOT / "gen/os"))
    import glibc_port
    d = _work(m)
    src, tree, bld, sysroot, log = _pinned("glibc"), d / "glibc-tree", d / "glibc-build", d / "sysroot", d / "glibc.log"
    if tree.exists():
        shutil.rmtree(tree)
    shutil.copytree(src, tree, symlinks=True)
    glibc_port.write(m, tree)
    (tree / f"sysdeps/unix/sysv/linux/{m}/arch-syscall.h").write_text(arch_syscall_h(m, sysroot))
    # the encoding's gconv module, exactly as lane A3 does it for RISC-V (lanes/text_e2e.py step_glibc)
    sys.path.insert(0, str(ROOT / "lanes"))
    import text_e2e
    from gen.text import encoding as enc, glibc as gtext
    t = enc.load(ROOT / encoding)
    (tree / "iconvdata" / f"{t.charset_name}.c").write_text(gtext.gconv_module_source(t))
    text_e2e.insert_after(tree / "iconvdata/Makefile", r"^\s*modules\s*:?=", f"modules += {t.charset_name}")
    text_e2e.insert_after(tree / "iconvdata/gconv-modules", r"^module\s+INTERNAL\s+ISO-8859-1//",
                          f"module\t{t.charset_name}//\t\tINTERNAL\t\t{t.charset_name}\t1\nmodule\tINTERNAL\t\t{t.charset_name}//\t\t{t.charset_name}\t1")
    bld.mkdir(exist_ok=True)
    env = dict(__import__("os").environ, PATH=f"{toolchain_bin(m)}:" + __import__("os").environ["PATH"],
               CC=f"{m}-linux-gnu-gcc", CFLAGS="-g -O2 -U_FORTIFY_SOURCE")
    for cmd in ([str(tree / "configure"), f"--host={m}-linux-gnu", "--prefix=/usr", f"--with-headers={sysroot / 'usr/include'}",
                 "--disable-werror", f"--enable-kernel={_pin_version('linux')}", "--disable-nscd", "--disable-timezone-tools"],
                ["make", "-j4"], ["make", f"install_root={sysroot}", "install"]):
        if _run(cmd, cwd=bld, log=log, env=env):
            raise WmLinuxError(f"{m}: glibc step {cmd[0] if cmd[0] != 'make' else ' '.join(cmd)} failed; see {log}")
    return sysroot


def arch_syscall_h(m: str, sysroot: Path) -> str:
    """sysdeps/unix/sysv/linux/<m>/arch-syscall.h: every __NR_ name and number the word-machine Linux exports,
    read from the sysroot's headers with the host preprocessor (the numbers are those of asm-generic/unistd.h).

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-011
    Tested by: none yet (phase 5 names one)
    """
    r = subprocess.run(["cpp", "-dM", "-nostdinc", "-I", str(sysroot / "usr/include"), "-include", "asm/unistd.h", "/dev/null"],
                       capture_output=True, text=True)
    if r.returncode:
        raise WmLinuxError(f"{m}: cannot read system-call numbers: {r.stderr[-400:]}")
    raw = {}
    for l in r.stdout.splitlines():
        parts = l.split(None, 2)
        if len(parts) == 3 and parts[0] == "#define" and parts[1].startswith("__NR"):
            raw[parts[1]] = parts[2]

    def value(name, depth=0):
        """Numbers, aliases (__NR_fcntl -> __NR3264_fcntl on 64-bit) and simple sums such as (__NR_arch_specific_syscall + 1).

        Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-012
        Tested by: none yet (phase 5 names one)
        """
        expr = raw.get(name)
        if expr is None or depth > 8:
            return None
        expr = re.sub(r"__NR\w+", lambda mm: str(value(mm.group(0), depth + 1)), expr)
        if not re.fullmatch(r"[\d\s()+\-]+", expr):
            return None
        return eval(expr)   # digits, parentheses, + and - only (checked above)

    defs = sorted((k, value(k)) for k in raw if k.startswith("__NR_") and k not in ("__NR_syscalls", "__NR_arch_specific_syscall"))
    body = "\n".join(f"#define {k} {v}" for k, v in defs if v is not None)
    return ("/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.\n   SPDX-License-Identifier: LGPL-2.1-or-later\n"
            f"   System-call numbers of Linux for {m}, generated by lanes/wmlinux.py from the kernel headers. Do not edit.  */\n{body}\n")


def gcc_final(m: str) -> Path:
    """Stage-2 GCC for <m>-linux-gnu after glibc is in the sysroot: shared libgcc, C and C++ front ends, PIE by default
    (item F: executables that use shared objects are position independent). Returns the bin directory.

    Changed in phase 5 (DES-LANE-TOOLS-102): the stage also builds and installs libstdc++-v3 and libatomic, and
    copies the shared libraries of the target (libgcc_s, libstdc++, libatomic) from the compiler's prefix into the
    sysroot, because GCC installs target libraries under its own prefix and not under --with-sysroot; the root
    filesystem (ARC-ROOTFS) takes them from the sysroot like the C library's.
    Traces: MRD INT-13, WMS-03, SELF-03 | Design: DES-LANE-LINUX-013, DES-LANE-TOOLS-102
    Tested by: tests/os/test_wmlinux.py::test_gcc_final_builds_libstdcxx
    """
    sys.path.insert(0, str(ROOT / "lanes"))
    import wmtools
    sysroot = _work(m) / "sysroot"
    s = wmtools.Stage("gcc", m, "linux-gnu")
    if s.build.exists():
        shutil.rmtree(s.build)
    s.build.mkdir(parents=True)
    if s.sh([str(s.tree / "configure"), f"--target={m}-linux-gnu", f"--prefix={s.prefix}", f"--with-sysroot={sysroot}",
             "--enable-languages=c,c++", "--enable-shared", "--enable-default-pie", "--disable-multilib", "--disable-nls",
             "--disable-libsanitizer", "--disable-libquadmath", "--disable-libgomp", "--disable-werror",
             "--with-insnemit-partitions=1"], s.build):
        raise WmLinuxError(f"{m}: final GCC configure failed; see {s.log()}")
    s.make("all-gcc", "all-target-libgcc", "all-target-libstdc++-v3", "all-target-libatomic")
    s.make("install-gcc", "install-target-libgcc", "install-target-libstdc++-v3", "install-target-libatomic")
    lib = sysroot / "usr/lib"
    lib.mkdir(parents=True, exist_ok=True)
    for sub in ("lib", "lib64"):
        tdir = s.prefix / f"{m}-linux-gnu" / sub
        if tdir.is_dir():
            for f in sorted(tdir.iterdir()):
                if f.name.startswith(("libgcc_s.so", "libstdc++.so", "libatomic.so")):
                    dst = lib / f.name
                    if dst.is_symlink() or dst.exists():
                        dst.unlink()   # the lane's own earlier copy in its own sysroot, replaced by this build's
                    if f.is_symlink():
                        dst.symlink_to(f.readlink())
                    else:
                        shutil.copy2(f, dst)
    return s.prefix / "bin"


def toolchain_bin(m: str) -> Path:
    """Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-014
    Tested by: none yet (phase 5 names one)"""
    return ROOT / f".cache/wmtools/{m}-linux-gnu-prefix/bin"


def userland(m: str, lang: str = "busybox") -> Path:
    """Static BusyBox for <m> against the Linux C library sysroot at .cache/wmlinux/<m>/sysroot; returns the
    busybox binary. lang 'busybox' only (GNU coreutils follow through RC7 when released).

    Changed in phase 5 (DES-LANE-LINUX-101): the BusyBox tree is a copy of the pinned BusyBox 1.36.1 at
    .cache/wmlinux/<m>/busybox (BusyBox builds inside its tree, so the pinned tree is copied, never built in).
    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-015, DES-LANE-LINUX-101
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    if lang != "busybox":
        raise WmLinuxError(f"userland: {lang!r} not designed (busybox only; GNU coreutils through RC7)")
    d = _work(m)
    sysroot = d / "sysroot"
    if not (sysroot / "usr/include/stdio.h").exists():
        if not (ROOT / "gen/os/glibc_port.py").exists():
            raise WmLinuxError(f"{m}: D-005: no Linux C library for {m}")
        linux_headers(m)
        toolchain(m)
        glibc_static(m)          # glibc builds libc.a, libc.so and ld.so (item F: dynamic linking)
        gcc_final(m)
    bb = d / "busybox"
    log = d / "busybox.log"
    if not bb.exists():
        try:
            shutil.copytree(_pinned("busybox"), bb, symlinks=True)
        except (LookupError, ValueError, OSError) as e:
            raise WmLinuxError(f"busybox: the pinned tree could not be had: {e}") from e
    mk = ["make", f"CROSS_COMPILE={toolchain_bin(m)}/{m}-linux-gnu-", f"CONFIG_SYSROOT={sysroot}"]
    if _run(mk + ["defconfig"], cwd=bb, log=log):
        raise WmLinuxError(f"busybox defconfig failed; see {log}")
    cfg = bb / ".config"
    cfg.write_text(cfg.read_text().replace("# CONFIG_STATIC is not set", "CONFIG_STATIC=y"))
    if _run(mk + ["-j4", "busybox"], cwd=bb, log=log):
        raise WmLinuxError(f"busybox build failed; see {log}")
    return bb / "busybox"


def initramfs(m: str, encoding: str = "spec/reps/text/swap_ab.yaml") -> Path:
    """Root filesystem as lane A6 (init, inittab with getty on the console, passwd, profile with LANG set to the
    encoding's charset) plus the compiled locale for the encoding; packed as newc cpio, gzip. Returns the image.

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-016
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    from gen.text import encoding as enc, glibc  # noqa: E402  (text lane, only needed here)
    t = enc.load(ROOT / encoding)
    d = _work(m)
    root = d / "rootfs"
    if root.exists():
        shutil.rmtree(root)
    for sub in ("bin", "sbin", "etc", "dev", "proc", "sys", "root", "usr/lib/locale"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    shutil.copy2(d / "busybox" / "busybox", root / "bin/busybox")   # built by userland() (DES-LANE-LINUX-101)
    for app in ("sh", "login", "ls", "cat", "echo", "mount"):
        (root / "bin" / app).symlink_to("/bin/busybox")
    for app in ("getty", "poweroff", "init"):
        (root / "sbin" / app).symlink_to("/bin/busybox")
    (root / "init").write_text("#!/bin/sh\nmount -t proc proc /proc\nmount -t sysfs sys /sys\nmount -t devtmpfs dev /dev\nexec /sbin/init\n")
    (root / "init").chmod(0o755)
    (root / "etc/inittab").write_text("::respawn:/sbin/getty -L 0 console vt100\n::ctrlaltdel:/sbin/poweroff\n")
    (root / "etc/passwd").write_text("root::0:0:root:/root:/bin/sh\n")
    (root / "etc/group").write_text("root:x:0:\n")
    (root / "etc/profile").write_text(f"export LANG=POSIX.{t.charset_name}\nexport LOCPATH=/usr/lib/locale\n")
    glibc.build_locale(glibc.write(t, d / "charmap"), root / "usr/lib/locale")
    # item F: the dynamic loader, the shared C library and the gconv modules, and a dynamically linked check program
    sysroot = d / "sysroot"
    for sub in ("lib", "usr/lib/gconv"):
        if (sysroot / sub).exists():
            for f in (sysroot / sub).iterdir():
                if f.is_file() and (".so" in f.name or f.name == "gconv-modules"):
                    (root / sub).mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, root / sub / f.name)
    gcc = toolchain_bin(m) / f"{m}-linux-gnu-gcc"
    if gcc.exists():
        src = d / "dyncheck.c"
        src.write_text(DYNCHECK_C)
        (root / "usr/bin").mkdir(parents=True, exist_ok=True)
        _run([str(gcc), "-O2", "-o", str(root / "usr/bin/dyncheck"), str(src)], log=d / "initramfs.log")
    img = d / "initramfs.cpio.gz"
    if _run(f"cd {root} && find . | cpio -o -H newc 2>/dev/null | gzip -9 > {img}", log=d / "initramfs.log"):
        raise WmLinuxError(f"initramfs packing failed; see {d / 'initramfs.log'}")
    return img


DYNCHECK_C = r"""/* Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: GPL-3.0-only
   dyncheck: a PIE linked against libc.so through ld.so (item F); prints the encoding round trip through iconv(). */
#include <iconv.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
static __thread int tls_counter = 41;   /* initial-exec TLS in a PIE */
int main (int argc, char **argv)
{
  char in[] = "ABBA abba", out[64], *ip = in, *op = out;
  size_t il = strlen (in), ol = sizeof out;
  const char *cs = getenv ("LANG") && strchr (getenv ("LANG"), '.') ? strchr (getenv ("LANG"), '.') + 1 : "UTF-8";
  iconv_t cd = iconv_open (cs, "UTF-8");
  tls_counter++;
  printf ("DYN %d", tls_counter);
  if (cd != (iconv_t) -1 && iconv (cd, &ip, &il, &op, &ol) != (size_t) -1)
    for (char *p = out; p < op; p++)
      printf (" %02x", (unsigned char) *p);
  printf ("\n");
  return 0;
}
"""


def boot_script(m: str, kernel: Path, initrd: Path) -> str:
    """expect script: boot qemu-system-<m> with RC2 on, wait for 'login:', log in as root, print the shell prompt
    marker WMLINUX_LOGIN_OK, power off.

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-017
    Tested by: tests/os/test_wmlinux.py::test_defconfig_has_initrd_and_console
    """
    qemu = ROOT / f".cache/isb/qemu-build/qemu-system-{m}"
    return f"""set timeout 600
spawn {qemu} -M {m},priv=on -m 256M -nographic -bios none -kernel {kernel} -initrd {initrd} -append "console=ttyS0 rdinit=/init"
expect "login:" {{ send "root\\r" }} timeout {{ puts "WMLINUX_FAIL no login prompt"; exit 2 }}
expect "#" {{ send ". /etc/profile; /usr/bin/dyncheck; echo WMLINUX_LOGIN_OK\\r" }} timeout {{ puts "WMLINUX_FAIL no shell"; exit 3 }}
expect "WMLINUX_LOGIN_OK" {{ send "poweroff\\r" }} timeout {{ puts "WMLINUX_FAIL no echo"; exit 4 }}
expect eof
"""


def boot_login(m: str) -> str:
    """Run boot_script; return the transcript. Success is 'WMLINUX_LOGIN_OK' in it with expect exit 0.

    Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-018
    Tested by: none yet (phase 5 names one)
    """
    d = _work(m)
    s = d / "boot.exp"
    s.write_text(boot_script(m, d / f"linux/arch/{m}/boot/Image", d / "initramfs.cpio.gz"))
    r = subprocess.run(["expect", str(s)], capture_output=True, text=True, timeout=900)
    (d / "boot.log").write_text(r.stdout + r.stderr)
    return r.stdout



# ---------------------------------------------------------------- design elements of phases 3 and 4 (docs/build/02_DESIGN.md)
def boot(m: str, disk=None):
    """adds -drive file=root.ext4,if=none,id=d0 -device virtio-blk-device,drive=d0 -netdev user,id=n0 -device virtio-net-device,netdev=n0 when a disk is given

    Errors and invariants: user-mode networking needs no root on the host
    Why a function of its own: the QEMU command line is the lane's
    Traces: MRD SELF-05, D17 | Design: DES-LANE-LINUX-103
    Tested by: tests/os/test_virtio_boot.py::test_root_on_virtio
    """
    # The command line of the carried boot_script, with the disk and the network added when a disk is given. Without a
    # disk the root is the initramfs, as for the first login; with one, the root is the ext4 image on virtio-blk
    # (/dev/vda), built by ARC-ROOTFS, and the initramfs is not given. User-mode networking (-netdev user) needs no
    # privilege on the host, so the testers can run it on a laptop or a notebook.
    d = _work(m)
    kernel, initrd = d / f"linux/arch/{m}/boot/Image", d / "initramfs.cpio.gz"
    script = boot_script(m, kernel, initrd)
    if disk is not None:
        disk = Path(disk)
        if not disk.is_file():
            raise WmLinuxError(f"{m}: no root disk at {disk}")
        extra = (f" -drive file={disk},format=raw,if=none,id=d0 -device virtio-blk-device,drive=d0"
                 " -netdev user,id=n0 -device virtio-net-device,netdev=n0")
        old = f' -initrd {initrd} -append "console=ttyS0 rdinit=/init"'
        if old not in script:
            raise WmLinuxError(f"{m}: boot_script no longer has the initramfs arguments this function replaces")
        script = script.replace(old, extra + ' -append "console=ttyS0 root=/dev/vda rw rootwait"')
    s = d / ("boot-disk.exp" if disk is not None else "boot.exp")
    s.write_text(script)
    r = subprocess.run(["expect", str(s)], capture_output=True, text=True, timeout=1800, check=False)
    log = s.with_suffix(".log")
    log.write_text(r.stdout + r.stderr + f"\n[expect exit {r.returncode}]\n")   # the exit names the failing stage (2, 3, 4)
    return r.stdout


def first_login(m: str):
    """→ the transcript from boot to a successful login and dyncheck

    Errors and invariants: the transcript is the evidence (D15, D19)
    Why a function of its own: the milestone has one command
    The same lane serves twm41 (D16): first_login("twm41") once its toolchain and ports exist (DES-TWM41-105).
    Traces: MRD D15, D19, D16 | Design: DES-LANE-LINUX-104, DES-TWM41-105
    Tested by: tests/os/test_wmlinux.py::test_first_login_transcript
    """
    # One command for the milestone (D15, D19): build what is missing, then boot to the login prompt, log in, run
    # dyncheck, and keep the transcript as the evidence. The tree and the kernel are rebuilt only when the image is
    # missing, and the userland only when BusyBox is missing; the initramfs is always packed again, since it is cheap
    # and carries the encoding of this run.
    d = _work(m)
    if not (d / f"linux/arch/{m}/boot/Image").exists():
        kernel_tree(m)
        build_kernel(m)
    if not (d / "busybox" / "busybox").exists():
        userland(m)
    initramfs(m)
    out = boot(m)
    transcript = d / "first_login.log"
    transcript.write_text(out)
    if "WMLINUX_LOGIN_OK" not in out:
        raise WmLinuxError(f"{m}: no login; transcript at {transcript}")
    if "DYN " not in out:
        raise WmLinuxError(f"{m}: logged in, but dyncheck printed nothing; transcript at {transcript}")
    return transcript


def main(argv=None) -> int:
    """Traces: MRD INT-13, WMS-03 | Design: DES-LANE-LINUX-019
    Tested by: tests/ai/test_tokenizer_harness.py::test_roundtrip_and_reload, tests/debug/test_gdb_cpp.py::test_split, tests/debug/test_gdb_hindawi.py::test_both_forms"""
    ap = argparse.ArgumentParser()
    ap.add_argument("m", choices=["bwm", "twm", "twm41"])
    ap.add_argument("--encoding", default="spec/reps/text/swap_ab.yaml")
    ap.add_argument("--step", default="all", choices=["tree", "kernel", "userland", "initramfs", "boot", "login", "all"])
    a = ap.parse_args(argv)
    steps = {"tree": lambda: kernel_tree(a.m), "kernel": lambda: build_kernel(a.m), "userland": lambda: userland(a.m),
             "initramfs": lambda: initramfs(a.m, a.encoding), "boot": lambda: boot_login(a.m),
             "login": lambda: first_login(a.m)}
    for name in (list(steps) if a.step == "all" else [a.step]):
        try:
            out = steps[name]()
        except WmLinuxError as e:
            print(f"{name}: {e}")
            return 1
        print(f"{name}: {out if name != 'boot' else ('LOGIN OK' if 'WMLINUX_LOGIN_OK' in out else 'NO LOGIN')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
