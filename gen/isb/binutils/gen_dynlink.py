# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Dynamic linking for the ELF64 target of a word machine (item F, 8 November 2026): the BFD backend that ld needs
to link shared objects and position-independent executables, generated beside gen_binutils.py and appended to
bfd/elf64-<m>.c. Design (written down so a peer can check it):

- Position-independent addresses use the base ISA only: `la.pc rd, sym` is
      li rd,%pchi; li r11,22; shl rd,rd,r11; li r11,%pclo; add rd,rd,r11; jal r11,+1; add rd,rd,r11
  where jal writes the address L of the next instruction into r11. The HI22 relocation sits 24 bytes before L and the
  LO22 relocation 12 bytes before it, so PCREL_HI22 = S+A-(P+24) and PCREL_LO22 = S+A-(P+12), split as hi<<22 + lo.
  `la.got` reads the address from the symbol's GOT slot (GOT_PCHI22/LO22); `la.tie` reads a thread-pointer offset
  from its GOT slot and adds r10 (TLS_IE_PCHI22/LO22).
- No lazy binding: every link gets DF_BIND_NOW, the loader fills the GOT at load time, and there is no PLT0. A PLT
  entry (36 bytes) loads its GOT slot pc-relatively into r7 and jumps; r7, r11 are free at a call boundary.
- One GOT (.got) for data and functions; GOT[0] holds the link-time address of _DYNAMIC. JUMP_SLOT relocations go to
  .rela.plt, all others (RELATIVE, 64, GLOB_DAT, TPREL64) to .rela.got.
- No copy relocations: executables that use shared objects are PIE (GCC's default for the Linux triple) or static.
  Absolute relocations in position-independent output are refused with "recompile with -fPIC".

Paired tests: tests/isb/test_dynlink.py (written, not run)."""
from __future__ import annotations

# relocation numbers 9 .. 22 (0 .. 8 are in gen_binutils.py)
RELOCS = [("64", 9), ("PCREL_HI22", 10), ("PCREL_LO22", 11), ("GOT_PCHI22", 12), ("GOT_PCLO22", 13),
          ("TLS_IE_PCHI22", 14), ("TLS_IE_PCLO22", 15), ("RELATIVE", 16), ("GLOB_DAT", 17), ("JUMP_SLOT", 18),
          ("TPREL64", 19), ("DTPMOD64", 20), ("DTPREL64", 21)]
BFD_STATIC = ["PCREL_HI22", "PCREL_LO22", "GOT_PCHI22", "GOT_PCLO22", "TLS_IE_PCHI22", "TLS_IE_PCLO22"]   # gas emits these (order matters: tc_fix_adjustable)
PLT_ENTRY_SIZE = 36


def reloc_numbers(M: str) -> str:
    """Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-014
    Tested by: none yet (phase 5 names one)"""
    return "".join(f"\n  RELOC_NUMBER (R_{M}_{name}, {num})" for name, num in RELOCS)


def howtos(M: str, n: str) -> str:
    """Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-015
    Tested by: none yet (phase 5 names one)"""
    out = []
    for name, num in RELOCS:
        if name in ("64", "RELATIVE", "GLOB_DAT", "JUMP_SLOT", "TPREL64", "DTPMOD64", "DTPREL64"):
            out.append(f'  HOWTO (R_{M}_{name}, 0, 8, 64, false, 0, complain_overflow_dont, bfd_elf_generic_reloc, "R_{M}_{name}", false, 0, ~(bfd_vma) 0, false),')
        else:
            out.append(f'  HOWTO (R_{M}_{name}, 0, 4, 22, false, 0, complain_overflow_dont, bfd_elf_generic_reloc, "R_{M}_{name}", false, 0, 0x3fffff, false),')
    return "\n".join(out)


def lookups(M: str, n: str) -> str:
    """Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-016
    Tested by: none yet (phase 5 names one)"""
    out = [f"    case BFD_RELOC_64: return &{n}_howto[R_{M}_64];"]
    out += [f"    case BFD_RELOC_{M}_{name}: return &{n}_howto[R_{M}_{name}];" for name in BFD_STATIC]
    return "\n".join(out)


def bfd_enums(M: str) -> str:
    """Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-017
    Tested by: none yet (phase 5 names one)"""
    return "".join(f"\nENUMX\n  BFD_RELOC_{M}_{name}" for name in BFD_STATIC)


def _op(m: dict, name: str) -> int:
    """Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-018
    Tested by: none yet (phase 5 names one)"""
    return next(i["opcode"] for i in m["instructions"] if i["name"] == name)


def _backend_c_0_3_3(m: dict, M: str) -> str:
    """The ELF64 dynamic-linking backend: hash table, check_relocs, adjust_dynamic_symbol, late_size_sections,
    relocate_section, finish_dynamic_symbol, finish_dynamic_sections, and the backend macros.

    Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-019
    Tested by: none yet (phase 5 names one)
    """
    n = m["name"]
    ops = {k: _op(m, k) for k in ("li", "shl", "add", "jal", "ld", "jalr")}
    return f"""
/* ---------------------------------------------------------------- dynamic linking (gen/isb/binutils/gen_dynlink.py) */
#define ELF_DYNAMIC_INTERPRETER "/lib/ld-linux-{n}.so.1"
#define PLT_ENTRY_SIZE {PLT_ENTRY_SIZE}
#define RELA_SIZE sizeof (Elf64_External_Rela)
#define ENC_J(op, rd, imm) ({n}_codec_word_J ((op), (rd), (imm)))
#define ENC_R(op, rd, ra, rb) ({n}_codec_word_R ((op), (rd), (ra), (rb)))
#define ENC_I(op, rd, ra, imm) ({n}_codec_word_I ((op), (rd), (ra), (imm)))
#define OP_LI {ops['li']}
#define OP_SHL {ops['shl']}
#define OP_ADD {ops['add']}
#define OP_JAL {ops['jal']}
#define OP_LD {ops['ld']}
#define OP_JALR {ops['jalr']}

struct {n}_link_hash_entry
{{
  struct elf_link_hash_entry elf;
  unsigned char tls_ie;          /* the GOT slot holds a thread-pointer offset */
}};
#define {n}_hash_entry(h) ((struct {n}_link_hash_entry *) (h))

static struct bfd_hash_entry *
{n}_link_hash_newfunc (struct bfd_hash_entry *entry, struct bfd_hash_table *table, const char *string)
{{
  if (entry == NULL)
    {{
      entry = bfd_hash_allocate (table, sizeof (struct {n}_link_hash_entry));
      if (entry == NULL)
        return NULL;
    }}
  entry = _bfd_elf_link_hash_newfunc (entry, table, string);
  if (entry != NULL)
    {n}_hash_entry (entry)->tls_ie = 0;
  return entry;
}}

static struct bfd_link_hash_table *
{n}_link_hash_table_create (bfd *abfd)
{{
  struct elf_link_hash_table *ret = bfd_zmalloc (sizeof (*ret));
  if (ret == NULL)
    return NULL;
  if (!_bfd_elf_link_hash_table_init (ret, abfd, {n}_link_hash_newfunc, sizeof (struct {n}_link_hash_entry)))
    {{
      free (ret);
      return NULL;
    }}
  return &ret->root;
}}

static bool
{n}_ensure_got (bfd *abfd, struct bfd_link_info *info)
{{
  struct elf_link_hash_table *htab = elf_hash_table (info);
  if (htab->dynobj == NULL)
    htab->dynobj = abfd;
  return htab->sgot != NULL || _bfd_elf_create_got_section (htab->dynobj, info);
}}

static bool
{n}_check_relocs (bfd *abfd, struct bfd_link_info *info, asection *sec, const Elf_Internal_Rela *relocs)
{{
  struct elf_link_hash_table *htab = elf_hash_table (info);
  Elf_Internal_Shdr *symtab_hdr = &elf_tdata (abfd)->symtab_hdr;
  struct elf_link_hash_entry **sym_hashes = elf_sym_hashes (abfd);
  const Elf_Internal_Rela *rel;

  if (bfd_link_relocatable (info))
    return true;
  info->flags |= DF_BIND_NOW;          /* no lazy binding: the loader fills every GOT slot at load time */
  info->flags_1 |= DF_1_NOW;
  for (rel = relocs; rel < relocs + sec->reloc_count; rel++)
    {{
      unsigned long r_symndx = ELF64_R_SYM (rel->r_info);
      unsigned int r_type = ELF64_R_TYPE (rel->r_info);
      struct elf_link_hash_entry *h = NULL;

      if (r_symndx >= symtab_hdr->sh_info)
        {{
          h = sym_hashes[r_symndx - symtab_hdr->sh_info];
          while (h->root.type == bfd_link_hash_indirect || h->root.type == bfd_link_hash_warning)
            h = (struct elf_link_hash_entry *) h->root.u.i.link;
        }}
      switch (r_type)
        {{
        case R_{M}_GOT_PCHI22:
        case R_{M}_TLS_IE_PCHI22:
          if (!{n}_ensure_got (abfd, info))
            return false;
          if (r_type == R_{M}_TLS_IE_PCHI22)
            info->flags |= DF_STATIC_TLS;
          if (h != NULL)
            {{
              h->got.refcount++;
              if (r_type == R_{M}_TLS_IE_PCHI22)
                {n}_hash_entry (h)->tls_ie = 1;
            }}
          else
            {{
              /* local symbols: [0, n) GOT reference counts, [n, 2n) 1 when the slot is a TLS offset */
              bfd_signed_vma *lgot = elf_local_got_refcounts (abfd);
              if (lgot == NULL)
                {{
                  lgot = bfd_zalloc (abfd, 2 * symtab_hdr->sh_info * sizeof (bfd_signed_vma));
                  if (lgot == NULL)
                    return false;
                  elf_local_got_refcounts (abfd) = lgot;
                }}
              lgot[r_symndx]++;
              if (r_type == R_{M}_TLS_IE_PCHI22)
                lgot[symtab_hdr->sh_info + r_symndx] = 1;
            }}
          break;
        case R_{M}_JUMP22:
          if (h != NULL)
            {{
              h->needs_plt = 1;
              h->plt.refcount++;
            }}
          break;
        case R_{M}_64:
          if (bfd_link_pic (info) && (sec->flags & SEC_ALLOC))
            {{
              if (!{n}_ensure_got (abfd, info))
                return false;
              htab->srelgot->size += RELA_SIZE;   /* a RELATIVE or 64 relocation at load time */
            }}
          if (h != NULL)
            h->non_got_ref = 1;
          break;
        default:
          break;
        }}
    }}
  return true;
}}

static bool
{n}_adjust_dynamic_symbol (struct bfd_link_info *info, struct elf_link_hash_entry *h)
{{
  if (h->type == STT_FUNC || h->needs_plt)
    {{
      if (h->plt.refcount <= 0 || SYMBOL_CALLS_LOCAL (info, h)
          || (ELF_ST_VISIBILITY (h->other) != STV_DEFAULT && h->root.type == bfd_link_hash_undefweak))
        {{
          h->plt.offset = (bfd_vma) -1;
          h->needs_plt = 0;
        }}
      return true;
    }}
  h->plt.offset = (bfd_vma) -1;
  if (h->is_weakalias)
    {{
      struct elf_link_hash_entry *def = weakdef (h);
      h->root.u.def.section = def->root.u.def.section;
      h->root.u.def.value = def->root.u.def.value;
    }}
  return true;   /* no copy relocations: executables are PIE or static */
}}

static bool
{n}_allocate (struct elf_link_hash_entry *h, void *inf)
{{
  struct bfd_link_info *info = (struct bfd_link_info *) inf;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bool dyn = htab->dynamic_sections_created;

  if (h->root.type == bfd_link_hash_indirect)
    return true;
  if (dyn && h->plt.refcount > 0 && h->needs_plt)
    {{
      if (h->dynindx == -1 && !h->forced_local && h->root.type == bfd_link_hash_undefweak
          && !bfd_elf_link_record_dynamic_symbol (info, h))
        return false;
      if (WILL_CALL_FINISH_DYNAMIC_SYMBOL (1, bfd_link_pic (info), h) && !SYMBOL_CALLS_LOCAL (info, h))
        {{
          h->plt.offset = htab->splt->size;
          htab->splt->size += PLT_ENTRY_SIZE;
          if (h->got.refcount <= 0)
            h->got.refcount = 1;              /* the PLT entry jumps through a GOT slot */
        }}
      else
        {{
          h->plt.offset = (bfd_vma) -1;
          h->needs_plt = 0;
        }}
    }}
  else
    {{
      h->plt.offset = (bfd_vma) -1;
      h->needs_plt = 0;
    }}
  if (h->got.refcount > 0 && htab->sgot != NULL)
    {{
      bool local;
      if (dyn && h->dynindx == -1 && !h->forced_local && h->root.type == bfd_link_hash_undefweak
          && !bfd_elf_link_record_dynamic_symbol (info, h))
        return false;
      h->got.offset = htab->sgot->size;
      htab->sgot->size += 8;
      local = h->dynindx == -1 || SYMBOL_REFERENCES_LOCAL (info, h);
      if (h->plt.offset != (bfd_vma) -1 && !local)
        htab->srelplt->size += RELA_SIZE;                     /* JUMP_SLOT */
      else if (!local || bfd_link_pic (info))
        htab->srelgot->size += RELA_SIZE;                     /* GLOB_DAT, RELATIVE or TPREL64 */
    }}
  else
    h->got.offset = (bfd_vma) -1;
  return true;
}}

static bool
{n}_late_size_sections (struct bfd_link_info *info)
{{
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bfd *dynobj = htab->dynobj, *ibfd;
  asection *s;

  if (dynobj == NULL)
    return true;
  if (htab->dynamic_sections_created && bfd_link_executable (info) && !info->nointerp)
    {{
      s = bfd_get_linker_section (dynobj, ".interp");
      if (s != NULL)
        {{
          s->size = sizeof ELF_DYNAMIC_INTERPRETER;
          s->contents = (unsigned char *) ELF_DYNAMIC_INTERPRETER;
        }}
    }}
  for (ibfd = info->input_bfds; ibfd != NULL; ibfd = ibfd->link.next)
    {{
      bfd_signed_vma *lgot;
      bfd_size_type i, nloc;
      if (bfd_get_flavour (ibfd) != bfd_target_elf_flavour || (lgot = elf_local_got_refcounts (ibfd)) == NULL)
        continue;
      nloc = elf_tdata (ibfd)->symtab_hdr.sh_info;
      for (i = 0; i < nloc; i++)
        if (lgot[i] > 0)
          {{
            lgot[i] = htab->sgot->size;
            htab->sgot->size += 8;
            if (bfd_link_pic (info))
              htab->srelgot->size += RELA_SIZE;               /* RELATIVE or TPREL64 */
          }}
        else
          lgot[i] = -1;
    }}
  elf_link_hash_traverse (htab, {n}_allocate, info);
  for (s = dynobj->sections; s != NULL; s = s->next)
    {{
      if (!(s->flags & SEC_LINKER_CREATED))
        continue;
      if (s == htab->splt || s == htab->sgot || s == htab->srelgot || s == htab->srelplt)
        {{
          if (s->size == 0)
            {{
              s->flags |= SEC_EXCLUDE;
              continue;
            }}
          s->contents = bfd_zalloc (dynobj, s->size);
          if (s->contents == NULL)
            return false;
        }}
    }}
  return _bfd_elf_add_dynamic_tags (info, true);
}}

static void
{n}_append_rela (bfd *abfd, asection *s, Elf_Internal_Rela *r)
{{
  bfd_byte *loc = s->contents + s->reloc_count++ * RELA_SIZE;
  BFD_ASSERT (loc + RELA_SIZE <= s->contents + s->size);
  bfd_elf64_swap_reloca_out (abfd, r, loc);
}}

/* place a 22-bit field (whole value, high part or signed low part of a hi/lo pair) in the li word at loc */
static bool
{n}_put22 (bfd *abfd, bfd_byte *loc, bfd_signed_vma v, int part)
{{
  bfd_signed_vma lo = ((v & 0x3fffff) ^ 0x200000) - 0x200000;
  bfd_signed_vma f = part == 2 ? lo : part == 1 ? (v - lo) >> 22 : v;
  uint32_t w = bfd_get_32 (abfd, loc);
  bfd_put_32 (abfd, (w & ~0x3fffffu) | ((uint32_t) f & 0x3fffffu), loc);
  return f >= -(1L << 21) && f < (1L << 21);
}}

static bfd_vma
{n}_tls_base (struct bfd_link_info *info)
{{
  asection *tls = elf_hash_table (info)->tls_sec;
  return tls != NULL ? tls->vma : 0;
}}

static int
{n}_relocate_section (struct bfd_link_info *info, bfd *input_bfd, asection *input_section,
                      bfd_byte *contents, Elf_Internal_Rela *relocs, Elf_Internal_Sym *local_syms, asection **local_sections)
{{
  bfd *output_bfd = info->output_bfd;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  Elf_Internal_Shdr *symtab_hdr = &elf_tdata (input_bfd)->symtab_hdr;
  struct elf_link_hash_entry **sym_hashes = elf_sym_hashes (input_bfd);
  bfd_signed_vma *lgot = elf_local_got_refcounts (input_bfd);
  Elf_Internal_Rela *rel, *relend = relocs + input_section->reloc_count;

  for (rel = relocs; rel < relend; rel++)
    {{
      unsigned int r_type = ELF64_R_TYPE (rel->r_info);
      unsigned long r_symndx = ELF64_R_SYM (rel->r_info);
      reloc_howto_type *howto;
      struct elf_link_hash_entry *h = NULL;
      Elf_Internal_Sym *sym = NULL;
      asection *sec = NULL;
      bfd_vma relocation, P, gaddr, *goff;
      bfd_signed_vma A = rel->r_addend;
      bool unresolved_reloc = false, warned = false, ignored = false, ok = true;
      bfd_byte *loc = contents + rel->r_offset;
      const char *name;

      if (r_type >= R_{M}_max)
        {{
          bfd_set_error (bfd_error_bad_value);
          return false;
        }}
      howto = &{n}_howto[r_type];
      if (r_symndx < symtab_hdr->sh_info)
        {{
          sym = local_syms + r_symndx;
          sec = local_sections[r_symndx];
          relocation = _bfd_elf_rela_local_sym (output_bfd, sym, &sec, rel);
          name = bfd_elf_string_from_elf_section (input_bfd, symtab_hdr->sh_link, sym->st_name);
        }}
      else
        {{
          RELOC_FOR_GLOBAL_SYMBOL (info, input_bfd, input_section, rel, r_symndx, symtab_hdr, sym_hashes,
                                   h, sec, relocation, unresolved_reloc, warned, ignored);
          name = h->root.root.string;
        }}
      if (sec != NULL && discarded_section (sec))
        RELOC_AGAINST_DISCARDED_SECTION (info, input_bfd, input_section, rel, 1, relend, R_{M}_NONE, howto, 0, contents);
      if (bfd_link_relocatable (info))
        continue;
      P = input_section->output_section->vma + input_section->output_offset + rel->r_offset;
      switch (r_type)
        {{
        case R_{M}_NONE:
          break;
        case R_{M}_BRANCH18:
        case R_{M}_JUMP22:
          {{
            bfd_vma S = relocation;
            int width = r_type == R_{M}_BRANCH18 ? 18 : 22;
            bfd_signed_vma words;
            uint32_t w;
            if (h != NULL && h->plt.offset != (bfd_vma) -1)
              S = htab->splt->output_section->vma + htab->splt->output_offset + h->plt.offset;
            words = ((bfd_signed_vma) (S + A - P)) / 4;
            ok = ((S + A - P) & 3) == 0 && words >= -(1L << (width - 1)) && words < (1L << (width - 1));
            w = bfd_get_32 (input_bfd, loc);
            bfd_put_32 (input_bfd, (w & ~((1u << width) - 1)) | ((uint32_t) words & ((1u << width) - 1)), loc);
            break;
          }}
        case R_{M}_32:
          bfd_put_32 (input_bfd, relocation + A, loc);
          break;
        case R_{M}_64:
          if (bfd_link_pic (info) && (input_section->flags & SEC_ALLOC))
            {{
              Elf_Internal_Rela out;
              out.r_offset = _bfd_elf_section_offset (output_bfd, info, input_section, rel->r_offset);
              if (out.r_offset < (bfd_vma) -2)
                {{
                  out.r_offset += input_section->output_section->vma + input_section->output_offset;
                  if (h != NULL && h->dynindx != -1 && !SYMBOL_REFERENCES_LOCAL (info, h))
                    {{
                      out.r_info = ELF64_R_INFO (h->dynindx, R_{M}_64);
                      out.r_addend = A;
                    }}
                  else
                    {{
                      out.r_info = ELF64_R_INFO (0, R_{M}_RELATIVE);
                      out.r_addend = relocation + A;
                    }}
                  {n}_append_rela (output_bfd, htab->srelgot, &out);
                }}
            }}
          bfd_put_64 (input_bfd, relocation + A, loc);
          break;
        case R_{M}_LI22:
        case R_{M}_HI22:
        case R_{M}_LO22:
          if (bfd_link_pic (info) && (input_section->flags & SEC_ALLOC))
            {{
              _bfd_error_handler (_("%pB: absolute address of `%s' in position-independent output; recompile with -fPIC"),
                                  input_bfd, name);
              bfd_set_error (bfd_error_bad_value);
              return false;
            }}
          ok = {n}_put22 (input_bfd, loc, relocation + A, r_type == R_{M}_HI22 ? 1 : r_type == R_{M}_LO22 ? 2 : 0);
          break;
        case R_{M}_TPREL_HI22:
        case R_{M}_TPREL_LO22:
          if (bfd_link_dll (info))
            {{
              _bfd_error_handler (_("%pB: local-exec TLS access to `%s' in a shared object; recompile with -fPIC"), input_bfd, name);
              bfd_set_error (bfd_error_bad_value);
              return false;
            }}
          ok = {n}_put22 (input_bfd, loc, relocation + A - {n}_tls_base (info), r_type == R_{M}_TPREL_HI22 ? 1 : 2);
          break;
        case R_{M}_PCREL_HI22:
        case R_{M}_PCREL_LO22:
          ok = {n}_put22 (input_bfd, loc, relocation + A - (P + (r_type == R_{M}_PCREL_HI22 ? 24 : 12)),
                          r_type == R_{M}_PCREL_HI22 ? 1 : 2);
          break;
        case R_{M}_GOT_PCHI22:
        case R_{M}_GOT_PCLO22:
        case R_{M}_TLS_IE_PCHI22:
        case R_{M}_TLS_IE_PCLO22:
          {{
            bool tls = r_type == R_{M}_TLS_IE_PCHI22 || r_type == R_{M}_TLS_IE_PCLO22;
            bool hi = r_type == R_{M}_GOT_PCHI22 || r_type == R_{M}_TLS_IE_PCHI22;
            goff = h != NULL ? &h->got.offset : (bfd_vma *) &lgot[r_symndx];
            BFD_ASSERT (*goff != (bfd_vma) -1);
            gaddr = htab->sgot->output_section->vma + htab->sgot->output_offset + (*goff & ~(bfd_vma) 1);
            /* the slot's value: written here for local symbols and for static links; finish_dynamic_symbol does the rest */
            if (!(*goff & 1) && (h == NULL || !htab->dynamic_sections_created))
              {{
                bfd_vma value = tls ? relocation + A - {n}_tls_base (info) : relocation + A;
                bfd_put_64 (output_bfd, value, htab->sgot->contents + (*goff & ~(bfd_vma) 1));
                if (bfd_link_pic (info))
                  {{
                    Elf_Internal_Rela out;
                    out.r_offset = gaddr;
                    out.r_info = ELF64_R_INFO (0, tls ? R_{M}_TPREL64 : R_{M}_RELATIVE);
                    out.r_addend = value;
                    {n}_append_rela (output_bfd, htab->srelgot, &out);
                  }}
                *goff |= 1;
              }}
            ok = {n}_put22 (input_bfd, loc, gaddr - (P + (hi ? 24 : 12)), hi ? 1 : 2);
            break;
          }}
        default:
          _bfd_error_handler (_("%pB: unsupported relocation %u against `%s'"), input_bfd, r_type, name);
          bfd_set_error (bfd_error_bad_value);
          return false;
        }}
      if (!ok)
        (*info->callbacks->reloc_overflow) (info, (h ? &h->root : NULL), name, howto->name, 0, input_bfd, input_section, rel->r_offset);
    }}
  return true;
}}

static bool
{n}_finish_dynamic_symbol (struct bfd_link_info *info, struct elf_link_hash_entry *h, Elf_Internal_Sym *sym)
{{
  bfd *output_bfd = info->output_bfd;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bool local = h->dynindx == -1 || SYMBOL_REFERENCES_LOCAL (info, h);
  bfd_vma value = 0;

  if (h->root.type == bfd_link_hash_defined || h->root.type == bfd_link_hash_defweak)
    value = h->root.u.def.value + h->root.u.def.section->output_section->vma + h->root.u.def.section->output_offset;
  if (h->got.offset != (bfd_vma) -1 && !(h->got.offset & 1))
    {{
      bfd_vma off = h->got.offset & ~(bfd_vma) 1;
      Elf_Internal_Rela r;
      r.r_offset = htab->sgot->output_section->vma + htab->sgot->output_offset + off;
      if ({n}_hash_entry (h)->tls_ie)
        {{
          bfd_vma tp = value - {n}_tls_base (info);
          bfd_put_64 (output_bfd, local ? tp : 0, htab->sgot->contents + off);
          if (bfd_link_pic (info) || !local)
            {{
              r.r_info = ELF64_R_INFO (local ? 0 : h->dynindx, R_{M}_TPREL64);
              r.r_addend = local ? tp : 0;
              {n}_append_rela (output_bfd, htab->srelgot, &r);
            }}
        }}
      else if (!local)
        {{
          bfd_put_64 (output_bfd, 0, htab->sgot->contents + off);
          r.r_info = ELF64_R_INFO (h->dynindx, h->plt.offset != (bfd_vma) -1 ? R_{M}_JUMP_SLOT : R_{M}_GLOB_DAT);
          r.r_addend = 0;
          {n}_append_rela (output_bfd, h->plt.offset != (bfd_vma) -1 ? htab->srelplt : htab->srelgot, &r);
        }}
      else
        {{
          bfd_put_64 (output_bfd, value, htab->sgot->contents + off);
          if (bfd_link_pic (info))
            {{
              r.r_info = ELF64_R_INFO (0, R_{M}_RELATIVE);
              r.r_addend = value;
              {n}_append_rela (output_bfd, htab->srelgot, &r);
            }}
        }}
      h->got.offset |= 1;
    }}
  if (h->plt.offset != (bfd_vma) -1)
    {{
      /* li r7,%pchi(slot); li r11,22; shl r7,r7,r11; li r11,%pclo(slot); add r7,r7,r11; jal r11,+1; add r7,r7,r11; ld r7,0(r7); jalr r0,0(r7) */
      bfd_vma P = htab->splt->output_section->vma + htab->splt->output_offset + h->plt.offset;
      bfd_vma slot = htab->sgot->output_section->vma + htab->sgot->output_offset + (h->got.offset & ~(bfd_vma) 1);
      bfd_signed_vma d = slot - (P + 24), lo = ((d & 0x3fffff) ^ 0x200000) - 0x200000, hi = (d - lo) >> 22;
      uint32_t words[9] = {{ ENC_J (OP_LI, 7, hi), ENC_J (OP_LI, 11, 22), ENC_R (OP_SHL, 7, 7, 11), ENC_J (OP_LI, 11, lo),
                             ENC_R (OP_ADD, 7, 7, 11), ENC_J (OP_JAL, 11, 1), ENC_R (OP_ADD, 7, 7, 11), ENC_I (OP_LD, 7, 7, 0),
                             ENC_I (OP_JALR, 0, 7, 0) }};
      int i;
      for (i = 0; i < 9; i++)
        bfd_put_32 (output_bfd, words[i], htab->splt->contents + h->plt.offset + 4 * i);
      if (!h->def_regular)
        sym->st_shndx = SHN_UNDEF;
    }}
  if (h == htab->hdynamic || h == htab->hgot)
    sym->st_shndx = SHN_ABS;
  return true;
}}

static bool
{n}_finish_dynamic_sections (struct bfd_link_info *info, bfd_byte *buf ATTRIBUTE_UNUSED)
{{
  bfd *output_bfd = info->output_bfd;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bfd *dynobj = htab->dynobj;
  asection *sdyn;

  if (dynobj == NULL)
    return true;
  sdyn = bfd_get_linker_section (dynobj, ".dynamic");
  if (htab->dynamic_sections_created && sdyn != NULL)
    {{
      Elf64_External_Dyn *dyncon = (Elf64_External_Dyn *) sdyn->contents;
      Elf64_External_Dyn *dynconend = (Elf64_External_Dyn *) (sdyn->contents + sdyn->size);
      for (; dyncon < dynconend; dyncon++)
        {{
          Elf_Internal_Dyn dyn;
          bfd_elf64_swap_dyn_in (dynobj, dyncon, &dyn);
          switch (dyn.d_tag)
            {{
            case DT_PLTGOT:
              dyn.d_un.d_ptr = htab->sgot->output_section->vma + htab->sgot->output_offset;
              break;
            case DT_JMPREL:
              dyn.d_un.d_ptr = htab->srelplt->output_section->vma + htab->srelplt->output_offset;
              break;
            case DT_PLTRELSZ:
              dyn.d_un.d_val = htab->srelplt->size;
              break;
            default:
              continue;
            }}
          bfd_elf64_swap_dyn_out (output_bfd, &dyn, dyncon);
        }}
    }}
  if (htab->sgot != NULL && htab->sgot->size > 0 && htab->sgot->contents != NULL)
    {{
      /* GOT[0]: the link-time address of _DYNAMIC, read by the dynamic loader (elf_machine_dynamic) */
      bfd_put_64 (output_bfd, sdyn != NULL ? sdyn->output_section->vma + sdyn->output_offset : 0, htab->sgot->contents);
      elf_section_data (htab->sgot->output_section)->this_hdr.sh_entsize = 8;
    }}
  return true;
}}

static enum elf_reloc_type_class
{n}_reloc_type_class (const struct bfd_link_info *info ATTRIBUTE_UNUSED, const asection *rel_sec ATTRIBUTE_UNUSED,
                      const Elf_Internal_Rela *rela)
{{
  switch (ELF64_R_TYPE (rela->r_info))
    {{
    case R_{M}_RELATIVE: return reloc_class_relative;
    case R_{M}_JUMP_SLOT: return reloc_class_plt;
    default: return reloc_class_normal;
    }}
}}

#define elf_backend_can_gc_sections 1
#define elf_backend_plt_readonly 1
#define elf_backend_want_plt_sym 0
#define elf_backend_want_got_plt 0
#define elf_backend_got_header_size 8
#define elf_backend_plt_alignment 2
#define elf_backend_rela_normal 1
#define elf_backend_may_use_rel_p 0
#define elf_backend_may_use_rela_p 1
#define elf_backend_default_use_rela_p 1
#define elf_backend_create_dynamic_sections _bfd_elf_create_dynamic_sections
#define elf_backend_check_relocs {n}_check_relocs
#define elf_backend_adjust_dynamic_symbol {n}_adjust_dynamic_symbol
#define elf_backend_late_size_sections {n}_late_size_sections
#define elf_backend_relocate_section {n}_relocate_section
#define elf_backend_finish_dynamic_symbol {n}_finish_dynamic_symbol
#define elf_backend_finish_dynamic_sections {n}_finish_dynamic_sections
#define elf_backend_reloc_type_class {n}_reloc_type_class
#define elf_backend_omit_section_dynsym _bfd_elf_omit_section_dynsym_all
#define bfd_elf64_bfd_link_hash_table_create {n}_link_hash_table_create
"""


def ld_files(n: str) -> dict:
    """ld emulations: <m>elf (bare machine, ELF32, newlib) and <m>elf64linux (Linux, ELF64, shared objects and PIE).

    Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-020
    Tested by: none yet (phase 5 names one)
    """
    hdr = "# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.\n# SPDX-License-Identifier: GPL-3.0-only\n# Generated by gen/isb/binutils/gen_dynlink.py. Do not edit.\n"
    return {
        f"ld/emulparams/{n}elf.sh": hdr + f"""SCRIPT_NAME=elf
TEMPLATE_NAME=elf
OUTPUT_FORMAT="elf32-{n}"
TEXT_START_ADDR=0x0
MAXPAGESIZE="CONSTANT (MAXPAGESIZE)"
ARCH={n}
MACHINE=
EMBEDDED=yes
GENERATE_SHLIB_SCRIPT=no
""",
        f"ld/emulparams/{n}elf64linux.sh": hdr + f"""SCRIPT_NAME=elf
TEMPLATE_NAME=elf
OUTPUT_FORMAT="elf64-{n}"
ELFSIZE=64
TEXT_START_ADDR=0x10000
MAXPAGESIZE="CONSTANT (MAXPAGESIZE)"
COMMONPAGESIZE="CONSTANT (COMMONPAGESIZE)"
ARCH={n}
MACHINE=
GENERATE_SHLIB_SCRIPT=yes
GENERATE_PIE_SCRIPT=yes
NO_SMALL_DATA=yes
SEPARATE_GOTPLT=0
""",
    }


def ld_insertions(n: str) -> list:
    """(file, anchor regex, line) for ld's configure.tgt and Makefile.am, beside the moxie entries.

    Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-021
    Tested by: none yet (phase 5 names one)
    """
    return [
        ("ld/configure.tgt", r'^case "\$\{targ\}" in', f"{n}-*-linux*)\t\ttarg_emul={n}elf64linux\n\t\t\ttarg_extra_emuls={n}elf\n\t\t\t;;\n{n}-*-*)\t\ttarg_emul={n}elf\n\t\t\t;;"),
        ("ld/Makefile.am", r"^\s*eelf32moxie\.c \\", f"\te{n}elf.c \\"),
        ("ld/Makefile.am", r"^\s*eelf64mmix\.c \\", f"\te{n}elf64linux.c \\"),
    ]


STATIC_ENUMS = ["BRANCH18", "JUMP22", "LI22", "HI22", "LO22", "TPREL_HI22", "TPREL_LO22"] + BFD_STATIC


def bfd_header_insertions(n: str, M: str) -> list:
    """Edits of the generated BFD headers and the remaining build files, so the binutils stage runs unattended
    (no `make headers`): the architecture and relocation enums in bfd-in2.h, the relocation names in libbfd.h (same
    position, so the name table stays aligned), reloc.c, config.bfd and the disassembler switch.

    Traces: MRD INT-03, INT-18, ISB-03, ENC-01 | Design: DES-WM-BINUTILS-022
    Tested by: none yet (phase 5 names one)
    """
    names = STATIC_ENUMS
    return [
        ("bfd/bfd-in2.h", r"^#define bfd_mach_moxie", f"  bfd_arch_{n},     /* The {n} word machine (repsynth).  */"),
        ("bfd/bfd-in2.h", r"^\s*BFD_RELOC_MOXIE_10_PCREL,", "\n".join(f"  BFD_RELOC_{M}_{x}," for x in names)),
        ("bfd/libbfd.h", r'^\s*"BFD_RELOC_MOXIE_10_PCREL",', "\n".join(f'  "BFD_RELOC_{M}_{x}",' for x in names)),
        ("bfd/reloc.c", r"^\s*BFD_RELOC_MOXIE_10_PCREL\s*$", "\n".join(f"ENUMX\n  BFD_RELOC_{M}_{x}" for x in names)),
        ("bfd/config.bfd", r'^# START OF targmatch\.h$',
         f"  {n}-*-linux*)\n    targ_defvec={n}_elf64_le_vec\n    targ_selvecs={n}_elf32_le_vec\n    want64=true\n    ;;\n"
         f"  {n}-*-*)\n    targ_defvec={n}_elf32_le_vec\n    targ_selvecs={n}_elf64_le_vec\n    ;;"),
        ("opcodes/disassemble.c", r"^\s*disassemble = print_insn_moxie;",
         f"      break;\n#endif\n#ifdef ARCH_{n}\n    case bfd_arch_{n}:\n      disassemble = print_insn_{n};"),
    ]


# ---------------------------------------------------------------- design elements of phases 3 and 4 (docs/build/02_DESIGN.md)
def elf_reloc_howto(m: dict, M: str):
    """→ the same elf64-<m>.c

    Errors and invariants: for bwm and twm the assembled bfd/elf64-<m>.c is byte-identical to the carried text of _backend_c_0_3_3
    Why a function of its own: A.2
    Traces: MRD ISB-03, WMS-02 | Design: DES-WM-BINUTILS-103
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    n = m["name"]
    return f"""static void
{n}_append_rela (bfd *abfd, asection *s, Elf_Internal_Rela *r)
{{
  bfd_byte *loc = s->contents + s->reloc_count++ * RELA_SIZE;
  BFD_ASSERT (loc + RELA_SIZE <= s->contents + s->size);
  bfd_elf64_swap_reloca_out (abfd, r, loc);
}}

/* place a 22-bit field (whole value, high part or signed low part of a hi/lo pair) in the li word at loc */
static bool
{n}_put22 (bfd *abfd, bfd_byte *loc, bfd_signed_vma v, int part)
{{
  bfd_signed_vma lo = ((v & 0x3fffff) ^ 0x200000) - 0x200000;
  bfd_signed_vma f = part == 2 ? lo : part == 1 ? (v - lo) >> 22 : v;
  uint32_t w = bfd_get_32 (abfd, loc);
  bfd_put_32 (abfd, (w & ~0x3fffffu) | ((uint32_t) f & 0x3fffffu), loc);
  return f >= -(1L << 21) && f < (1L << 21);
}}

"""


def elf_relocate_section(m: dict, M: str):
    """→ the same elf64-<m>.c

    Errors and invariants: for bwm and twm the assembled bfd/elf64-<m>.c is byte-identical to the carried text of _backend_c_0_3_3
    Why a function of its own: A.2
    Traces: MRD ISB-03, WMS-02 | Design: DES-WM-BINUTILS-103
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    n = m["name"]
    return f"""static int
{n}_relocate_section (struct bfd_link_info *info, bfd *input_bfd, asection *input_section,
                      bfd_byte *contents, Elf_Internal_Rela *relocs, Elf_Internal_Sym *local_syms, asection **local_sections)
{{
  bfd *output_bfd = info->output_bfd;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  Elf_Internal_Shdr *symtab_hdr = &elf_tdata (input_bfd)->symtab_hdr;
  struct elf_link_hash_entry **sym_hashes = elf_sym_hashes (input_bfd);
  bfd_signed_vma *lgot = elf_local_got_refcounts (input_bfd);
  Elf_Internal_Rela *rel, *relend = relocs + input_section->reloc_count;

  for (rel = relocs; rel < relend; rel++)
    {{
      unsigned int r_type = ELF64_R_TYPE (rel->r_info);
      unsigned long r_symndx = ELF64_R_SYM (rel->r_info);
      reloc_howto_type *howto;
      struct elf_link_hash_entry *h = NULL;
      Elf_Internal_Sym *sym = NULL;
      asection *sec = NULL;
      bfd_vma relocation, P, gaddr, *goff;
      bfd_signed_vma A = rel->r_addend;
      bool unresolved_reloc = false, warned = false, ignored = false, ok = true;
      bfd_byte *loc = contents + rel->r_offset;
      const char *name;

      if (r_type >= R_{M}_max)
        {{
          bfd_set_error (bfd_error_bad_value);
          return false;
        }}
      howto = &{n}_howto[r_type];
      if (r_symndx < symtab_hdr->sh_info)
        {{
          sym = local_syms + r_symndx;
          sec = local_sections[r_symndx];
          relocation = _bfd_elf_rela_local_sym (output_bfd, sym, &sec, rel);
          name = bfd_elf_string_from_elf_section (input_bfd, symtab_hdr->sh_link, sym->st_name);
        }}
      else
        {{
          RELOC_FOR_GLOBAL_SYMBOL (info, input_bfd, input_section, rel, r_symndx, symtab_hdr, sym_hashes,
                                   h, sec, relocation, unresolved_reloc, warned, ignored);
          name = h->root.root.string;
        }}
      if (sec != NULL && discarded_section (sec))
        RELOC_AGAINST_DISCARDED_SECTION (info, input_bfd, input_section, rel, 1, relend, R_{M}_NONE, howto, 0, contents);
      if (bfd_link_relocatable (info))
        continue;
      P = input_section->output_section->vma + input_section->output_offset + rel->r_offset;
      switch (r_type)
        {{
        case R_{M}_NONE:
          break;
        case R_{M}_BRANCH18:
        case R_{M}_JUMP22:
          {{
            bfd_vma S = relocation;
            int width = r_type == R_{M}_BRANCH18 ? 18 : 22;
            bfd_signed_vma words;
            uint32_t w;
            if (h != NULL && h->plt.offset != (bfd_vma) -1)
              S = htab->splt->output_section->vma + htab->splt->output_offset + h->plt.offset;
            words = ((bfd_signed_vma) (S + A - P)) / 4;
            ok = ((S + A - P) & 3) == 0 && words >= -(1L << (width - 1)) && words < (1L << (width - 1));
            w = bfd_get_32 (input_bfd, loc);
            bfd_put_32 (input_bfd, (w & ~((1u << width) - 1)) | ((uint32_t) words & ((1u << width) - 1)), loc);
            break;
          }}
        case R_{M}_32:
          bfd_put_32 (input_bfd, relocation + A, loc);
          break;
        case R_{M}_64:
          if (bfd_link_pic (info) && (input_section->flags & SEC_ALLOC))
            {{
              Elf_Internal_Rela out;
              out.r_offset = _bfd_elf_section_offset (output_bfd, info, input_section, rel->r_offset);
              if (out.r_offset < (bfd_vma) -2)
                {{
                  out.r_offset += input_section->output_section->vma + input_section->output_offset;
                  if (h != NULL && h->dynindx != -1 && !SYMBOL_REFERENCES_LOCAL (info, h))
                    {{
                      out.r_info = ELF64_R_INFO (h->dynindx, R_{M}_64);
                      out.r_addend = A;
                    }}
                  else
                    {{
                      out.r_info = ELF64_R_INFO (0, R_{M}_RELATIVE);
                      out.r_addend = relocation + A;
                    }}
                  {n}_append_rela (output_bfd, htab->srelgot, &out);
                }}
            }}
          bfd_put_64 (input_bfd, relocation + A, loc);
          break;
        case R_{M}_LI22:
        case R_{M}_HI22:
        case R_{M}_LO22:
          if (bfd_link_pic (info) && (input_section->flags & SEC_ALLOC))
            {{
              _bfd_error_handler (_("%pB: absolute address of `%s' in position-independent output; recompile with -fPIC"),
                                  input_bfd, name);
              bfd_set_error (bfd_error_bad_value);
              return false;
            }}
          ok = {n}_put22 (input_bfd, loc, relocation + A, r_type == R_{M}_HI22 ? 1 : r_type == R_{M}_LO22 ? 2 : 0);
          break;
        case R_{M}_TPREL_HI22:
        case R_{M}_TPREL_LO22:
          if (bfd_link_dll (info))
            {{
              _bfd_error_handler (_("%pB: local-exec TLS access to `%s' in a shared object; recompile with -fPIC"), input_bfd, name);
              bfd_set_error (bfd_error_bad_value);
              return false;
            }}
          ok = {n}_put22 (input_bfd, loc, relocation + A - {n}_tls_base (info), r_type == R_{M}_TPREL_HI22 ? 1 : 2);
          break;
        case R_{M}_PCREL_HI22:
        case R_{M}_PCREL_LO22:
          ok = {n}_put22 (input_bfd, loc, relocation + A - (P + (r_type == R_{M}_PCREL_HI22 ? 24 : 12)),
                          r_type == R_{M}_PCREL_HI22 ? 1 : 2);
          break;
        case R_{M}_GOT_PCHI22:
        case R_{M}_GOT_PCLO22:
        case R_{M}_TLS_IE_PCHI22:
        case R_{M}_TLS_IE_PCLO22:
          {{
            bool tls = r_type == R_{M}_TLS_IE_PCHI22 || r_type == R_{M}_TLS_IE_PCLO22;
            bool hi = r_type == R_{M}_GOT_PCHI22 || r_type == R_{M}_TLS_IE_PCHI22;
            goff = h != NULL ? &h->got.offset : (bfd_vma *) &lgot[r_symndx];
            BFD_ASSERT (*goff != (bfd_vma) -1);
            gaddr = htab->sgot->output_section->vma + htab->sgot->output_offset + (*goff & ~(bfd_vma) 1);
            /* the slot's value: written here for local symbols and for static links; finish_dynamic_symbol does the rest */
            if (!(*goff & 1) && (h == NULL || !htab->dynamic_sections_created))
              {{
                bfd_vma value = tls ? relocation + A - {n}_tls_base (info) : relocation + A;
                bfd_put_64 (output_bfd, value, htab->sgot->contents + (*goff & ~(bfd_vma) 1));
                if (bfd_link_pic (info))
                  {{
                    Elf_Internal_Rela out;
                    out.r_offset = gaddr;
                    out.r_info = ELF64_R_INFO (0, tls ? R_{M}_TPREL64 : R_{M}_RELATIVE);
                    out.r_addend = value;
                    {n}_append_rela (output_bfd, htab->srelgot, &out);
                  }}
                *goff |= 1;
              }}
            ok = {n}_put22 (input_bfd, loc, gaddr - (P + (hi ? 24 : 12)), hi ? 1 : 2);
            break;
          }}
        default:
          _bfd_error_handler (_("%pB: unsupported relocation %u against `%s'"), input_bfd, r_type, name);
          bfd_set_error (bfd_error_bad_value);
          return false;
        }}
      if (!ok)
        (*info->callbacks->reloc_overflow) (info, (h ? &h->root : NULL), name, howto->name, 0, input_bfd, input_section, rel->r_offset);
    }}
  return true;
}}

"""


def elf_dynamic_sections(m: dict, M: str):
    """→ the same elf64-<m>.c

    Errors and invariants: for bwm and twm the assembled bfd/elf64-<m>.c is byte-identical to the carried text of _backend_c_0_3_3
    Why a function of its own: A.2
    Traces: MRD ISB-03, WMS-02 | Design: DES-WM-BINUTILS-103
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    n = m["name"]
    ops = {k: _op(m, k) for k in ("li", "shl", "add", "jal", "ld", "jalr")}
    return f"""
/* ---------------------------------------------------------------- dynamic linking (gen/isb/binutils/gen_dynlink.py) */
#define ELF_DYNAMIC_INTERPRETER "/lib/ld-linux-{n}.so.1"
#define PLT_ENTRY_SIZE {PLT_ENTRY_SIZE}
#define RELA_SIZE sizeof (Elf64_External_Rela)
#define ENC_J(op, rd, imm) ({n}_codec_word_J ((op), (rd), (imm)))
#define ENC_R(op, rd, ra, rb) ({n}_codec_word_R ((op), (rd), (ra), (rb)))
#define ENC_I(op, rd, ra, imm) ({n}_codec_word_I ((op), (rd), (ra), (imm)))
#define OP_LI {ops['li']}
#define OP_SHL {ops['shl']}
#define OP_ADD {ops['add']}
#define OP_JAL {ops['jal']}
#define OP_LD {ops['ld']}
#define OP_JALR {ops['jalr']}

struct {n}_link_hash_entry
{{
  struct elf_link_hash_entry elf;
  unsigned char tls_ie;          /* the GOT slot holds a thread-pointer offset */
}};
#define {n}_hash_entry(h) ((struct {n}_link_hash_entry *) (h))

static struct bfd_hash_entry *
{n}_link_hash_newfunc (struct bfd_hash_entry *entry, struct bfd_hash_table *table, const char *string)
{{
  if (entry == NULL)
    {{
      entry = bfd_hash_allocate (table, sizeof (struct {n}_link_hash_entry));
      if (entry == NULL)
        return NULL;
    }}
  entry = _bfd_elf_link_hash_newfunc (entry, table, string);
  if (entry != NULL)
    {n}_hash_entry (entry)->tls_ie = 0;
  return entry;
}}

static struct bfd_link_hash_table *
{n}_link_hash_table_create (bfd *abfd)
{{
  struct elf_link_hash_table *ret = bfd_zmalloc (sizeof (*ret));
  if (ret == NULL)
    return NULL;
  if (!_bfd_elf_link_hash_table_init (ret, abfd, {n}_link_hash_newfunc, sizeof (struct {n}_link_hash_entry)))
    {{
      free (ret);
      return NULL;
    }}
  return &ret->root;
}}

static bool
{n}_ensure_got (bfd *abfd, struct bfd_link_info *info)
{{
  struct elf_link_hash_table *htab = elf_hash_table (info);
  if (htab->dynobj == NULL)
    htab->dynobj = abfd;
  return htab->sgot != NULL || _bfd_elf_create_got_section (htab->dynobj, info);
}}

"""


def elf_plt_got(m: dict, M: str):
    """→ the same elf64-<m>.c

    Errors and invariants: for bwm and twm the assembled bfd/elf64-<m>.c is byte-identical to the carried text of _backend_c_0_3_3
    Why a function of its own: A.2
    Traces: MRD ISB-03, WMS-02 | Design: DES-WM-BINUTILS-103
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    n = m["name"]
    return f"""static bool
{n}_check_relocs (bfd *abfd, struct bfd_link_info *info, asection *sec, const Elf_Internal_Rela *relocs)
{{
  struct elf_link_hash_table *htab = elf_hash_table (info);
  Elf_Internal_Shdr *symtab_hdr = &elf_tdata (abfd)->symtab_hdr;
  struct elf_link_hash_entry **sym_hashes = elf_sym_hashes (abfd);
  const Elf_Internal_Rela *rel;

  if (bfd_link_relocatable (info))
    return true;
  info->flags |= DF_BIND_NOW;          /* no lazy binding: the loader fills every GOT slot at load time */
  info->flags_1 |= DF_1_NOW;
  for (rel = relocs; rel < relocs + sec->reloc_count; rel++)
    {{
      unsigned long r_symndx = ELF64_R_SYM (rel->r_info);
      unsigned int r_type = ELF64_R_TYPE (rel->r_info);
      struct elf_link_hash_entry *h = NULL;

      if (r_symndx >= symtab_hdr->sh_info)
        {{
          h = sym_hashes[r_symndx - symtab_hdr->sh_info];
          while (h->root.type == bfd_link_hash_indirect || h->root.type == bfd_link_hash_warning)
            h = (struct elf_link_hash_entry *) h->root.u.i.link;
        }}
      switch (r_type)
        {{
        case R_{M}_GOT_PCHI22:
        case R_{M}_TLS_IE_PCHI22:
          if (!{n}_ensure_got (abfd, info))
            return false;
          if (r_type == R_{M}_TLS_IE_PCHI22)
            info->flags |= DF_STATIC_TLS;
          if (h != NULL)
            {{
              h->got.refcount++;
              if (r_type == R_{M}_TLS_IE_PCHI22)
                {n}_hash_entry (h)->tls_ie = 1;
            }}
          else
            {{
              /* local symbols: [0, n) GOT reference counts, [n, 2n) 1 when the slot is a TLS offset */
              bfd_signed_vma *lgot = elf_local_got_refcounts (abfd);
              if (lgot == NULL)
                {{
                  lgot = bfd_zalloc (abfd, 2 * symtab_hdr->sh_info * sizeof (bfd_signed_vma));
                  if (lgot == NULL)
                    return false;
                  elf_local_got_refcounts (abfd) = lgot;
                }}
              lgot[r_symndx]++;
              if (r_type == R_{M}_TLS_IE_PCHI22)
                lgot[symtab_hdr->sh_info + r_symndx] = 1;
            }}
          break;
        case R_{M}_JUMP22:
          if (h != NULL)
            {{
              h->needs_plt = 1;
              h->plt.refcount++;
            }}
          break;
        case R_{M}_64:
          if (bfd_link_pic (info) && (sec->flags & SEC_ALLOC))
            {{
              if (!{n}_ensure_got (abfd, info))
                return false;
              htab->srelgot->size += RELA_SIZE;   /* a RELATIVE or 64 relocation at load time */
            }}
          if (h != NULL)
            h->non_got_ref = 1;
          break;
        default:
          break;
        }}
    }}
  return true;
}}

static bool
{n}_adjust_dynamic_symbol (struct bfd_link_info *info, struct elf_link_hash_entry *h)
{{
  if (h->type == STT_FUNC || h->needs_plt)
    {{
      if (h->plt.refcount <= 0 || SYMBOL_CALLS_LOCAL (info, h)
          || (ELF_ST_VISIBILITY (h->other) != STV_DEFAULT && h->root.type == bfd_link_hash_undefweak))
        {{
          h->plt.offset = (bfd_vma) -1;
          h->needs_plt = 0;
        }}
      return true;
    }}
  h->plt.offset = (bfd_vma) -1;
  if (h->is_weakalias)
    {{
      struct elf_link_hash_entry *def = weakdef (h);
      h->root.u.def.section = def->root.u.def.section;
      h->root.u.def.value = def->root.u.def.value;
    }}
  return true;   /* no copy relocations: executables are PIE or static */
}}

static bool
{n}_allocate (struct elf_link_hash_entry *h, void *inf)
{{
  struct bfd_link_info *info = (struct bfd_link_info *) inf;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bool dyn = htab->dynamic_sections_created;

  if (h->root.type == bfd_link_hash_indirect)
    return true;
  if (dyn && h->plt.refcount > 0 && h->needs_plt)
    {{
      if (h->dynindx == -1 && !h->forced_local && h->root.type == bfd_link_hash_undefweak
          && !bfd_elf_link_record_dynamic_symbol (info, h))
        return false;
      if (WILL_CALL_FINISH_DYNAMIC_SYMBOL (1, bfd_link_pic (info), h) && !SYMBOL_CALLS_LOCAL (info, h))
        {{
          h->plt.offset = htab->splt->size;
          htab->splt->size += PLT_ENTRY_SIZE;
          if (h->got.refcount <= 0)
            h->got.refcount = 1;              /* the PLT entry jumps through a GOT slot */
        }}
      else
        {{
          h->plt.offset = (bfd_vma) -1;
          h->needs_plt = 0;
        }}
    }}
  else
    {{
      h->plt.offset = (bfd_vma) -1;
      h->needs_plt = 0;
    }}
  if (h->got.refcount > 0 && htab->sgot != NULL)
    {{
      bool local;
      if (dyn && h->dynindx == -1 && !h->forced_local && h->root.type == bfd_link_hash_undefweak
          && !bfd_elf_link_record_dynamic_symbol (info, h))
        return false;
      h->got.offset = htab->sgot->size;
      htab->sgot->size += 8;
      local = h->dynindx == -1 || SYMBOL_REFERENCES_LOCAL (info, h);
      if (h->plt.offset != (bfd_vma) -1 && !local)
        htab->srelplt->size += RELA_SIZE;                     /* JUMP_SLOT */
      else if (!local || bfd_link_pic (info))
        htab->srelgot->size += RELA_SIZE;                     /* GLOB_DAT, RELATIVE or TPREL64 */
    }}
  else
    h->got.offset = (bfd_vma) -1;
  return true;
}}

static bool
{n}_late_size_sections (struct bfd_link_info *info)
{{
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bfd *dynobj = htab->dynobj, *ibfd;
  asection *s;

  if (dynobj == NULL)
    return true;
  if (htab->dynamic_sections_created && bfd_link_executable (info) && !info->nointerp)
    {{
      s = bfd_get_linker_section (dynobj, ".interp");
      if (s != NULL)
        {{
          s->size = sizeof ELF_DYNAMIC_INTERPRETER;
          s->contents = (unsigned char *) ELF_DYNAMIC_INTERPRETER;
        }}
    }}
  for (ibfd = info->input_bfds; ibfd != NULL; ibfd = ibfd->link.next)
    {{
      bfd_signed_vma *lgot;
      bfd_size_type i, nloc;
      if (bfd_get_flavour (ibfd) != bfd_target_elf_flavour || (lgot = elf_local_got_refcounts (ibfd)) == NULL)
        continue;
      nloc = elf_tdata (ibfd)->symtab_hdr.sh_info;
      for (i = 0; i < nloc; i++)
        if (lgot[i] > 0)
          {{
            lgot[i] = htab->sgot->size;
            htab->sgot->size += 8;
            if (bfd_link_pic (info))
              htab->srelgot->size += RELA_SIZE;               /* RELATIVE or TPREL64 */
          }}
        else
          lgot[i] = -1;
    }}
  elf_link_hash_traverse (htab, {n}_allocate, info);
  for (s = dynobj->sections; s != NULL; s = s->next)
    {{
      if (!(s->flags & SEC_LINKER_CREATED))
        continue;
      if (s == htab->splt || s == htab->sgot || s == htab->srelgot || s == htab->srelplt)
        {{
          if (s->size == 0)
            {{
              s->flags |= SEC_EXCLUDE;
              continue;
            }}
          s->contents = bfd_zalloc (dynobj, s->size);
          if (s->contents == NULL)
            return false;
        }}
    }}
  return _bfd_elf_add_dynamic_tags (info, true);
}}

"""


def elf_tls(m: dict, M: str):
    """→ the same elf64-<m>.c

    Errors and invariants: for bwm and twm the assembled bfd/elf64-<m>.c is byte-identical to the carried text of _backend_c_0_3_3
    Why a function of its own: A.2
    Traces: MRD ISB-03, WMS-02 | Design: DES-WM-BINUTILS-103
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    n = m["name"]
    return f"""static bfd_vma
{n}_tls_base (struct bfd_link_info *info)
{{
  asection *tls = elf_hash_table (info)->tls_sec;
  return tls != NULL ? tls->vma : 0;
}}

"""


def elf_finish_dynamic(m: dict, M: str):
    """→ the same elf64-<m>.c

    Errors and invariants: for bwm and twm the assembled bfd/elf64-<m>.c is byte-identical to the carried text of _backend_c_0_3_3
    Why a function of its own: A.2
    Traces: MRD ISB-03, WMS-02 | Design: DES-WM-BINUTILS-103
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    n = m["name"]
    return f"""static bool
{n}_finish_dynamic_symbol (struct bfd_link_info *info, struct elf_link_hash_entry *h, Elf_Internal_Sym *sym)
{{
  bfd *output_bfd = info->output_bfd;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bool local = h->dynindx == -1 || SYMBOL_REFERENCES_LOCAL (info, h);
  bfd_vma value = 0;

  if (h->root.type == bfd_link_hash_defined || h->root.type == bfd_link_hash_defweak)
    value = h->root.u.def.value + h->root.u.def.section->output_section->vma + h->root.u.def.section->output_offset;
  if (h->got.offset != (bfd_vma) -1 && !(h->got.offset & 1))
    {{
      bfd_vma off = h->got.offset & ~(bfd_vma) 1;
      Elf_Internal_Rela r;
      r.r_offset = htab->sgot->output_section->vma + htab->sgot->output_offset + off;
      if ({n}_hash_entry (h)->tls_ie)
        {{
          bfd_vma tp = value - {n}_tls_base (info);
          bfd_put_64 (output_bfd, local ? tp : 0, htab->sgot->contents + off);
          if (bfd_link_pic (info) || !local)
            {{
              r.r_info = ELF64_R_INFO (local ? 0 : h->dynindx, R_{M}_TPREL64);
              r.r_addend = local ? tp : 0;
              {n}_append_rela (output_bfd, htab->srelgot, &r);
            }}
        }}
      else if (!local)
        {{
          bfd_put_64 (output_bfd, 0, htab->sgot->contents + off);
          r.r_info = ELF64_R_INFO (h->dynindx, h->plt.offset != (bfd_vma) -1 ? R_{M}_JUMP_SLOT : R_{M}_GLOB_DAT);
          r.r_addend = 0;
          {n}_append_rela (output_bfd, h->plt.offset != (bfd_vma) -1 ? htab->srelplt : htab->srelgot, &r);
        }}
      else
        {{
          bfd_put_64 (output_bfd, value, htab->sgot->contents + off);
          if (bfd_link_pic (info))
            {{
              r.r_info = ELF64_R_INFO (0, R_{M}_RELATIVE);
              r.r_addend = value;
              {n}_append_rela (output_bfd, htab->srelgot, &r);
            }}
        }}
      h->got.offset |= 1;
    }}
  if (h->plt.offset != (bfd_vma) -1)
    {{
      /* li r7,%pchi(slot); li r11,22; shl r7,r7,r11; li r11,%pclo(slot); add r7,r7,r11; jal r11,+1; add r7,r7,r11; ld r7,0(r7); jalr r0,0(r7) */
      bfd_vma P = htab->splt->output_section->vma + htab->splt->output_offset + h->plt.offset;
      bfd_vma slot = htab->sgot->output_section->vma + htab->sgot->output_offset + (h->got.offset & ~(bfd_vma) 1);
      bfd_signed_vma d = slot - (P + 24), lo = ((d & 0x3fffff) ^ 0x200000) - 0x200000, hi = (d - lo) >> 22;
      uint32_t words[9] = {{ ENC_J (OP_LI, 7, hi), ENC_J (OP_LI, 11, 22), ENC_R (OP_SHL, 7, 7, 11), ENC_J (OP_LI, 11, lo),
                             ENC_R (OP_ADD, 7, 7, 11), ENC_J (OP_JAL, 11, 1), ENC_R (OP_ADD, 7, 7, 11), ENC_I (OP_LD, 7, 7, 0),
                             ENC_I (OP_JALR, 0, 7, 0) }};
      int i;
      for (i = 0; i < 9; i++)
        bfd_put_32 (output_bfd, words[i], htab->splt->contents + h->plt.offset + 4 * i);
      if (!h->def_regular)
        sym->st_shndx = SHN_UNDEF;
    }}
  if (h == htab->hdynamic || h == htab->hgot)
    sym->st_shndx = SHN_ABS;
  return true;
}}

static bool
{n}_finish_dynamic_sections (struct bfd_link_info *info, bfd_byte *buf ATTRIBUTE_UNUSED)
{{
  bfd *output_bfd = info->output_bfd;
  struct elf_link_hash_table *htab = elf_hash_table (info);
  bfd *dynobj = htab->dynobj;
  asection *sdyn;

  if (dynobj == NULL)
    return true;
  sdyn = bfd_get_linker_section (dynobj, ".dynamic");
  if (htab->dynamic_sections_created && sdyn != NULL)
    {{
      Elf64_External_Dyn *dyncon = (Elf64_External_Dyn *) sdyn->contents;
      Elf64_External_Dyn *dynconend = (Elf64_External_Dyn *) (sdyn->contents + sdyn->size);
      for (; dyncon < dynconend; dyncon++)
        {{
          Elf_Internal_Dyn dyn;
          bfd_elf64_swap_dyn_in (dynobj, dyncon, &dyn);
          switch (dyn.d_tag)
            {{
            case DT_PLTGOT:
              dyn.d_un.d_ptr = htab->sgot->output_section->vma + htab->sgot->output_offset;
              break;
            case DT_JMPREL:
              dyn.d_un.d_ptr = htab->srelplt->output_section->vma + htab->srelplt->output_offset;
              break;
            case DT_PLTRELSZ:
              dyn.d_un.d_val = htab->srelplt->size;
              break;
            default:
              continue;
            }}
          bfd_elf64_swap_dyn_out (output_bfd, &dyn, dyncon);
        }}
    }}
  if (htab->sgot != NULL && htab->sgot->size > 0 && htab->sgot->contents != NULL)
    {{
      /* GOT[0]: the link-time address of _DYNAMIC, read by the dynamic loader (elf_machine_dynamic) */
      bfd_put_64 (output_bfd, sdyn != NULL ? sdyn->output_section->vma + sdyn->output_offset : 0, htab->sgot->contents);
      elf_section_data (htab->sgot->output_section)->this_hdr.sh_entsize = 8;
    }}
  return true;
}}

static enum elf_reloc_type_class
{n}_reloc_type_class (const struct bfd_link_info *info ATTRIBUTE_UNUSED, const asection *rel_sec ATTRIBUTE_UNUSED,
                      const Elf_Internal_Rela *rela)
{{
  switch (ELF64_R_TYPE (rela->r_info))
    {{
    case R_{M}_RELATIVE: return reloc_class_relative;
    case R_{M}_JUMP_SLOT: return reloc_class_plt;
    default: return reloc_class_normal;
    }}
}}

#define elf_backend_can_gc_sections 1
#define elf_backend_plt_readonly 1
#define elf_backend_want_plt_sym 0
#define elf_backend_want_got_plt 0
#define elf_backend_got_header_size 8
#define elf_backend_plt_alignment 2
#define elf_backend_rela_normal 1
#define elf_backend_may_use_rel_p 0
#define elf_backend_may_use_rela_p 1
#define elf_backend_default_use_rela_p 1
#define elf_backend_create_dynamic_sections _bfd_elf_create_dynamic_sections
#define elf_backend_check_relocs {n}_check_relocs
#define elf_backend_adjust_dynamic_symbol {n}_adjust_dynamic_symbol
#define elf_backend_late_size_sections {n}_late_size_sections
#define elf_backend_relocate_section {n}_relocate_section
#define elf_backend_finish_dynamic_symbol {n}_finish_dynamic_symbol
#define elf_backend_finish_dynamic_sections {n}_finish_dynamic_sections
#define elf_backend_reloc_type_class {n}_reloc_type_class
#define elf_backend_omit_section_dynsym _bfd_elf_omit_section_dynsym_all
#define bfd_elf64_bfd_link_hash_table_create {n}_link_hash_table_create
"""


def backend_c(m: dict, M: str) -> str:
    """→ the same elf64-<m>.c

    Errors and invariants: for bwm and twm the assembled bfd/elf64-<m>.c is byte-identical to the carried text of _backend_c_0_3_3
    Why a function of its own: A.2
    Traces: MRD ISB-03, WMS-02 | Design: DES-WM-BINUTILS-103
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    # phase 5: joined in the order of the carried file, so the text is byte-identical for bwm and twm
    return "".join([elf_dynamic_sections(m, M), elf_plt_got(m, M), elf_reloc_howto(m, M), elf_tls(m, M), elf_relocate_section(m, M), elf_finish_dynamic(m, M)])



def main(argv: list[str] | None = None) -> int:
    """Check or report dynamic-linker backend generation for all fixed-width instances.

    Traces: MRD ISB-03, WMS-02, ENC-01 | Design: DES-WM-BINUTILS-103, DES-WM-BINUTILS-107
    Tested by: tests/isb/test_gen_binutils.py::test_backend_split_is_byte_identical
    """
    import argparse
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(root / "gen/isb"))
    import codec
    import isa
    import priv
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("names", nargs="*")
    a = ap.parse_args(argv)
    names = a.names or (sorted(isa.instances(root)) + [x for x in sorted(isa.param_instances(root)) if x not in isa.instances(root)])
    bad = 0
    for n in names:
        m = priv.derive_priv(n)
        try:
            codec.require(m, "gen/isb/binutils/gen_dynlink.py", "WI-BIN-02", insn_bits=(32, 40))
        except codec.UnsupportedEncoding:
            continue
        M = n.upper()
        if backend_c(m, M) != _backend_c_0_3_3(m, M):
            print(f"DIFFERS gen_dynlink:{n}: split backend_c != _backend_c_0_3_3")
            bad = 1
        else:
            print(f"equal gen_dynlink:{n}")
    return bad


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
