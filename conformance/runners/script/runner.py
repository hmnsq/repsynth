# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Script conformance (SCR-03, P6.4): APCISR builds per script against HarfBuzz shaping with a Noto font and
against Unicode extended grapheme clusters (ICU). Results are measurements, recorded as status; nothing
here changes a table or the model to make a comparison agree (SCR-04).

Definitions used for the measurements (the reading record P6.1 says why):

APCISR cluster boundary before character k: appending character k to the text leaves the rendering of the
  first k characters unchanged (each of the three rows of the shorter rendering is a prefix of the longer
  one) AND the cursor APCISR returns for character k (acii2cisr(aci, cpos), retval.curpos) differs from the
  cursor of character k-1. The first condition catches signs and half forms that rewrite earlier columns;
  the second catches signs that fill a column APCISR had eliminated as empty.
HarfBuzz cluster boundaries: the distinct cluster values hb-shape reports (cluster level 0).
ICU boundaries: ubrk character iterator (UAX #29 extended grapheme clusters, Unicode 15.1).
Positional class of a mark M on a base B, a set drawn from {Top, Bottom, Left, Right, Overstruck}:
  APCISR: cells that differ between renderings of B and BM, aligned on the base's cursor column: urdha row
    -> Top, nimna row -> Bottom, madhya row left of the base -> Left, right -> Right, at the base -> Overstruck.
  HarfBuzz: ink box of the glyphs BM adds to B's glyphs against the base glyph's ink box, threshold
    t = upem / 10: above top + t -> Top, below bottom - t -> Bottom, left of left - t -> Left, right of
    right + t -> Right; none -> Overstruck; base glyph replaced -> ligature (not comparable).
  UCD: Indic_Positional_Category split at _And_, or the position a canonical combining class names.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from gen.script import icu, refs

POSITIONS = ("Top", "Bottom", "Left", "Right", "Overstruck")
CCC_POS = {202: "Bottom", 214: "Top", 216: "Top", 218: "Bottom", 220: "Bottom", 222: "Bottom", 224: "Left",
           226: "Right", 228: "Top", 230: "Top", 232: "Top", 233: "Bottom", 234: "Top"}


# ---------------------------------------------------------------- encoders (text -> APCISR input bytes)


class Encoder:
    def __init__(self, kind: str, *, uni2acii: Path | None = None, table: dict | None = None):
        self.kind, self.uni2acii, self.table = kind, uni2acii, table or {}

    def encode_many(self, texts: list[str]) -> list[bytes | None]:
        if self.kind == "utf8":
            return [t.encode("utf-8") for t in texts]
        if self.kind == "iscii_map":
            out = []
            for t in texts:
                try:
                    out.append(bytes(0x20 if ch == " " else self.table[ch] for ch in t))
                except KeyError:
                    out.append(None)
            return out
        if self.kind == "uni2acii":
            # the author's converter: UTF-16LE in (as iconv gives it), ACII out; newline passes through
            data = "\n".join(texts).encode("utf-16-le")
            r = subprocess.run([str(self.uni2acii)], input=data, capture_output=True, check=True)
            parts = r.stdout.split(b"\n")
            if len(parts) != len(texts):
                raise RuntimeError(f"uni2acii returned {len(parts)} lines for {len(texts)}")
            return parts
        raise ValueError(self.kind)


# ---------------------------------------------------------------- APCISR through the probe and the filter


class Apcisr:
    def __init__(self, probe: Path, filt: Path, wasm: Path | None, encoder: Encoder, blank: dict, root: Path):
        self.probe, self.filter, self.wasm, self.enc, self.blank, self.root = probe, filt, wasm, encoder, blank, root

    def run_probe(self, lines: list[bytes]) -> list[dict]:
        data = b"\n".join(lines) + b"\n"
        r = subprocess.run([str(self.probe)], input=data, capture_output=True, check=True)
        out, it = [], iter(r.stdout.decode("ascii").splitlines())
        for R in it:
            C = next(it)
            f = R.split()[1:]
            rows = tuple(b"" if x == "-" else bytes.fromhex(x) for x in f)
            out.append({"rows": rows, "cur": [int(x) for x in C.split()[1:]]})
        if len(out) != len(lines):
            raise RuntimeError(f"probe answered {len(out)} of {len(lines)} lines")
        return out

    def filter_outputs(self, lines: list[bytes], work: Path) -> dict:
        """APCISR's own driver (the acii2csr filter) natively and in WebAssembly on the same input."""
        work.mkdir(parents=True, exist_ok=True)
        inp = work / "corpus.in"
        inp.write_bytes(b"\n".join(lines) + b"\n")
        nat = subprocess.run([str(self.filter)], stdin=open(inp, "rb"), capture_output=True)
        res = {"native_exit": nat.returncode, "native_sha256": _sha(nat.stdout), "lines": len(lines)}
        if self.wasm and self.wasm.exists():
            outp = work / "corpus.wasm.out"
            w = subprocess.run(["node", "--no-warnings", str(self.root / "lanes/script/wasm/run_wasi.mjs"), str(self.wasm), str(inp), str(outp)],
                               capture_output=True, text=True)
            wout = outp.read_bytes() if outp.exists() else b""
            res.update(wasm_exit=w.returncode, wasm_sha256=_sha(wout), identical=(w.returncode == 0 and wout == nat.stdout))
        else:
            res.update(wasm_exit=None, identical=None)
        return res


def _sha(b: bytes) -> str:
    import hashlib
    return hashlib.sha256(b).hexdigest()


def _cp_byte_offsets(enc: Encoder, text: str) -> list[int] | None:
    """Byte offset of each character's first byte in the encoded text (1 byte per character for ACII/ISCII)."""
    if enc.kind == "utf8":
        offs, k = [], 0
        for ch in text:
            offs.append(k)
            k += len(ch.encode("utf-8"))
        return offs
    return list(range(len(text)))


def apcisr_boundaries(ap: Apcisr, texts: list[str]) -> list[list[int] | None]:
    prefixes, index = [], []
    for ti, t in enumerate(texts):
        for k in range(1, len(t) + 1):
            prefixes.append(t[:k])
            index.append((ti, k))
    enc = ap.enc.encode_many(prefixes)
    full = ap.enc.encode_many(texts)
    ok_lines = [e for e in enc if e is not None]
    res = ap.run_probe(ok_lines)
    it = iter(res)
    rows_by = {}
    for (ti, k), e in zip(index, enc):
        rows_by[(ti, k)] = next(it)["rows"] if e is not None else None
    fres = ap.run_probe([f for f in full if f is not None])
    fit = iter(fres)
    out = []
    for ti, t in enumerate(texts):
        if full[ti] is None or any(rows_by[(ti, k)] is None for k in range(1, len(t) + 1)):
            out.append(None)
            next(fit) if full[ti] is not None else None
            continue
        cur = next(fit)["cur"]
        offs = _cp_byte_offsets(ap.enc, t)
        b = [0]
        for k in range(1, len(t)):
            a, c = rows_by[(ti, k)], rows_by[(ti, k + 1)]
            appended = all(c[r].startswith(a[r]) for r in range(3))
            moved = cur[offs[k]] != cur[offs[k - 1]]
            if appended and moved:
                b.append(k)
        b.append(len(t))
        out.append(b)
    return out


def apcisr_positions(ap: Apcisr, base: str, marks: list[str]) -> dict:
    texts = [base] + [base + m for m in marks]
    enc = ap.enc.encode_many(texts)
    if enc[0] is None:
        return {m: {"apcisr": None, "note": "base not encodable"} for m in marks}
    res = ap.run_probe([e if e is not None else b"" for e in enc])
    rb = res[0]
    cb = rb["cur"][0] - 1 if rb["cur"] else 0
    out = {}
    for m, e, r in zip(marks, enc[1:], res[1:]):
        if e is None or not r["cur"]:
            out[m] = {"apcisr": None, "note": "not encodable"}
            continue
        cbm = r["cur"][0] - 1
        cells, cls = [], set()
        width = len(r["rows"][1])
        for j in range(width):
            off = j - cbm
            jb = cb + off
            for ri, rn in enumerate(("urdha", "madhya", "nimna")):
                code = r["rows"][ri][j] if j < len(r["rows"][ri]) else None
                old = rb["rows"][ri][jb] if 0 <= jb < len(rb["rows"][ri]) else ap.blank[rn]
                if code != old:
                    cells.append([rn, off, old, code])
                    cls.add("Top" if rn == "urdha" else "Bottom" if rn == "nimna" else "Left" if off < 0 else "Right" if off > 0 else "Overstruck")
        out[m] = {"apcisr": sorted(cls), "cells": cells, "rows_base": [x.hex() for x in rb["rows"]],
                  "rows_with_mark": [x.hex() for x in r["rows"]]}
    return out


# ---------------------------------------------------------------- HarfBuzz through hb-shape


def hb_shape(root: Path, font: dict, texts: list[str], language: str | None, work: Path) -> list[list[dict]]:
    work.mkdir(parents=True, exist_ok=True)
    tf = work / "hb_input.txt"
    tf.write_text("\n".join(texts) + "\n", encoding="utf-8")
    cmd = [refs.hb_tool(root, "hb-shape"), "--output-format=json", "--show-extents", f"--font-file={font['path']}",
           f"--face-index={font['face']}", f"--text-file={tf}"]
    if language:
        cmd.append(f"--language={language}")
    r = subprocess.run(cmd, capture_output=True, text=True, env=refs.tool_env(root))
    if r.returncode != 0:
        raise RuntimeError(f"hb-shape exit {r.returncode}: {r.stderr[-800:]}")
    lines = [l for l in r.stdout.splitlines() if l.strip()]
    if len(lines) != len(texts):
        raise RuntimeError(f"hb-shape returned {len(lines)} lines for {len(texts)} texts")
    return [json.loads(l) for l in lines]


def hb_boundaries(glyphs: list[dict], n: int) -> list[int]:
    return sorted({g["cl"] for g in glyphs} | {0, n})


def _boxes(glyphs):
    x, out = 0, []
    for g in glyphs:
        x0 = x + g["dx"] + g["xb"]
        y1 = g["dy"] + g["yb"]
        out.append((x0, x0 + g["w"], y1 + g["h"], y1))  # (left, right, bottom, top)
        x += g["ax"]
    return out


def hb_position(base_glyphs, bm_glyphs, upem: int) -> dict:
    names_b = [g["g"] for g in base_glyphs]
    pool = list(names_b)
    added, base_idx = [], None
    for i, g in enumerate(bm_glyphs):
        if g["g"] in pool:
            pool.remove(g["g"])
            if base_idx is None:
                base_idx = i
        else:
            added.append(i)
    if base_idx is None or pool:
        return {"hb": None, "note": "ligature: the base glyph is replaced", "glyphs": [g["g"] for g in bm_glyphs]}
    if not added:
        return {"hb": None, "note": "no glyph added for the mark", "glyphs": [g["g"] for g in bm_glyphs]}
    boxes = _boxes(bm_glyphs)
    bl, br, bb, bt = boxes[base_idx]
    ink = [boxes[i] for i in added if boxes[i][1] > boxes[i][0]]
    if not ink:
        return {"hb": None, "note": "the added glyph has no ink", "glyphs": [g["g"] for g in bm_glyphs]}
    ml, mr = min(b[0] for b in ink), max(b[1] for b in ink)
    mb, mt = min(b[2] for b in ink), max(b[3] for b in ink)
    t = upem / 10
    cls = set()
    if mt > bt + t:
        cls.add("Top")
    if mb < bb - t:
        cls.add("Bottom")
    if ml < bl - t:
        cls.add("Left")
    if mr > br + t:
        cls.add("Right")
    if not cls:
        cls.add("Overstruck")
    return {"hb": sorted(cls), "base_box": [bl, br, bb, bt], "mark_box": [ml, mr, mb, mt],
            "glyphs": [g["g"] for g in bm_glyphs]}


def ucd_position(ucd, cp: int):
    v = ucd.inpc.get(cp)
    if v and v != "NA":
        if v == "Visual_Order_Left":
            return ["Left"], v
        return sorted(v.split("_And_")), f"InPC {v}"
    ccc = ucd.ccc.get(cp, 0)
    if ccc in CCC_POS:
        return [CCC_POS[ccc]], f"ccc {ccc}"
    return None, f"no position (InPC absent, ccc {ccc})"


def visual_order(glyphs: list[dict]) -> str:
    """'ltr' if cluster values rise left to right, 'rtl' if they fall, 'mixed' otherwise."""
    cl = [g["cl"] for g in glyphs]
    seq = [c for i, c in enumerate(cl) if i == 0 or c != cl[i - 1]]
    if all(a < b for a, b in zip(seq, seq[1:])):
        return "ltr"
    if all(a > b for a, b in zip(seq, seq[1:])):
        return "rtl"
    return "mixed"


def compare_clusters(texts, ap_b, hb_g, root) -> list[dict]:
    rows = []
    for t, ab, g in zip(texts, ap_b, hb_g):
        ib = icu.grapheme_boundaries(t)
        hb = hb_boundaries(g, len(t))
        rows.append({"text": t, "apcisr": ab, "icu": ib, "hb": hb, "hb_order": visual_order(g),
                     "apcisr_eq_icu": ab == ib if ab is not None else None,
                     "apcisr_eq_hb": ab == hb if ab is not None else None, "hb_eq_icu": hb == ib})
    return rows
