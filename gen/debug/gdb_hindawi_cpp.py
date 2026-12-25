# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""RC6 GDB commands for C++ and types (load after gdb_hindawi.py):

  hinfo REGEX       functions matching REGEX, each demangled and annotated in both forms
  hptype EXPR       the type of EXPR (ptype), member and type names annotated
  hlist [LOCATION]  source lines with identifiers annotated
  hp EXPR           print EXPR with every name in the output annotated
A pretty-printer HStructPrinter shows struct and class fields as 'latin [native] = value'."""
import os
import sys

import gdb  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import names  # noqa: E402


def _run(cmd: str) -> str:
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-016
    Tested by: tests/test_site.py::test_site_works_from_disk"""
    return gdb.execute(cmd, to_string=True)


class HInfo(gdb.Command):
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-017
    Tested by: none yet (phase 5 names one)"""
    def __init__(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-018
        Tested by: none yet (phase 5 names one)"""
        super().__init__("hinfo", gdb.COMMAND_STATUS)

    def invoke(self, arg, from_tty):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-019
        Tested by: none yet (phase 5 names one)"""
        for line in _run(f"info functions {arg}").splitlines():
            print(names.annotate(line))


class HPtype(gdb.Command):
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-020
    Tested by: none yet (phase 5 names one)"""
    def __init__(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-021
        Tested by: none yet (phase 5 names one)"""
        super().__init__("hptype", gdb.COMMAND_DATA)

    def invoke(self, arg, from_tty):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-022
        Tested by: none yet (phase 5 names one)"""
        print(names.annotate(_run(f"ptype {arg}")), end="")


class HList(gdb.Command):
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-023
    Tested by: none yet (phase 5 names one)"""
    def __init__(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-024
        Tested by: none yet (phase 5 names one)"""
        super().__init__("hlist", gdb.COMMAND_FILES)

    def invoke(self, arg, from_tty):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-025
        Tested by: none yet (phase 5 names one)"""
        print(names.annotate(_run(f"list {arg}")), end="")


class HPrint(gdb.Command):
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-026
    Tested by: none yet (phase 5 names one)"""
    def __init__(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-027
        Tested by: none yet (phase 5 names one)"""
        super().__init__("hp", gdb.COMMAND_DATA)

    def invoke(self, arg, from_tty):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-028
        Tested by: none yet (phase 5 names one)"""
        print(names.annotate(_run(f"print {arg}")), end="")


class HStructPrinter:
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-029
    Tested by: none yet (phase 5 names one)"""
    def __init__(self, val):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-030
        Tested by: none yet (phase 5 names one)"""
        self.val = val

    def to_string(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-031
        Tested by: none yet (phase 5 names one)"""
        return names.annotate(str(self.val.type))

    def children(self):
        """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-032
        Tested by: none yet (phase 5 names one)"""
        for f in self.val.type.fields():
            yield names.annotate(f.name or "?"), self.val[f]


def lookup(val):
    """Traces: MRD DBG-01, DBG-02, DBG-03 | Design: DES-DBG-033
    Tested by: none yet (phase 5 names one)"""
    t = val.type.strip_typedefs()
    return HStructPrinter(val) if t.code in (gdb.TYPE_CODE_STRUCT,) else None


HInfo()
HPtype()
HList()
HPrint()
gdb.pretty_printers.append(lookup)
