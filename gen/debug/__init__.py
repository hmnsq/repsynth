# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Debug presentation in the original script (NEXT_BUILD item B; WP-B1 GDB, WP-B2 OpenOCD).

Every symbol a debugger shows is passed through Hindawi's reversible transliteration (Romenagri's own rmn2acii and
acii2uni, run from a Romenagri build) and shown in both forms: the 7-bit Latin form the toolchain sees and the native
script. Names first written in English are transliterated too. Nothing in GDB, OpenOCD or the compiler is changed."""
