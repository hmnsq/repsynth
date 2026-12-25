# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: entropy-coded instruction streams (ARC-ENC): the code table as an input, written by the user or
derived from an instruction-frequency profile (INT-19, ENC-01 to ENC-03), its validation, and the generators that
consume it: QEMU's pre-decoder in front of decodetree (AD-09) and customasm's rules.

What goes in it: the table value (C-CODETABLE), its loader, its derivation from a profile, its validation, and two
emitters. What must not: the RTL decoder, which already exists (gen/isb/huffman/gen_huffman.py, WP-E1) and reads the
same table.

Why one file: the table is the input; loading, deriving and validating it are separate from its consumers, so a
change of table touches nothing else.
Architecture: ARC-ENC. Design: DES-ENC-101 to DES-ENC-105.
"""
from __future__ import annotations

import itertools
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CodeTable:
    """C-CODETABLE as one value

    Errors and invariants: every opcode of the instance has a code
    Why a function of its own: the contract as a type, as C.3 and C.4 do
    Traces: MRD ENC-01 | Design: DES-ENC-106
    Tested by: tests/isb/test_codetable.py::test_table_value_holds_contract
    """
    instance: str
    codes: dict = field(default_factory=dict)       # instruction name → its code, "0" and "1", first-read bit first
    operands: dict = field(default_factory=dict)    # format → [[field, width] or [field, width, "signed"], ...]
    bit_order: str = "msb_first"                    # stream bit k is bit 7 - (k mod 8) of byte k div 8


def load(path: Path) -> CodeTable:
    """a written table → C-CODETABLE

    Errors and invariants: refuses a table that is not prefix-free or misses an opcode
    Why a function of its own: input, read once
    Traces: MRD ENC-01 | Design: DES-ENC-101
    Tested by: tests/isb/test_codetable.py::test_load_refuses_non_prefix_free
    """
    import yaml
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import isa
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    table = CodeTable(instance=str(doc["instance"]), codes={str(k): str(v) for k, v in (doc.get("codes") or {}).items()},
                      operands={str(k): [list(f) for f in v] for k, v in (doc.get("operands") or {}).items()},
                      bit_order=str(doc.get("bit_order", "msb_first")))
    problems = validate(table, isa.derive(table.instance))
    if problems:
        raise ValueError(f"{path}: " + "; ".join(problems))
    return table


def from_profile(counts: dict) -> CodeTable:
    """instruction counts → a Huffman table, ties broken by opcode order so the result is deterministic

    Errors and invariants: every opcode gets a code even with count 0
    Why a function of its own: the profile path of ENC-03
    Traces: MRD ENC-03 | Design: DES-ENC-102
    Tested by: tests/isb/test_codetable.py::test_profile_table_deterministic
    """
    # Huffman's construction. Ties are broken by opcode order, taken as the order of the keys of `counts` (a profile lists
    # the instance's instructions in its instruction table's order), so the same profile always gives the same table; an
    # instruction with count 0 still gets a code. The operands are the fixed fields of the family, in field order.
    import heapq
    names = list(counts)
    if not names:
        raise ValueError("an empty profile has no table")
    if len(names) == 1:
        return CodeTable(instance="", codes={names[0]: "0"}, operands=_family_operands())
    heap = [(int(counts[nm]), i, i, None, None) for i, nm in enumerate(names)]   # (weight, order, id, left, right)
    heapq.heapify(heap)
    nodes = {i: (None, None) for i in range(len(names))}
    nid = len(names)
    while len(heap) > 1:
        w1, o1, i1, _, _ = heapq.heappop(heap)
        w2, o2, i2, _, _ = heapq.heappop(heap)
        nodes[nid] = (i1, i2)
        heapq.heappush(heap, (w1 + w2, min(o1, o2), nid, i1, i2))
        nid += 1
    codes = {}
    stack = [(heap[0][2], "")]
    while stack:
        k, prefix = stack.pop()
        left, right = nodes[k]
        if left is None:
            codes[names[k]] = prefix or "0"
        else:
            stack.append((right, prefix + "1"))
            stack.append((left, prefix + "0"))
    return CodeTable(instance="", codes={nm: codes[nm] for nm in names}, operands=_family_operands())


def validate(table: CodeTable, instance: dict) -> list:
    """→ problems: prefix-freeness, coverage, operand fields fit

    Errors and invariants: pure
    Why a function of its own: it is one element of the design.
    Traces: MRD ENC-01 | Design: DES-ENC-103
    Tested by: tests/isb/test_codetable.py::test_validate_lists_problems
    """
    problems = []
    codes = table.codes
    for name, c in codes.items():
        if not c or set(c) - {"0", "1"}:
            problems.append(f"{name}: code {c!r} is not a string of 0 and 1")
    items = sorted(codes.items(), key=lambda kv: (kv[1], kv[0]))
    for (a, ca), (b, cb) in itertools.pairwise(items):
        if cb.startswith(ca):   # sorted, so a code that is a prefix of another sorts just before one that starts with it
            problems.append(f"not prefix-free: the code of {a} ({ca}) begins the code of {b} ({cb})")
    names = [i["name"] for i in instance["instructions"]]
    problems += [f"{n}: no code" for n in names if n not in codes]
    problems += [f"{n}: a code, but no such instruction in {instance['name']}" for n in codes if n not in names]
    if table.bit_order != "msb_first":
        problems.append(f"bit order {table.bit_order!r}: only msb_first is read by the predecoder and customasm")
    for fmt in sorted({i["format"] for i in instance["instructions"]}):
        fixed = instance["formats"][fmt]
        need = {k: v for k, v in fixed.items() if k not in ("op", "zero")}
        have = {f[0]: f for f in table.operands.get(fmt, [])}
        for k, v in need.items():
            if k not in have:
                problems.append(f"format {fmt}: field {k} has no operand in the table")
                continue
            width, signed = int(have[k][1]), len(have[k]) > 2 and have[k][2] == "signed"
            fixed_width, fixed_signed = v[0] - v[1] + 1, len(v) > 2 and v[2] == "signed"
            if width > fixed_width or width < 1:
                problems.append(f"format {fmt}: {k} of {width} bits does not fit the fixed field of {fixed_width}")
            if signed != fixed_signed:
                problems.append(f"format {fmt}: {k} is {'signed' if signed else 'unsigned'} in the table, not in the family")
        problems += [f"format {fmt}: operand {k} is not a field of the format" for k in have if k not in need]
    return problems


def predecoder_c(table: CodeTable, instance: dict) -> str:
    """→ C for QEMU: {m}_predecode(env, pc_bits, &word, &len) reads the coded stream at a bit address and returns the fixed 32-bit word that decodetree takes

    Errors and invariants: the program counter of a coded instance counts bits (AD-14); branch targets may be any bit offset
    Why a function of its own: decodetree stays as it is (AD-09)
    Traces: MRD ENC-02 | Design: DES-ENC-104
    Tested by: tests/isb/test_codetable.py::test_predecoder_matches_table
    """
    # The table is searched by code length, shortest first; the operands of the matching format are read and placed at
    # their positions in the fixed 32-bit word, which decodetree then takes unchanged (AD-09). Bits are read through
    # translator_ldub, so QEMU sees every byte of code a translation block uses.
    n, N = instance["name"], instance["name"].upper()
    names = [i["name"] for i in instance["instructions"]]
    by_name = {i["name"]: i for i in instance["instructions"]}
    fmts = sorted({i["format"] for i in instance["instructions"]})
    entries = []
    for nm in names:
        c = table.codes[nm]
        entries.append(f"    {{ 0x{int(c, 2):X}U, {len(c)}U, {by_name[nm]['opcode']}U, {fmts.index(by_name[nm]['format'])}U }},   /* {nm}: {c} */")
    cases = []
    for k, fmt in enumerate(fmts):
        fixed = instance["formats"][fmt]
        lines = []
        for f in table.operands[fmt]:
            name, width = f[0], int(f[1])
            hi, lo = fixed[name][0], fixed[name][1]
            fw = hi - lo + 1
            lines.append(f"        v = {n}_stream_bits(env, db, pos, {width}U);   /* {name} */\n        pos += {width}U;")
            if width < fw and len(f) > 2:   # sign-extend a shorter signed operand to the fixed field
                lines.append(f"        if (((v >> {width - 1}U) & 1U) != 0U) {{\n            v |= ~((1ULL << {width}U) - 1U);\n        }}")
            lines.append(f"        w |= (uint32_t)((v & 0x{(1 << fw) - 1:X}ULL) << {lo}U);")
        cases.append(f"    case {k}U:   /* format {fmt} */\n" + "\n".join(lines) + "\n        break;")
    op_lo = instance["formats"][fmts[0]]["op"][1]
    maxlen = max(len(c) for c in table.codes.values())
    return f"""/* {NOTICE}
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * predecode.c.inc: the code table of {n} (spec/reps/machine/codes/{n}.yaml) read at a bit address and turned into
 * the fixed 32-bit word that decodetree takes (DES-ENC-104, AD-09, AD-14). Generated by gen/isb/codetable.py. Do not
 * edit. Included by translate.c, after decode-insn.c.inc.
 */

typedef struct {{
    uint32_t code;     /* the code's bits; the first bit read is the most significant */
    uint32_t len;      /* its length in bits */
    uint32_t opcode;   /* the opcode of the fixed encoding */
    uint32_t format;   /* the operand format, numbered as in the switch below */
}} {N}CodeEntry;

static const {N}CodeEntry {n}_codes[{len(entries)}] = {{
{chr(10).join(entries)}
}};

/* stream bit k: bit 7 - (k mod 8) of byte k div 8 */
static uint32_t {n}_stream_bit(CPU{N}State *env, DisasContextBase *db, uint64_t k)
{{
    uint32_t byte = translator_ldub(env, db, (vaddr)(k >> 3));

    return (byte >> (7U - (uint32_t)(k & 7U))) & 1U;
}}

/* the next width bits from bit k, the first read the most significant */
static uint64_t {n}_stream_bits(CPU{N}State *env, DisasContextBase *db, uint64_t k, uint32_t width)
{{
    uint64_t v = 0U;
    uint32_t i;

    for (i = 0U; i < width; i++) {{
        v = (v << 1) | (uint64_t){n}_stream_bit(env, db, k + i);
    }}
    return v;
}}

static bool {n}_predecode(CPU{N}State *env, DisasContextBase *db, uint64_t pc_bits, uint32_t *word, uint32_t *len)
{{
    uint32_t acc = 0U;
    uint32_t k;
    uint32_t i;

    for (k = 1U; k <= {maxlen}U; k++) {{
        acc = (acc << 1) | {n}_stream_bit(env, db, pc_bits + k - 1U);
        for (i = 0U; i < {len(entries)}U; i++) {{
            if (({n}_codes[i].len == k) && ({n}_codes[i].code == acc)) {{
                uint64_t pos = pc_bits + k;
                uint64_t v;
                uint32_t w = {n}_codes[i].opcode << {op_lo}U;

                switch ({n}_codes[i].format) {{
{chr(10).join(cases)}
                default:
                    return false;
                }}
                *word = w;
                *len = (uint32_t)(pos - pc_bits);
                return true;
            }}
        }}
    }}
    return false;
}}
"""


def customasm_rules(table: CodeTable, instance: dict) -> str:
    """→ customasm rules that emit each instruction's code and operands as a bit string

    Errors and invariants: none beyond the types.
    Why a function of its own: the assembler is driven, not written
    Traces: MRD ENC-01, ISB-02 | Design: DES-ENC-105
    Tested by: tests/isb/test_codetable.py::test_assemble_decode_round_trip
    """
    # customasm writes a rule's bits in order, most significant first, which is the table's stream order; with #bits 1
    # the address unit is one bit, so `$` and branch targets are bit addresses (AD-14) and offsets count bits.
    n = instance["name"]
    rules = []
    for ins in instance["instructions"]:
        name, fmt = ins["name"], ins["format"]
        code = f"0b{table.codes[name]}"
        ops = {f[0]: int(f[1]) for f in table.operands[fmt]}
        if fmt == "R":
            rules.append(f"    {name} {{rd: reg}}, {{ra: reg}}, {{rb: reg}} => {code} @ rd`{ops['rd']} @ ra`{ops['ra']} @ rb`{ops['rb']}")
        elif fmt == "U":
            rules.append(f"    {name} {{rd: reg}}, {{ra: reg}} => {code} @ rd`{ops['rd']} @ ra`{ops['ra']}")
        elif fmt == "I":
            rules.append(f"    {name} {{rd: reg}}, {{imm: s{ops['imm']}}}({{ra: reg}}) => {code} @ rd`{ops['rd']} @ ra`{ops['ra']} @ imm`{ops['imm']}")
        elif fmt == "B":
            w = ops["imm"]
            rules.append(f"    {name} {{ra: reg}}, {{rb: reg}}, {{target}} => {{\n"
                         f"        off = target - $\n"
                         f"        $assert(off >= -(1 << {w - 1}) && off < (1 << {w - 1}), \"branch out of range\")\n"
                         f"        {code} @ ra`{ops['ra']} @ rb`{ops['rb']} @ off`{w}\n    }}")
        elif fmt == "J" and name == "jal":
            w = ops["imm"]
            rules.append(f"    {name} {{rd: reg}}, {{target}} => {{\n"
                         f"        off = target - $\n"
                         f"        $assert(off >= -(1 << {w - 1}) && off < (1 << {w - 1}), \"jump out of range\")\n"
                         f"        {code} @ rd`{ops['rd']} @ off`{w}\n    }}")
        elif fmt == "J":
            rules.append(f"    {name} {{rd: reg}}, {{imm: s{ops['imm']}}} => {code} @ rd`{ops['rd']} @ imm`{ops['imm']}")
        else:
            raise ValueError(f"{n}: format {fmt} has no customasm rule")
    return (f"; {NOTICE}\n; SPDX-License-Identifier: GPL-3.0-only\n"
            f"; customasm rules of the coded instance {n}, generated by gen/isb/codetable.py from its code table. Do not edit.\n"
            "; The address unit is one bit (AD-14): `$` and every branch or jump target are bit addresses.\n"
            "#bits 1\n\n#subruledef reg\n{\n    r{n: u4} => n`4\n}\n\n#ruledef\n{\n" + "\n".join(rules) + "\n}\n")


NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."


def _family_operands() -> dict:
    """The operand fields of the family's fixed formats, in field order, at their fixed widths: the operands of a table
    derived from a profile, which codes the opcode only (DES-ENC-102)

    Traces: MRD ENC-03 | Design: DES-ENC-102
    Tested by: tests/isb/test_codetable.py::test_profile_table_deterministic
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import isa
    fam = isa.family()
    fmts = fam["encoding"]["encodings"][fam["encoding"]["active"]]["formats"]
    out = {}
    for fmt, fields in fmts.items():
        ops = [(k, v) for k, v in fields.items() if k not in ("op", "zero")]
        ops.sort(key=lambda kv: -kv[1][0])   # in the order of the fixed word, most significant field first
        out[fmt] = [[k, v[0] - v[1] + 1] + (["signed"] if len(v) > 2 and v[2] == "signed" else []) for k, v in ops]
    return out
