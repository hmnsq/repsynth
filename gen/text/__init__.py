# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Text-layer generators from a text_encoding specification (NEXT_BUILD item A; WP-A1 to WP-A6).

encoding   loads and validates a specification and its mapping table (WP-A1)
glibc      glibc charmap, locale build, iconv round trip (WP-A2)
compiler   GCC -finput-charset/-fexec-charset configuration and a check program (WP-A3)
console    Linux console font (PSF2) and keymap (WP-A4)
firmware   firmware text-mode font table (WP-A5)
"""
GENERATOR_VERSION = "repsynth.gen.text 0.1.0"
NOTICE = "Copyright © 1993-2026 Abhishek Choudhary. All rights reserved."
