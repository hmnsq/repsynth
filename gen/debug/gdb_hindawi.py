# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""GDB layer (WP-B1): symbols in the Latin transliteration and the original script, side by side.

Load in GDB:   source gen/debug/gdb_hindawi.py      (with $ROMENAGRI pointing at a Romenagri build)

Commands
  hbt            backtrace; each function shown as  latin [native]
  hlocals        the current frame's arguments and locals as  latin [native] = value
  hname NAME...  the native form of names given on the command line

Corner cases (macros, templates, mangled C++ names) are shown in Latin form only until they are handled one by one."""
import os
import sys

import gdb  # noqa: E402  (provided by GDB)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import translit  # noqa: E402


class HBacktrace(gdb.Command):
    """Backtrace with names in Latin transliteration and the original script.

    Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-007
    Tested by: none yet (phase 5 names one)
    """

    def __init__(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-008
        Tested by: none yet (phase 5 names one)"""
        super().__init__("hbt", gdb.COMMAND_STACK)

    def invoke(self, arg, from_tty):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-009
        Tested by: none yet (phase 5 names one)"""
        f, i, frames = gdb.newest_frame(), 0, []
        while f is not None:
            frames.append(f)
            f = f.older()
        translit.native_batch([fr.name() or "??" for fr in frames])
        for i, fr in enumerate(frames):
            sal = fr.find_sal()
            where = f" at {os.path.basename(sal.symtab.filename)}:{sal.line}" if sal and sal.symtab else ""
            print(f"#{i}  {translit.both(fr.name() or '??')}{where}")


class HLocals(gdb.Command):
    """Arguments and locals of the selected frame, with both name forms.

    Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-010
    Tested by: none yet (phase 5 names one)
    """

    def __init__(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-011
        Tested by: none yet (phase 5 names one)"""
        super().__init__("hlocals", gdb.COMMAND_DATA)

    def invoke(self, arg, from_tty):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-012
        Tested by: none yet (phase 5 names one)"""
        fr = gdb.selected_frame()
        block, seen, rows = fr.block(), set(), []
        while block is not None and not block.is_global:
            for sym in block:
                if (sym.is_argument or sym.is_variable) and sym.name not in seen:
                    seen.add(sym.name)
                    rows.append((sym.name, str(sym.value(fr))))
            if block.function:
                break
            block = block.superblock
        translit.native_batch([n for n, _ in rows])
        for n, v in rows:
            print(f"{translit.both(n)} = {v}")


class HName(gdb.Command):
    """Show the native form of the names given.

    Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-013
    Tested by: none yet (phase 5 names one)
    """

    def __init__(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-014
        Tested by: none yet (phase 5 names one)"""
        super().__init__("hname", gdb.COMMAND_SUPPORT)

    def invoke(self, arg, from_tty):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-015
        Tested by: none yet (phase 5 names one)"""
        names = arg.split()
        for n, v in translit.native_batch(names).items():
            print(f"{n} [{v}]")


HBacktrace()
HLocals()
HName()
