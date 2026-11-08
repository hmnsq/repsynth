# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""`repsynth capability` (CLI-07, P12.2): the capability matrix; see repsynth/lanes/xsc.py."""
from .xsc import capability


def run(ctx) -> int:
    return capability(ctx)
