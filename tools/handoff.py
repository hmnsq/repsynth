# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""What this file is: the hand-off to the testers (PRC-06, PRC-07): task texts for the laptop, the notebooks and peer testers,
generated from the test registry (tests/registry.yaml), and the README of a void-run folder.

What goes in it: the readers of the registry and the writers of the task texts. What must not: any running of a test;
the implementer never runs them.

Why one file: three audiences read one registry; generated from it, their commands are copies, never paraphrases.
Architecture: ARC-PRC-HANDOFF. Design: DES-PRC-HANDOFF-101 to DES-PRC-HANDOFF-103.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def tasks(registry: dict, audience: str) -> str:
    """→ the laptop steps, the notebook cells or the peer task text for one audience

    Errors and invariants: the command is copied, never paraphrased
    Why a function of its own: three audiences, one source
    Traces: MRD PRC-06 | Design: DES-PRC-HANDOFF-102
    Tested by: tests/tools/test_handoff.py::test_tasks_copy_commands
    """
    line = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
    ready = [t for t in registry.get("tests", []) if t.get("state") not in ("passed", "skeleton")]
    waiting = [t for t in registry.get("tests", []) if t.get("state") == "skeleton"]
    if audience == "laptop":
        out = ["# Tests to run on the author's laptop", "", line, "", "Copy each command as it is; send back its whole output.", ""]
        for t in ready:
            out += ["## %s (%s)" % (t["id"], t.get("component", "")), "", "Needs: %s" % ", ".join(t.get("requirements", [])),
                    "", "```bash", t["command"], "```", "", "Expected: %s" % t.get("expected", ""), ""]
    elif audience == "notebook":
        out = ["# %s" % t["id"] + "\n!" + t["command"] for t in ready]
    elif audience == "peer":
        out = ["# Tasks for peer testers", "", line, "",
               "Rules: run each command as written; change generators, never generated output; attach the log, not a summary; "
               "one line per task: passed or failed.", ""]
        out += ["- `%s` (%s): expected %s" % (t["command"], t["id"], t.get("expected", "")) for t in ready]
    else:
        raise ValueError("unknown audience %r: laptop, notebook or peer" % audience)
    if waiting:
        out += ["", "Not yet ready (skeletons until phase 5 fills them): %d tests." % len(waiting)]
    return "\n".join(out) + "\n"


def void_record(day: str, runs: list) -> str:
    """→ the README of a void-run folder

    Errors and invariants: logs are referenced, never edited
    Why a function of its own: the template of BUILD_PROTOCOL.md section 5.3, generated
    Traces: MRD PRC-07 | Design: DES-PRC-HANDOFF-103
    Tested by: tests/tools/test_handoff.py::test_void_record_keeps_logs
    """
    line = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
    out = ["<!-- %s SPDX-License-Identifier: CC-BY-SA-4.0 -->" % line, "# Void runs of %s" % day, "", line, "",
           "These runs should not have happened or came before the author's word; they are kept and not counted "
           "(BUILD_PROTOCOL.md section 5.3). The logs are kept byte for byte as the tools wrote them.", "",
           "| File | Command | What happened |", "|---|---|---|"]
    out += ["| %s | `%s` | %s |" % (r.get("file", "(no file)"), r["command"].replace("|", "/"), r["what"]) for r in runs]
    return "\n".join(out) + "\n"


def main(argv: list | None = None) -> int:
    """the registry → the task texts of the three audiences

    Errors and invariants: none beyond the types.
    Why a function of its own: the tool's entry point
    Traces: MRD PRC-06 | Design: DES-PRC-HANDOFF-104
    Tested by: tests/tools/test_handoff.py::test_main_writes_three_audiences
    """
    import yaml
    registry = yaml.safe_load((ROOT / "tests" / "registry.yaml").read_text(encoding="utf-8"))
    for audience in ("laptop", "notebook", "peer"):
        print(tasks(registry, audience))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
