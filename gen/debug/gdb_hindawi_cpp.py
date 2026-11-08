# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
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
    return gdb.execute(cmd, to_string=True)


class HInfo(gdb.Command):
    def __init__(self):
        super().__init__("hinfo", gdb.COMMAND_STATUS)

    def invoke(self, arg, from_tty):
        for line in _run(f"info functions {arg}").splitlines():
            print(names.annotate(line))


class HPtype(gdb.Command):
    def __init__(self):
        super().__init__("hptype", gdb.COMMAND_DATA)

    def invoke(self, arg, from_tty):
        print(names.annotate(_run(f"ptype {arg}")), end="")


class HList(gdb.Command):
    def __init__(self):
        super().__init__("hlist", gdb.COMMAND_FILES)

    def invoke(self, arg, from_tty):
        print(names.annotate(_run(f"list {arg}")), end="")


class HPrint(gdb.Command):
    def __init__(self):
        super().__init__("hp", gdb.COMMAND_DATA)

    def invoke(self, arg, from_tty):
        print(names.annotate(_run(f"print {arg}")), end="")


class HStructPrinter:
    def __init__(self, val):
        self.val = val

    def to_string(self):
        return names.annotate(str(self.val.type))

    def children(self):
        for f in self.val.type.fields():
            yield names.annotate(f.name or "?"), self.val[f]


def lookup(val):
    t = val.type.strip_typedefs()
    return HStructPrinter(val) if t.code in (gdb.TYPE_CODE_STRUCT,) else None


HInfo()
HPtype()
HList()
HPrint()
gdb.pretty_printers.append(lookup)
