# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Load and validate the RepSynth systems ecosystem catalogue."""
from pathlib import Path
import re
import yaml

CATALOG_PATH = Path(__file__).resolve().parents[1] / "ecosystems" / "catalog.yaml"
CATEGORIES = {"language-implementations", "compiler-infrastructure", "runtimes-and-platforms", "scientific-and-accelerated-computing", "build-and-package-systems"}
PROFILES = {"metadata-only", "compile-smoke", "upstream-suite", "hardware-or-accelerator"}
REQUIRED_FIELDS = {"id", "name", "category", "upstream", "role", "interfaces", "profile"}


def load_catalog(path=CATALOG_PATH):
    """Read the source catalogue and reject malformed or unsafe entries."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("catalogue must be a schema_version 1 mapping")
    systems = data.get("systems")
    if not isinstance(systems, list) or not systems:
        raise ValueError("systems must be a non-empty list")
    seen = set()
    for index, item in enumerate(systems):
        if not isinstance(item, dict):
            raise ValueError(f"systems[{index}] must be a mapping")
        missing = REQUIRED_FIELDS - item.keys()
        if missing:
            raise ValueError(f"systems[{index}] missing fields: {sorted(missing)}")
        ident = item["id"]
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", ident):
            raise ValueError(f"systems[{index}] has invalid id: {ident!r}")
        if ident in seen:
            raise ValueError(f"duplicate system id: {ident}")
        seen.add(ident)
        if item["category"] not in CATEGORIES:
            raise ValueError(f"{ident}: unknown category {item['category']!r}")
        if item["profile"] not in PROFILES:
            raise ValueError(f"{ident}: unknown profile {item['profile']!r}")
        if not isinstance(item["name"], str) or not item["name"].strip():
            raise ValueError(f"{ident}: name must be non-empty")
        if not isinstance(item["role"], str) or not item["role"].strip():
            raise ValueError(f"{ident}: role must be non-empty")
        if not isinstance(item["upstream"], str) or not item["upstream"][:8] == "https://":
            raise ValueError(f"{ident}: upstream must be an HTTPS URL")
        if not isinstance(item["interfaces"], list) or not item["interfaces"] or any(not isinstance(v, str) or not v.strip() for v in item["interfaces"]):
            raise ValueError(f"{ident}: interfaces must be a non-empty list of strings")
    return data


def catalogue_summary(data):
    """Return stable counts for reports and CI summaries."""
    return {
        "systems": len(data["systems"]),
        "categories": {c: sum(x["category"] == c for x in data["systems"]) for c in sorted(CATEGORIES)},
        "profiles": {p: sum(x["profile"] == p for x in data["systems"]) for p in sorted(PROFILES)},
    }
