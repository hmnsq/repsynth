# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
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
import ports  # noqa: E402

GLIBC = ("https://github.com/bminor/glibc.git", "glibc-2.41")
LINUX = ("https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git", "v6.6.58")
BUSYBOX = ("https://busybox.net/downloads/busybox-1.36.1.tar.bz2", "busybox-1.36.1")
W = ROOT / ".cache/wmlinux"


class WmLinuxError(RuntimeError):
    pass


def _work(m: str) -> Path:
    d = W / m
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cross(m: str) -> str:
    return str(ROOT / f".cache/wmtools/{m}-prefix/bin/{m}-elf-")


def _run(cmd, cwd=None, log: Path | None = None, env=None) -> int:
    r = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, text=True, errors="replace", env=env)
    if log:
        with log.open("a") as f:
            f.write(f"$ {cmd}\nexit {r.returncode}\n{r.stdout[-4000:]}\n{r.stderr[-4000:]}\n")
    return r.returncode


def defconfig(m: str) -> str:
    """arch/<m>/configs/defconfig: the smallest kernel that reaches an initramfs shell on the serial console."""
    return "\n".join([
        "# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.", "# SPDX-License-Identifier: GPL-2.0-only",
        "CONFIG_BLK_DEV_INITRD=y", "CONFIG_RD_GZIP=y", "CONFIG_DEVTMPFS=y", "CONFIG_DEVTMPFS_MOUNT=y", "CONFIG_PROC_FS=y",
        "CONFIG_SYSFS=y", "CONFIG_TTY=y", "CONFIG_PRINTK=y", "CONFIG_BINFMT_ELF=y", "CONFIG_BINFMT_SCRIPT=y",
        "CONFIG_HZ_100=y", "CONFIG_SERIAL_8250=y", "CONFIG_SERIAL_8250_CONSOLE=y", "CONFIG_SERIAL_8250_NR_UARTS=1",
        "CONFIG_SERIAL_8250_RUNTIME_UARTS=1", "CONFIG_UNIX98_PTYS=y", "CONFIG_TMPFS=y", "CONFIG_FUTEX=y", "CONFIG_SHMEM=y", "# CONFIG_MODULES is not set", "# CONFIG_SMP is not set", "# CONFIG_NET is not set", ""])


def kernel_tree(m: str) -> Path:
    """Export pinned Linux into .cache/wmlinux/<m>/linux (fresh each call), write linux_arch(machine_contract(m))
    and the defconfig. Returns the tree. Raises WmLinuxError if the contract is incomplete."""
    mc = contract.machine_contract(m)
    bad = contract.validate_contract(mc)
    if bad:
        raise WmLinuxError(f"{m}: machine contract incomplete: {bad}")
    d = _work(m)
    src, tree = W / "linux-src", d / "linux"
    if not src.exists():
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", LINUX[1], LINUX[0], str(src)], check=True)
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir()
    ar = subprocess.run(["git", "-C", str(src), "archive", "HEAD"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(tree)], input=ar.stdout, check=True)
    for path, text in ports.linux_arch(mc).items():
        p = tree / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    cfg = tree / f"arch/{m}/configs/defconfig"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(defconfig(m))
    return tree


def build_kernel(m: str) -> Path:
    """make ARCH=<m> CROSS_COMPILE=<m>-elf- defconfig vmlinux in the tree. Returns vmlinux; raises with the log path
    on failure (the first failures are expected to name arch pieces linux_arch does not yet generate)."""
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
    """Linux UAPI headers of the word-machine arch into the sysroot (make headers_install). Returns the sysroot."""
    d = _work(m)
    tree, sysroot = d / "linux", d / "sysroot"
    if not tree.exists():
        kernel_tree(m)
    if _run(["make", f"ARCH={m}", "headers_install", f"INSTALL_HDR_PATH={sysroot / 'usr'}"], cwd=tree, log=d / "headers.log"):
        raise WmLinuxError(f"{m}: headers_install failed; see {d / 'headers.log'}")
    return sysroot


def toolchain(m: str) -> Path:
    """binutils and a stage-1 GCC for <m>-linux-gnu (lanes/wmtools.py with triple linux-gnu; D-006 ELF64, gap 5 TLS),
    with the sysroot. Returns the bin directory."""
    sys.path.insert(0, str(ROOT / "lanes"))
    import wmtools
    sysroot = _work(m) / "sysroot"
    b = wmtools.binutils(m, "linux-gnu")
    wmtools.gcc_stage1(m, "linux-gnu", [f"--with-sysroot={sysroot}", "--with-glibc-version=2.41"])
    return b.prefix / "bin"


def glibc_static(m: str, encoding: str = "spec/reps/text/swap_ab.yaml") -> Path:
    """glibc 2.41 with the generated port (gen/os/glibc_port.py), configured for <m>-linux-gnu against the sysroot's
    Linux headers, built and installed into the sysroot. Static archives are what userland() links against."""
    sys.path.insert(0, str(ROOT / "gen/os"))
    import glibc_port
    d = _work(m)
    src, tree, bld, sysroot, log = W / "glibc-src", d / "glibc-tree", d / "glibc-build", d / "sysroot", d / "glibc.log"
    if not src.exists():
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", GLIBC[1], GLIBC[0], str(src)], check=True)
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir()
    ar = subprocess.run(["git", "-C", str(src), "archive", "HEAD"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(tree)], input=ar.stdout, check=True)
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
                 "--disable-werror", "--enable-kernel=6.6.0", "--disable-nscd", "--disable-timezone-tools"],
                ["make", "-j4"], ["make", f"install_root={sysroot}", "install"]):
        if _run(cmd, cwd=bld, log=log, env=env):
            raise WmLinuxError(f"{m}: glibc step {cmd[0] if cmd[0] != 'make' else ' '.join(cmd)} failed; see {log}")
    return sysroot


def arch_syscall_h(m: str, sysroot: Path) -> str:
    """sysdeps/unix/sysv/linux/<m>/arch-syscall.h: every __NR_ name and number the word-machine Linux exports,
    read from the sysroot's headers with the host preprocessor (the numbers are those of asm-generic/unistd.h)."""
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
        """Numbers, aliases (__NR_fcntl -> __NR3264_fcntl on 64-bit) and simple sums such as (__NR_arch_specific_syscall + 1)."""
        expr = raw.get(name)
        if expr is None or depth > 8:
            return None
        expr = re.sub(r"__NR\w+", lambda mm: str(value(mm.group(0), depth + 1)), expr)
        if not re.fullmatch(r"[\d\s()+\-]+", expr):
            return None
        return eval(expr)   # digits, parentheses, + and - only (checked above)

    defs = sorted((k, value(k)) for k in raw if k.startswith("__NR_") and k not in ("__NR_syscalls", "__NR_arch_specific_syscall"))
    body = "\n".join(f"#define {k} {v}" for k, v in defs if v is not None)
    return ("/* © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.\n   SPDX-License-Identifier: LGPL-2.1-or-later\n"
            f"   System-call numbers of Linux for {m}, generated by lanes/wmlinux.py from the kernel headers. Do not edit.  */\n{body}\n")


def gcc_final(m: str) -> Path:
    """Stage-2 GCC for <m>-linux-gnu after glibc is in the sysroot: shared libgcc, C and C++ front ends, PIE by default
    (item F: executables that use shared objects are position independent). Returns the bin directory."""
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
    s.make("all-gcc", "all-target-libgcc")
    s.make("install-gcc", "install-target-libgcc")
    return s.prefix / "bin"


def toolchain_bin(m: str) -> Path:
    return ROOT / f".cache/wmtools/{m}-linux-gnu-prefix/bin"


def userland(m: str, lang: str = "busybox") -> Path:
    """Static BusyBox for <m> against the Linux C library sysroot at .cache/wmlinux/<m>/sysroot; returns the
    busybox binary. lang 'busybox' only (GNU coreutils follow through RC7 when released)."""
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
    bb = d / BUSYBOX[1]
    log = d / "busybox.log"
    if not bb.exists():
        tar = d / "busybox.tar.bz2"
        if _run(["curl", "-sSfL", "-o", str(tar), BUSYBOX[0]], log=log) or _run(["tar", "-xjf", str(tar), "-C", str(d)], log=log):
            raise WmLinuxError(f"busybox fetch failed; see {log}")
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
    encoding's charset) plus the compiled locale for the encoding; packed as newc cpio, gzip. Returns the image."""
    from gen.text import encoding as enc, glibc  # noqa: E402  (text lane, only needed here)
    t = enc.load(ROOT / encoding)
    d = _work(m)
    root = d / "rootfs"
    if root.exists():
        shutil.rmtree(root)
    for sub in ("bin", "sbin", "etc", "dev", "proc", "sys", "root", "usr/lib/locale"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    shutil.copy2(d / BUSYBOX[1] / "busybox", root / "bin/busybox")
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


DYNCHECK_C = r"""/* © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI. SPDX-License-Identifier: GPL-3.0-or-later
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
    marker WMLINUX_LOGIN_OK, power off."""
    qemu = ROOT / f".cache/isb/qemu-build/qemu-system-{m}"
    return f"""set timeout 600
spawn {qemu} -M {m},priv=on -m 256M -nographic -bios none -kernel {kernel} -initrd {initrd} -append "console=ttyS0 rdinit=/init"
expect "login:" {{ send "root\\r" }} timeout {{ puts "WMLINUX_FAIL no login prompt"; exit 2 }}
expect "#" {{ send ". /etc/profile; /usr/bin/dyncheck; echo WMLINUX_LOGIN_OK\\r" }} timeout {{ puts "WMLINUX_FAIL no shell"; exit 3 }}
expect "WMLINUX_LOGIN_OK" {{ send "poweroff\\r" }} timeout {{ puts "WMLINUX_FAIL no echo"; exit 4 }}
expect eof
"""


def boot_login(m: str) -> str:
    """Run boot_script; return the transcript. Success is 'WMLINUX_LOGIN_OK' in it with expect exit 0."""
    d = _work(m)
    s = d / "boot.exp"
    s.write_text(boot_script(m, d / f"linux/arch/{m}/boot/Image", d / "initramfs.cpio.gz"))
    r = subprocess.run(["expect", str(s)], capture_output=True, text=True, timeout=900)
    (d / "boot.log").write_text(r.stdout + r.stderr)
    return r.stdout


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("m", choices=["bwm", "twm"])
    ap.add_argument("--encoding", default="spec/reps/text/swap_ab.yaml")
    ap.add_argument("--step", default="all", choices=["tree", "kernel", "userland", "initramfs", "boot", "all"])
    a = ap.parse_args(argv)
    steps = {"tree": lambda: kernel_tree(a.m), "kernel": lambda: build_kernel(a.m), "userland": lambda: userland(a.m),
             "initramfs": lambda: initramfs(a.m, a.encoding), "boot": lambda: boot_login(a.m)}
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
