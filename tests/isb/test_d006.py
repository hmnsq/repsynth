# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""D-006 paired tests. Exercises generated binutils/GCC ports and compiles the generated
bwm_li22_reloc relocation function directly to verify HI22/LO22/LI22/TPREL encoding and overflow.
Run: python3 -m pytest tests/isb/test_d006.py -v"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/os"))
sys.path.insert(0, str(ROOT / "gen/isb"))
sys.path.insert(0, str(ROOT / "gen/isb/binutils"))

_GENERATED = False


def _ensure_generated() -> None:
    global _GENERATED
    if not _GENERATED:
        subprocess.run([sys.executable, str(ROOT / "gen/isb/binutils/gen_binutils.py")], check=True)
        subprocess.run([sys.executable, str(ROOT / "gen/isb/gcc/gen_gcc_port.py")], check=True)
        _GENERATED = True


def _extract_li22_reloc(machine: str = "bwm") -> str:
    import gen_binutils
    import isa

    src = gen_binutils.elf_c(isa.derive(machine), machine.upper(), 0x574D)
    sig = f"static bfd_reloc_status_type\n{machine}_li22_reloc ("
    start = src.index(sig)
    brace = src.index("{", start)
    depth = 0
    for i in range(brace, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[start : i + 1]
    raise AssertionError(f"Could not find closing brace for {machine}_li22_reloc")


class D006(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_generated()

    def test_li_never_reloc32(self):
        for m in ("bwm", "twm"):
            tc = (ROOT / f"gen/isb/binutils/out/{m}/gas/config/tc-{m}.c").read_text()
            M = m.upper()
            self.assertIn(f"op->format == {M}_FMT_J ? BFD_RELOC_{M}_LI22 : BFD_RELOC_32", tc)
            self.assertIn(
                'if (!strcmp (name, "la") || !strcmp (name, "la.tls") '
                '|| !strcmp (name, "la.pc") || !strcmp (name, "la.got") '
                '|| !strcmp (name, "la.tie"))',
                tc,
            )
            self.assertIn('"%hi22("', tc)
            self.assertIn("r11 is the assembler temporary", tc)

    def test_relocs_and_elf64(self):
        m, M = "bwm", "BWM"
        h = (ROOT / f"gen/isb/binutils/out/{m}/include/elf/{m}.h").read_text()
        for r in ("LI22, 4", "HI22, 5", "LO22, 6"):
            self.assertIn(f"R_{M}_{r}", h)
        e64 = (ROOT / f"gen/isb/binutils/out/{m}/bfd/elf64-{m}.c").read_text()
        self.assertIn("elf64-target.h", e64)
        self.assertIn(f"{m}_elf64_le_vec", e64)
        self.assertIn(f"{m}_li22_reloc", e64)

    def test_hi_lo_split(self):
        """Compile and invoke the generated bwm_li22_reloc from gen_binutils to verify HI22/LO22
        split reconstruction, upper-bit preservation, signed 22-bit overflow detection, LI22 bounds,
        and TPREL TLS offset calculation."""
        cc = shutil.which("gcc") or shutil.which("cc")
        self.assertIsNotNone(cc, "host C compiler is required")
        reloc_fn = _extract_li22_reloc("bwm")
        harness = f"""#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define ATTRIBUTE_UNUSED __attribute__((unused))
#define SEC_THREAD_LOCAL 0x100u

typedef uint64_t bfd_vma;
typedef uint8_t bfd_byte;

typedef enum {{
  bfd_reloc_ok = 0,
  bfd_reloc_overflow = 1,
  bfd_reloc_outofrange = 2,
  bfd_reloc_dangerous = 3
}} bfd_reloc_status_type;

enum {{
  R_BWM_LI22 = 4,
  R_BWM_HI22 = 5,
  R_BWM_LO22 = 6,
  R_BWM_TPREL_HI22 = 7,
  R_BWM_TPREL_LO22 = 8
}};

typedef struct bfd bfd;
typedef struct asection asection;

struct asection {{
  bfd_vma vma;
  bfd_vma output_offset;
  asection *output_section;
  bfd *owner;
  unsigned flags;
  asection *next;
  bfd_vma size;
}};

struct bfd {{
  asection *sections;
}};

typedef struct {{
  unsigned type;
}} reloc_howto_type;

typedef struct {{
  asection *section;
  bfd_vma value;
}} asymbol;

typedef struct {{
  bfd_vma address;
  bfd_vma addend;
  reloc_howto_type *howto;
}} arelent;

static uint32_t bfd_getl32(const bfd_byte *p) {{
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}}

static void bfd_putl32(uint32_t w, bfd_byte *p) {{
  p[0] = (bfd_byte)(w & 0xffu);
  p[1] = (bfd_byte)((w >> 8) & 0xffu);
  p[2] = (bfd_byte)((w >> 16) & 0xffu);
  p[3] = (bfd_byte)((w >> 24) & 0xffu);
}}

static bfd_vma bfd_get_section_limit(bfd *abfd ATTRIBUTE_UNUSED, asection *sec) {{
  return sec->size;
}}

{reloc_fn}

static int64_t sext22(uint32_t word) {{
  uint32_t u = word & 0x3fffffu;
  if (u & 0x200000u)
    return (int64_t)(int32_t)(u | ~0x3fffffu);
  return (int64_t)u;
}}

int main(void) {{
  asection out_sec = {{ .vma = 0, .output_offset = 0, .output_section = NULL, .owner = NULL, .flags = 0, .next = NULL, .size = 16 }};
  bfd abfd = {{ .sections = &out_sec }};
  out_sec.owner = &abfd;
  asection in_sec = {{ .vma = 0, .output_offset = 0, .output_section = &out_sec, .owner = &abfd, .flags = 0, .next = NULL, .size = 16 }};

  const int64_t max_repr = (1LL << 43) - (1LL << 21) - 1;
  const int64_t valid_vals[] = {{
    0, 1, -1, 0x1fffffLL, 0x200000LL, -0x200000LL, 0x3fffffLL, 0x400000LL,
    0x123456789LL, -0x123456789LL, max_repr, -max_repr
  }};

  for (size_t i = 0; i < sizeof(valid_vals) / sizeof(valid_vals[0]); i++) {{
    int64_t v = valid_vals[i];
    uint8_t buf[8] = {{0}};
    uint32_t hi_orig = 0xa5c00000u;
    uint32_t lo_orig = 0x5a800000u;
    bfd_putl32(hi_orig, buf);
    bfd_putl32(lo_orig, buf + 4);

    asymbol sym = {{ .section = &in_sec, .value = (bfd_vma)v }};
    reloc_howto_type h_hi = {{ .type = R_BWM_HI22 }};
    reloc_howto_type h_lo = {{ .type = R_BWM_LO22 }};
    arelent r_hi = {{ .address = 0, .addend = 0, .howto = &h_hi }};
    arelent r_lo = {{ .address = 4, .addend = 0, .howto = &h_lo }};

    assert(bwm_li22_reloc(&abfd, &r_hi, &sym, buf, &in_sec, NULL, NULL) == bfd_reloc_ok);
    assert(bwm_li22_reloc(&abfd, &r_lo, &sym, buf, &in_sec, NULL, NULL) == bfd_reloc_ok);

    uint32_t hi_w = bfd_getl32(buf);
    uint32_t lo_w = bfd_getl32(buf + 4);
    /* Upper 10 bits (opcode/rd) must be preserved verbatim. */
    assert((hi_w & ~0x3fffffu) == hi_orig);
    assert((lo_w & ~0x3fffffu) == lo_orig);

    int64_t hi = sext22(hi_w);
    int64_t lo = sext22(lo_w);
    assert(hi >= -(1LL << 21) && hi < (1LL << 21));
    assert(lo >= -(1LL << 21) && lo < (1LL << 21));
    assert(((hi << 22) + lo) == v);
  }}

  /* Values above max_repr must be flagged as bfd_reloc_overflow by BFD. */
  const int64_t overflow_vals[] = {{ max_repr + 1, (1LL << 43) - 1 }};
  for (size_t i = 0; i < sizeof(overflow_vals) / sizeof(overflow_vals[0]); i++) {{
    uint8_t buf[4] = {{0}};
    asymbol sym = {{ .section = &in_sec, .value = (bfd_vma)overflow_vals[i] }};
    reloc_howto_type h_hi = {{ .type = R_BWM_HI22 }};
    arelent r_hi = {{ .address = 0, .addend = 0, .howto = &h_hi }};
    assert(bwm_li22_reloc(&abfd, &r_hi, &sym, buf, &in_sec, NULL, NULL) == bfd_reloc_overflow);
  }}

  /* LI22 exact signed 22-bit boundary checks. */
  {{
    uint8_t buf[4] = {{0}};
    reloc_howto_type h_li = {{ .type = R_BWM_LI22 }};
    arelent r_li = {{ .address = 0, .addend = 0, .howto = &h_li }};
    asymbol s_ok1 = {{ .section = &in_sec, .value = (bfd_vma)((1LL << 21) - 1) }};
    asymbol s_ok2 = {{ .section = &in_sec, .value = (bfd_vma)(-(1LL << 21)) }};
    asymbol s_ov1 = {{ .section = &in_sec, .value = (bfd_vma)(1LL << 21) }};
    asymbol s_ov2 = {{ .section = &in_sec, .value = (bfd_vma)(-(1LL << 21) - 1) }};
    assert(bwm_li22_reloc(&abfd, &r_li, &s_ok1, buf, &in_sec, NULL, NULL) == bfd_reloc_ok);
    assert(bwm_li22_reloc(&abfd, &r_li, &s_ok2, buf, &in_sec, NULL, NULL) == bfd_reloc_ok);
    assert(bwm_li22_reloc(&abfd, &r_li, &s_ov1, buf, &in_sec, NULL, NULL) == bfd_reloc_overflow);
    assert(bwm_li22_reloc(&abfd, &r_li, &s_ov2, buf, &in_sec, NULL, NULL) == bfd_reloc_overflow);
  }}

  /* TPREL without a TLS section returns bfd_reloc_dangerous; with one, subtracts TLS base. */
  {{
    uint8_t buf[8] = {{0}};
    reloc_howto_type h_thi = {{ .type = R_BWM_TPREL_HI22 }};
    reloc_howto_type h_tlo = {{ .type = R_BWM_TPREL_LO22 }};
    arelent r_thi = {{ .address = 0, .addend = 0, .howto = &h_thi }};
    arelent r_tlo = {{ .address = 4, .addend = 0, .howto = &h_tlo }};
    asymbol sym = {{ .section = &in_sec, .value = 0x501000ULL }};
    assert(bwm_li22_reloc(&abfd, &r_thi, &sym, buf, &in_sec, NULL, NULL) == bfd_reloc_dangerous);

    asection tls_sec = {{ .vma = 0x500000ULL, .output_offset = 0, .output_section = NULL, .owner = &abfd, .flags = SEC_THREAD_LOCAL, .next = NULL, .size = 64 }};
    out_sec.next = &tls_sec;
    assert(bwm_li22_reloc(&abfd, &r_thi, &sym, buf, &in_sec, NULL, NULL) == bfd_reloc_ok);
    assert(bwm_li22_reloc(&abfd, &r_tlo, &sym, buf, &in_sec, NULL, NULL) == bfd_reloc_ok);
    assert(((sext22(bfd_getl32(buf)) << 22) + sext22(bfd_getl32(buf + 4))) == 0x1000LL);
  }}

  return 0;
}}
"""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            src = d / "test_li22_reloc.c"
            exe = d / "test_li22_reloc"
            src.write_text(harness, encoding="utf-8")
            subprocess.run(
                [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", str(src), "-o", str(exe)],
                check=True,
                capture_output=True,
                text=True,
            )
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_gcc_la_and_r11(self):
        md = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.md").read_text()
        h = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.h").read_text()
        self.assertIn("la%A1\t%0, %1", md)
        self.assertIn("{ 1,0,0,0,0,0,0,0,0,0,1,1,0,0,1,0, 1,1 }", h)

    def test_ports_use_la_for_symbols(self):
        import contract
        import ports
        mc = contract.machine_contract("bwm")
        self.assertIn("la r14, init_thread_union", ports.linux_arch(mc)["arch/bwm/kernel/head.S"])
        self.assertIn("la r1, TRAPFRAME", ports.xv6_port(mc)["kernel/trampoline.S"])


class Tls(unittest.TestCase):
    """Gap 5: local-exec TLS paired text checks."""

    @classmethod
    def setUpClass(cls):
        _ensure_generated()

    def test_tls_text(self):
        tc = (ROOT / "gen/isb/binutils/out/bwm/gas/config/tc-bwm.c").read_text()
        self.assertIn('!strcmp (name, "la.tls")', tc)
        self.assertIn('emit_word ("add", rd, rd, 10, NULL, 0)', tc)
        h = (ROOT / "gen/isb/binutils/out/bwm/include/elf/bwm.h").read_text()
        self.assertIn("R_BWM_TPREL_HI22, 7", h)
        md = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.md").read_text()
        self.assertIn('(define_insn "tls_le"', md)
        cc = (ROOT / "gen/isb/gcc/out/bwm/gcc/config/bwm/bwm.cc").read_text()
        self.assertIn("#define TARGET_HAVE_TLS true", cc)


if __name__ == "__main__":
    unittest.main()
