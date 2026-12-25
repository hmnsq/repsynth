# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""G1 priv_qemu paired tests (written, not run). Run: python3 -m unittest tests/isb/test_priv_qemu.py -v"""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gen/isb"))
import priv  # noqa: E402
import priv_qemu  # noqa: E402

MACHINES = ("bwm", "twm")


class PrivQemu(unittest.TestCase):
    def test_every_csr_once_in_read_switch(self):
        for n in MACHINES:
            p = priv.derive_priv(n)
            t = priv_qemu.emit_csr_c(p)
            read = t.split("_csr_write")[0]
            for c in p["priv"]["csrs"]:
                self.assertEqual(read.count(f"case 0x{c['number']:03X}:"), 1, c["name"])

    def test_read_only_csr_not_writable(self):
        p = priv.derive_priv("bwm")
        write = priv_qemu.emit_csr_c(p).split("_csr_write")[1]
        self.assertNotIn("case 0xC01:", write)

    def test_decode_opcodes_equal_allocation(self):
        for n in MACHINES:
            p = priv.derive_priv(n)
            alloc = priv.allocate_opcodes(priv.load(), __import__("isa").derive(n))
            lines = priv_qemu.emit_decode_lines(p).splitlines()
            self.assertEqual(len(lines), len(alloc))
            for line in lines:
                name, bits = line.split()[:2]
                self.assertEqual(int(bits, 2), alloc[name])
                bits = "".join(x for x in line.split()[1:] if not x.startswith("@"))
                self.assertEqual(len(bits), 32)

    def test_one_trans_per_privileged_instruction(self):
        p = priv.derive_priv("bwm")
        t = priv_qemu.emit_trans_functions(p)
        names = [i["name"] for i in p["instructions"] if i.get("privileged")]
        self.assertEqual(sorted(re.findall(r"static bool trans_(\w+)\(", t)), sorted(names))

    def test_helper_names_match(self):
        p = priv.derive_priv("bwm")
        h, c = priv_qemu.emit_helpers(p)
        for name in re.findall(r"DEF_HELPER\w*\((\w+),", h):
            self.assertIn(f"helper_{name}(", c)
        self.assertIn("env->csr_epc = env->pc;", c)

    def test_tlb_fill_parameters(self):
        p = priv.derive_priv("bwm")
        t = priv_qemu.emit_tlb_fill(p)
        self.assertIn("levels=3", t)
        self.assertIn("page 4096", t)
        self.assertIn("#define PG_SHIFT 12", t)
        for cause in (12, 13, 15):
            self.assertIn(str(cause), t)

    def test_cpu_state_field_per_csr(self):
        p = priv.derive_priv("twm")
        t = priv_qemu.emit_cpu_state(p)
        for c in p["priv"]["csrs"]:
            self.assertIn(f"uint64_t csr_{c['name']};", t)
        self.assertIn("uint64_t mode;", t)


if __name__ == "__main__":
    unittest.main()


def test_twm41_page_walk():
    """Verifies: overlay('twm41') page walker | Design: DES-TWM41-104 | MRD WMS-01, D16

    Behaviour checked: reads entries through the translator; addresses as integers.
    Command: python3 -m pytest tests/isb/test_priv_qemu.py::test_twm41_page_walk
    """
    import priv_qemu_target

    cc = shutil.which("gcc") or shutil.which("cc")
    assert cc, "host C compiler is required to execute the generated twm41 page walker"

    ov = priv_qemu_target.overlay("twm41")
    cpu_c = ov["target/twm41/cpu.c"]
    translate_c = ov["target/twm41/translate.c"]

    # twm41 has fast_path=False: privileged helpers writing dest(a->rd) must flush back via wb_flush().
    assert "wb_flush();" in translate_c
    assert "address_space_ldq_le(cs->as, a + idx * 8, MEMTXATTRS_UNSPECIFIED, NULL)" in cpu_c

    # Extract the exact generated PTE macros and twm41_cpu_tlb_fill body from overlay('twm41').
    start = cpu_c.index("#define PG_SHIFT 12")
    fn_start, fn_end = priv_qemu_target._func_span(cpu_c, "static bool twm41_cpu_tlb_fill(", "target/twm41/cpu.c")
    assert start < fn_start < fn_end
    walker_c = cpu_c[start:fn_end]

    harness_c = f"""#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>

typedef uint64_t vaddr;
typedef int MMUAccessType;
enum {{ MMU_DATA_LOAD = 0, MMU_DATA_STORE = 1, MMU_INST_FETCH = 2 }};
enum {{ PAGE_READ = 1, PAGE_WRITE = 2, PAGE_EXEC = 4 }};
#define TARGET_PAGE_SIZE 4096ULL
#define TARGET_PAGE_MASK (~(TARGET_PAGE_SIZE - 1ULL))
#define TWM41_ADDR_LIMIT 0x20000000ULL
#define MEMTXATTRS_UNSPECIFIED 0

typedef struct {{
    uint8_t *ram;
    size_t ram_size;
}} AddressSpace;

typedef struct {{
    uint64_t csr_satp;
    uint64_t mode;
}} CPUTWM41State;

typedef struct {{
    AddressSpace *as;
    CPUTWM41State env;
}} CPUState;

static inline CPUTWM41State *cpu_env(CPUState *cs) {{ return &cs->env; }}

static uint64_t address_space_ldq_le(AddressSpace *as, uint64_t addr, int attrs, void *res) {{
    (void)attrs; (void)res;
    uint64_t v = 0;
    assert(addr + 8ULL <= as->ram_size);
    memcpy(&v, as->ram + addr, sizeof(v));
    return v;
}}

static struct {{
    int calls;
    vaddr va;
    uint64_t pa;
    int prot;
    int mmu_idx;
    uint64_t page_size;
}} g_tlb;

static void tlb_set_page(CPUState *cs, vaddr va, uint64_t pa, int prot, int mmu_idx, uint64_t sz) {{
    (void)cs;
    g_tlb.calls++;
    g_tlb.va = va;
    g_tlb.pa = pa;
    g_tlb.prot = prot;
    g_tlb.mmu_idx = mmu_idx;
    g_tlb.page_size = sz;
}}

static jmp_buf g_trap_jmp;
static struct {{
    int trapped;
    int faulted;
    uint64_t cause;
    uint64_t tval;
}} g_trap;

static void cpu_restore_state(CPUState *cs, uintptr_t retaddr) {{ (void)cs; (void)retaddr; }}

static void twm41_trap_enter(CPUTWM41State *env, uint64_t cause, uint64_t tval) {{
    (void)env;
    g_trap.trapped = 1;
    g_trap.cause = cause;
    g_trap.tval = tval;
}}

static __attribute__((noreturn)) void cpu_loop_exit(CPUState *cs) {{
    (void)cs;
    longjmp(g_trap_jmp, 1);
}}

static __attribute__((noreturn)) void twm41_fault(CPUState *cs, uintptr_t retaddr, const char *msg) {{
    (void)cs; (void)retaddr; (void)msg;
    g_trap.faulted = 1;
    longjmp(g_trap_jmp, 2);
}}

{walker_c}

static void put_u64(uint8_t *ram, uint64_t addr, uint64_t v) {{
    memcpy(ram + addr, &v, sizeof(v));
}}

static int call_walk(CPUState *cs, vaddr va, MMUAccessType acc, int mmu_idx, bool probe, bool *ret_out) {{
    memset(&g_tlb, 0, sizeof(g_tlb));
    memset(&g_trap, 0, sizeof(g_trap));
    int j = setjmp(g_trap_jmp);
    if (j == 0) {{
        *ret_out = twm41_cpu_tlb_fill(cs, va, 8, acc, mmu_idx, probe, 0);
        return 0;
    }}
    return j;
}}

int main(void) {{
    uint8_t *ram = calloc(1, 0x10000);
    assert(ram != NULL);
    AddressSpace as = {{ ram, 0x10000 }};
    CPUState cs = {{ &as, {{ 0ULL, 3ULL }} }};
    bool ok = false;

    /* 1. satp.MODE == 0: identity mapping with full RWX permissions. */
    assert(call_walk(&cs, 0x1234ULL, MMU_DATA_LOAD, 0, false, &ok) == 0);
    assert(ok && g_tlb.calls == 1 && g_tlb.va == 0x1000ULL && g_tlb.pa == 0x1000ULL);
    assert(g_tlb.prot == (PAGE_READ | PAGE_WRITE | PAGE_EXEC));

    /* Build 3-level Sv39 page table: L2 at 0x4000, L1 at 0x5000, L0 at 0x6000. */
    put_u64(ram, 0x4000 + 0 * 8, ((0x5000ULL >> 12) << 10) | PTE_V);
    put_u64(ram, 0x5000 + 0 * 8, ((0x6000ULL >> 12) << 10) | PTE_V);
    /* Aligned 2 MiB superpage at L1[2] (VA 0x400000 -> PA 0x600000, R|W). */
    put_u64(ram, 0x5000 + 2 * 8, ((0x600000ULL >> 12) << 10) | PTE_V | PTE_R | PTE_W);
    /* Misaligned 2 MiB superpage at L1[3] (VA 0x600000, PPN low 9 bits non-zero). */
    put_u64(ram, 0x5000 + 3 * 8, ((0x601000ULL >> 12) << 10) | PTE_V | PTE_R);
    /* L0[2]: VA 0x2000 -> PA 0x8000 (M-only R|X). */
    put_u64(ram, 0x6000 + 2 * 8, ((0x8000ULL >> 12) << 10) | PTE_V | PTE_R | PTE_X);
    /* L0[3]: VA 0x3000 -> PA 0x9000 (U-accessible R|W, non-exec). */
    put_u64(ram, 0x6000 + 3 * 8, ((0x9000ULL >> 12) << 10) | PTE_V | PTE_R | PTE_W | PTE_U);
    /* L0[4]: reserved invalid encoding (V=1, R=0, W=1). */
    put_u64(ram, 0x6000 + 4 * 8, ((0xA000ULL >> 12) << 10) | PTE_V | PTE_W);
    /* L0[5]: VA 0x5000 -> out-of-range physical address >= TWM41_ADDR_LIMIT. */
    put_u64(ram, 0x6000 + 5 * 8, ((0x20000000ULL >> 12) << 10) | PTE_V | PTE_R);

    cs.env.csr_satp = (8ULL << 60) | (0x4000ULL >> 12);
    cs.env.mode = 3ULL;

    /* 2. 3-level 4 KiB translation in M-mode: VA 0x2345 -> PA 0x8000. */
    assert(call_walk(&cs, 0x2345ULL, MMU_INST_FETCH, 0, false, &ok) == 0);
    assert(ok && g_tlb.va == 0x2000ULL && g_tlb.pa == 0x8000ULL && g_tlb.prot == (PAGE_READ | PAGE_EXEC));

    /* 3. Store to R|X page faults with cause 15 (store_page_fault). */
    assert(call_walk(&cs, 0x2345ULL, MMU_DATA_STORE, 0, false, &ok) == 1);
    assert(g_trap.trapped && g_trap.cause == 15ULL && g_trap.tval == 0x2345ULL);

    /* 4. 2 MiB superpage walk: VA 0x401234 -> PA 0x601000. */
    assert(call_walk(&cs, 0x401234ULL, MMU_DATA_STORE, 0, false, &ok) == 0);
    assert(ok && g_tlb.va == 0x401000ULL && g_tlb.pa == 0x601000ULL && g_tlb.prot == (PAGE_READ | PAGE_WRITE));

    /* 5. Misaligned superpage faults with cause 13 (load_page_fault). */
    assert(call_walk(&cs, 0x600000ULL, MMU_DATA_LOAD, 0, false, &ok) == 1);
    assert(g_trap.trapped && g_trap.cause == 13ULL && g_trap.tval == 0x600000ULL);

    /* 6. M-mode may touch U-mode page (L0[3]); fetch on non-X page faults with cause 12. */
    assert(call_walk(&cs, 0x3000ULL, MMU_DATA_LOAD, 0, false, &ok) == 0);
    assert(ok && g_tlb.pa == 0x9000ULL);
    assert(call_walk(&cs, 0x3000ULL, MMU_INST_FETCH, 0, false, &ok) == 1);
    assert(g_trap.trapped && g_trap.cause == 12ULL && g_trap.tval == 0x3000ULL);

    /* 7. U-mode accessing non-U page (L0[2]) faults; accessing U page (L0[3]) succeeds. */
    cs.env.mode = 0ULL;
    assert(call_walk(&cs, 0x2000ULL, MMU_DATA_LOAD, 1, false, &ok) == 1);
    assert(g_trap.trapped && g_trap.cause == 13ULL && g_trap.tval == 0x2000ULL);
    assert(call_walk(&cs, 0x3000ULL, MMU_DATA_STORE, 1, false, &ok) == 0);
    assert(ok && g_tlb.pa == 0x9000ULL && g_tlb.mmu_idx == 1);

    /* 8. Reserved W=1,R=0 PTE and unmapped VA fault; probe mode returns false without trapping. */
    cs.env.mode = 3ULL;
    assert(call_walk(&cs, 0x4000ULL, MMU_DATA_LOAD, 0, false, &ok) == 1);
    assert(g_trap.trapped && g_trap.cause == 13ULL);
    assert(call_walk(&cs, 0x7000ULL, MMU_DATA_LOAD, 0, true, &ok) == 0);
    assert(!ok && !g_trap.trapped && g_tlb.calls == 0);

    /* 9. Physical address at/above TWM41_ADDR_LIMIT: probe returns false, non-probe calls twm41_fault. */
    assert(call_walk(&cs, 0x5000ULL, MMU_DATA_LOAD, 0, true, &ok) == 0);
    assert(!ok && !g_trap.faulted);
    assert(call_walk(&cs, 0x5000ULL, MMU_DATA_LOAD, 0, false, &ok) == 2);
    assert(g_trap.faulted);

    free(ram);
    return 0;
}}
"""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        src = d / "test_twm41_walk.c"
        exe = d / "test_twm41_walk"
        src.write_text(harness_c)
        subprocess.run(
            [cc, "-std=gnu11", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Werror", "-O2", str(src), "-o", str(exe)],
            check=True,
            capture_output=True,
            text=True,
        )
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
        assert run.returncode == 0, f"twm41 page walk harness failed: {run.stderr}"
