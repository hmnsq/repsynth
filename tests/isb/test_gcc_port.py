# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""WP-C3/C4 checks that run without building GCC: the generator writes every file for both machines; the libgcc
helpers (and, or, xor, division, remainder) equal C's own operators on a seeded sample; the monitor compiles on the
host. Building the cross GCC with the port is the acceptance step of the testing round."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gen" / "isb"), str(ROOT / "gen" / "isb" / "gcc")]
import gen_gcc_port  # noqa: E402
import hostlayout  # noqa: E402
import isa  # noqa: E402
import priv  # noqa: E402


class Port(unittest.TestCase):
    def test_generate_and_helpers(self):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        for n in ("bwm", "twm"):
            out = ROOT / "gen/isb/gcc/out" / n
            for rel in (f"gcc/config/{n}/{n}.md", f"gcc/config/{n}/{n}.h", f"gcc/config/{n}/{n}.cc", f"libgloss/{n}/crt0.S", "monitor/monitor.c"):
                self.assertTrue((out / rel).exists(), rel)
        lib = ROOT / "gen/isb/gcc/out/bwm/libgcc/config/bwm/lib1funcs.c"   # and/or/xor are bwm assembly now (lib1asm.S, G-8), checked in the ISS by difftest.py
        test = """#include <stdio.h>
typedef long di; typedef unsigned long udi;
di __divdi3(di,di); di __moddi3(di,di); udi __udivdi3(udi,udi);
int main(void){ udi s=88172645463325252UL; int bad=0;
 for(int i=0;i<2000;i++){ s^=s<<13; s^=s>>7; s^=s<<17; udi a=s, b=(s>>7)|1; di x=(di)a>>3, y=(di)(b>>40)|1;
  if(__udivdi3(a,b)!=a/b||__divdi3(x,y)!=x/y||__moddi3(x,y)!=x%y) bad++; }
 printf("%d\\n",bad); return bad!=0; }"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "t.c").write_text(test)
            subprocess.run(["cc", "-O1", "-o", str(d / "t"), str(d / "t.c"), str(lib)], check=True)
            r = subprocess.run([str(d / "t")], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), "0")
            subprocess.run(["cc", "-std=c99", "-fsyntax-only", str(ROOT / "gen/isb/gcc/out/bwm/monitor/monitor.c")], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class Newlib(unittest.TestCase):
    """G3 paired test (written, not run): setjmp.S saves and restores every callee-saved register, sp and ra."""

    def test_setjmp_text(self):
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        t = (ROOT / "gen/isb/gcc/out/bwm/newlib/libc/machine/bwm/setjmp.S").read_text()
        for reg in ("r12", "r13", "r14", "r15"):
            self.assertIn(f"st {reg},", t)
            self.assertIn(f"ld {reg},", t)


def test_split_is_byte_identical():
    """Verifies: md_*, tc_*, target_cc | Design: DES-WM-GCC-102 | MRD ISB-04

    Behaviour checked: the split <m>.cc is byte-identical to the carried 0.3.3 renderer for bwm and twm,
    and the split <m>.md is byte-identical to _md_0_3_3 outside the single DES-WM-GCC-103 atomics addition.
    Command: python3 -m pytest tests/isb/test_gcc_port.py::test_split_is_byte_identical
    """
    for name in ("bwm", "twm"):
        m = priv.derive_priv(name)
        cc_parts = "".join([
            gen_gcc_port.tc_frame(m),
            gen_gcc_port.tc_legitimate_address(m),
            gen_gcc_port.tc_print_operand(m),
            gen_gcc_port.tc_pic_tls(m),
            gen_gcc_port.tc_libfuncs(m),
            gen_gcc_port.tc_hooks_table(m),
        ])
        # G-1 to G-9 (28 Nov 2026): the fix layer applies to the split text and to the carried text alike
        assert gen_gcc_port.target_cc(m) == gen_gcc_port._g_fix_cc(m, cc_parts)
        assert gen_gcc_port.target_cc(m) == gen_gcc_port._g_fix_cc(m, gen_gcc_port._target_cc_0_3_3(m))

        md_parts = "".join([
            gen_gcc_port.md_moves(m),
            gen_gcc_port.md_atomics(m),
            gen_gcc_port.md_alu(m),
            gen_gcc_port.md_branches(m),
            gen_gcc_port.md_calls(m),
        ])
        md_text = gen_gcc_port.md(m)
        assert md_text == gen_gcc_port._g_fix_md(m, md_parts)
        marker = ";; DES-WM-GCC-103:"
        tail = '(define_insn "movqi"'
        assert marker in md_text and tail in md_text
        stripped = md_text[:md_text.index(marker)] + md_text[md_text.index(tail):]
        assert stripped == gen_gcc_port._g_fix_md(m, gen_gcc_port._md_0_3_3(m))


def test_subword_cas_inline():
    """Verifies: md_atomics | Design: DES-WM-GCC-103 | MRD WMS-02, SELF-03

    Behaviour checked: atomic_compare_and_swapdi (from cas), atomic_compare_and_swap{qi,hi,si} expanded inline
    as a loop of the 64-bit cas on the aligned containing word with masks, and mem_thread_fence as a compiler barrier.
    Command: python3 -m pytest tests/isb/test_gcc_port.py::test_subword_cas_inline
    """
    for name in ("bwm", "twm", "twm41"):
        m = priv.derive_priv(name)
        atomics = gen_gcc_port.md_atomics(m)
        assert atomics in gen_gcc_port.md(m)
        # 64-bit CAS backed by the cas instruction.
        assert '(define_insn "cas_internal"' in atomics
        assert '"cas\t%0, %1, %2"' in atomics
        assert "(clobber (mem:BLK (scratch)))" in atomics
        assert '(define_expand "atomic_compare_and_swapdi"' in atomics
        assert "emit_insn (gen_cas_internal (old, addr, des, old));" in atomics
        # Inline subword CAS for QI (1 byte), HI (2 bytes), and SI (4 bytes).
        assert "(define_mode_iterator SUBW [QI HI SI])" in atomics
        assert '(define_expand "atomic_compare_and_swap<mode>"' in atomics
        assert "expand_simple_binop (DImode, AND, addr, GEN_INT (-8)" in atomics
        assert "expand_simple_binop (DImode, AND, addr, GEN_INT (7)" in atomics
        assert "expand_simple_binop (DImode, ASHIFT, lane, GEN_INT (3)" in atomics
        assert "GEN_INT ((HOST_WIDE_INT_1U << bits) - 1)" in atomics
        assert "expand_simple_unop (DImode, NOT, mask" in atomics
        assert "emit_label (loop);" in atomics
        assert "emit_insn (gen_cas_internal (res, aligned, desw, res));" in atomics
        assert "emit_label (done);" in atomics
        assert "gen_lowpart (<MODE>mode, old)" in atomics
        code = re.sub(r"/\*.*?\*/", "", atomics, flags=re.S)
        code = re.sub(r"//[^\n]*", "", code)
        code = re.sub(r"^\s*;[^\n]*", "", code, flags=re.M)
        assert "libatomic" not in code.lower()
        assert "__atomic_compare_exchange" not in atomics
        # Single-hart memory fence is a compiler barrier.
        assert '(define_expand "mem_thread_fence"' in atomics
        assert '(define_insn "blockage"' in atomics
        assert "{ emit_insn (gen_blockage ()); DONE; })" in atomics


def test_config_gcc_has_linux_case():
    """Verifies: config_gcc_entry | Design: DES-WM-GCC-104 | MRD SELF-03

    Behaviour checked: the <m>-*-linux* case of gcc/config.gcc with the C++ support files (tm_file, tmake_file).
    Command: python3 -m pytest tests/isb/test_gcc_port.py::test_config_gcc_has_linux_case
    """
    for name in ("bwm", "twm", "twm41", "wm64e40"):
        m = priv.derive_priv(name)
        entry = gen_gcc_port.config_gcc_entry(m)
        assert entry.startswith(f"{name}-*-linux*)\n")
        assert entry.endswith("\t;;\n")
        assert f'tm_file="elfos.h gnu-user.h linux.h glibc-stdint.h ${{tm_file}} {name}/linux.h"' in entry
        assert f'extra_options="${{extra_options}} {name}/{name}.opt"' in entry
        assert f'tmake_file="${{tmake_file}} {name}/t-{name}"' in entry
        assert "\tgnu_ld=yes\n" in entry
        assert "\tgas=yes\n" in entry
        assert "\tgcc_cv_initfini_array=yes\n" in entry
        sf = gen_gcc_port.small_files(m)
        assert entry in sf["gcc/config.gcc.snippet"]
        assert f"gcc/config/{name}/linux.h" in sf
        assert f"gcc/config/{name}/{name}.opt" in sf
        assert f"gcc/config/{name}/t-{name}" in sf


def test_word_mode_from_layout():
    """Verifies: tc_word_mode | Design: DES-WM-GCC-105 | MRD REP-02, D16

    Behaviour checked: UNITS_PER_WORD and the word mode derive from the host layout's integer data model,
    not from the register container width.
    Command: python3 -m pytest tests/isb/test_gcc_port.py::test_word_mode_from_layout
    """
    expected = {
        "bwm": (8, 64, "DImode"),
        "twm": (8, 64, "DImode"),
        "twm41": (8, 64, "DImode"),   # 128-bit container, 64-bit LP64 integer data model
        "wm128": (8, 64, "DImode"),   # 128-bit container, 64-bit LP64 integer data model
        "wm32l7": (4, 32, "SImode"),  # 32-bit ILP32 integer data model
    }
    for name, (units, bits, pmode) in expected.items():
        m = priv.derive_priv(name)
        lay = hostlayout.HostLayout(**m["host"])
        out_explicit = gen_gcc_port.tc_word_mode(m, lay)
        out_default = gen_gcc_port.tc_word_mode(m, None)
        assert out_explicit == out_default
        assert f"#define UNITS_PER_WORD {units}\n" in out_explicit
        assert f"#define BITS_PER_WORD {bits}\n" in out_explicit
        assert f"#define POINTER_SIZE {bits}\n" in out_explicit
        assert f"#define Pmode {pmode}\n" in out_explicit
        assert out_default in gen_gcc_port.target_h(m)

    # Confirm non-fast-path ternary uses value range, not container_bits: 16 trits in a 64-bit container is 32-bit.
    narrow_tern = hostlayout.HostLayout(
        radix=3, digits=16, encoding="pair", bits_per_digit=2,
        value_bits=32, container_bits=64, limbs=1, limb_bits=64,
        fast_path=False, normalise="none",
    )
    out_narrow = gen_gcc_port.tc_word_mode({"register_bits": 64}, narrow_tern)
    assert "#define UNITS_PER_WORD 4\n" in out_narrow
    assert "#define BITS_PER_WORD 32\n" in out_narrow
    assert "#define Pmode SImode\n" in out_narrow


def test_newlib_machine_for_new_instances():
    """Verifies: newlib_machine, gloss | Design: DES-WM-NEWLIB-101 | MRD WMS-02, D18

    Behaviour checked: newlib machine files and libgloss files are generated for carried and new instances,
    leaving long width to the compiler's __SIZEOF_LONG__ from tc_word_mode rather than hardcoding it in newlib.
    Command: python3 -m pytest tests/isb/test_gcc_port.py::test_newlib_machine_for_new_instances
    """
    for name in ("bwm", "twm", "twm41", "wm32l7", "wm128", "wm64e40"):
        m = priv.derive_priv(name)
        nm = gen_gcc_port.newlib_machine(m)
        setjmp_key = f"newlib/libc/machine/{name}/setjmp.S"
        mk_key = f"newlib/libc/machine/{name}/Makefile.inc"
        cfg_key = "newlib/configure.host.snippet"
        assert set(nm.keys()) == {setjmp_key, mk_key, cfg_key}

        s = nm[setjmp_key]
        assert ".global setjmp" in s and "setjmp:" in s
        assert ".global longjmp" in s and "longjmp:" in s
        for reg in ("r12", "r13", "r14", "r15"):
            assert f"st {reg}," in s
            assert f"ld {reg}," in s
        assert "bne r1, r0, 1f" in s and "li r1, 1" in s
        assert "libc_a_SOURCES += %D%/setjmp.S" in nm[mk_key]
        assert f"  {name}*)\n\tmachine_dir={name}\n\t;;\n" == nm[cfg_key]
        # Size of long is not hardcoded in newlib; the compiler's host-layout word mode decides it.
        assert all("__SIZEOF_LONG__" not in text for text in nm.values())

        gl = gen_gcc_port.gloss(m)
        assert {f"libgloss/{name}/crt0.S", f"libgloss/{name}/syscalls.c", f"libgloss/{name}/{name}.ld", "monitor/monitor.c"} == set(gl.keys())

    # Cross-check compiler word mode drives 32-bit vs 64-bit long across new instances.
    assert "#define BITS_PER_WORD 32\n" in gen_gcc_port.tc_word_mode(priv.derive_priv("wm32l7"), None)
    assert "#define BITS_PER_WORD 64\n" in gen_gcc_port.tc_word_mode(priv.derive_priv("twm41"), None)
    assert "#define BITS_PER_WORD 64\n" in gen_gcc_port.tc_word_mode(priv.derive_priv("wm128"), None)


def test_twm41_wraps_unsigned():
    """Verifies: tc_libfuncs | Design: DES-TWM41-103, DES-TWM41-122 | MRD D16

    Behaviour checked: (as revised on 17 November 2026, D-029) the carry-less __twm_wrap_s64 and __twm_wrap_u64 are gone
    from every twm41 file; unsigned results wrap modulo 2^64 because DImode plus and minus are the canonical kernel (on
    the simulator: UINT64_MAX + 1 = 0, 0 - 1 = UINT64_MAX as patterns); __muldi3 is registered and defined in lib1funcs;
    the other helpers stay registered.
    Command: python3 -m pytest tests/isb/test_gcc_port.py::test_twm41_wraps_unsigned
    """
    import iss
    import twm41_kernel as kern
    m = priv.derive_priv("twm41")
    files = {"md": gen_gcc_port.md(m), "cc": gen_gcc_port.target_cc(m), "h": gen_gcc_port.target_h(m)}
    files.update({k: v for k, v in gen_gcc_port.small_files(m).items()})
    assert not any("__twm_wrap" in v for v in files.values())
    assert 'set_optab_libfunc (smul_optab, DImode, "__muldi3");' in files["cc"]
    for helper in ("__anddi3", "__iordi3", "__xordi3", "__ashrdi3", "__divdi3", "__udivdi3", "__moddi3", "__umoddi3", "__ashldi3", "__lshrdi3"):
        assert '"%s"' % helper in files["cc"], helper
    lib = next(v for k, v in files.items() if k.endswith("lib1funcs.c"))
    assert "__muldi3:\\n" in lib
    mi = isa.derive("twm41")
    alloc = dict(d="r1", a="r1", b="r2", k="r3", t="r4")
    for tpl, a, b, want in ((kern.ADD, -1, 1, 0), (kern.SUB, 0, 1, -1)):   # UINT64_MAX + 1 = 0; 0 - 1 = UINT64_MAX
        src = "\n".join(["f:"] + kern.materialise_k("r3", "r9") + kern.text(tpl, **alloc) + ["jalr\tr0, 0(r15)"]) + "\n"
        mach = iss.Machine(mi, 1 << 12)
        iss.load(mach, iss.assemble(mi, src)[0])
        assert mach.call(0, [a, b]) == want


def test_twm41_canonical_patterns():
    """Verifies: md_twm41_alu, md_twm41_moves, md_twm41_branches, twm41_lib1funcs_asm | Design: DES-TWM41-121, DES-TWM41-122, DES-TWM41-123, DES-TWM41-124 | MRD D16, ISB-04

    Behaviour checked: the twm41 machine description carries, as the output of plus:DI, minus:DI, neg:DI, the unsigned
    branches and the int and short moves, exactly the kernel texts the simulator proves (tests/isb/test_twm41_kernel.py),
    with K = INT64_MIN as a register operand and an early-clobbered scratch; constants and the stack pointer are built
    with the native operations (no adddi3 inside expand_large_constant or the prologue); r9 is fixed on twm41 only; the
    carried bwm and twm descriptions contain none of it.
    Command: python3 -m pytest tests/isb/test_gcc_port.py::test_twm41_canonical_patterns
    """
    import twm41_kernel as kern
    m = priv.derive_priv("twm41")
    md, cc, h = gen_gcc_port.md(m), gen_gcc_port.target_cc(m), gen_gcc_port.target_h(m)
    ops = dict(d="%0", a="%1", b="%2", k="%3", t="%4")
    assert '"' + kern.gcc_template(kern.ADD, ops) + '"' in md and '"' + kern.gcc_template(kern.SUB, ops) + '"' in md
    assert '"' + kern.gcc_template(kern.NEG, dict(d="%0", a="%1", k="%2")) + '"' in md
    assert kern.gcc_template(kern.LTU, dict(a="%1", b="%2", L="%l3")) in md and kern.gcc_template(kern.GEU, dict(a="%1", b="%2", L="%l3")) in md
    assert md.count("GEN_INT (HOST_WIDE_INT_MIN)") == 3 and md.count('(clobber (match_scratch:DI 4 "=&r"))') == 2
    assert '"r,J,n,m,r"' in md and '"=r,r,r,&r,m"' in md and "sb\\t%1, %2\\n\\tlb\\tr11, %2\\n\\tsub\\tr11, %1, r11" in md
    assert '(define_expand "muldi3"' not in md and "__twm_wrap" not in md
    body = cc[cc.index("_expand_large_constant (rtx dst, rtx src)"):cc.index("_canonicalise_branch (rtx *ops)")]
    assert "gen_adddi3" not in body and "gen_tmul (acc, acc, base)" in body
    assert "gen_tadd (stack_pointer_rtx, stack_pointer_rtx, t)" in cc and "c == GTU || c == LEU" in cc
    assert "{ 1,0,0,0,0,0,0,0,0,1,1,1,0,0,1,0, 1,1 }" in h
    for n in ("bwm", "twm"):
        other = priv.derive_priv(n)
        assert "di3_canonical" not in gen_gcc_port.md(other) and "unsigned_branch_operator" not in gen_gcc_port.md(other)
        assert "{ 1,0,0,0,0,0,0,0,0,0,1,1,0,0,1,0, 1,1 }" in gen_gcc_port.target_h(other)
