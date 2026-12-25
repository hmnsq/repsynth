# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Trace: MRD ECO-01..ECO-10; ARC-ECO-CATALOG; DES-ECO-CATALOG-01."""
import pytest
from repsynth.ecosystems import CATALOG_PATH, catalogue_summary, load_catalog


def test_catalogue_loads_with_unique_system_ids():
    data = load_catalog()
    ids = [item["id"] for item in data["systems"]]
    assert len(ids) == len(set(ids))
    assert len(ids) >= 45


def test_all_five_ecosystem_families_are_present():
    data = load_catalog()
    assert {item["category"] for item in data["systems"]} == {
        "language-implementations", "compiler-infrastructure",
        "runtimes-and-platforms", "scientific-and-accelerated-computing",
        "build-and-package-systems",
    }


def test_profiles_and_version_policy_are_explicit():
    data = load_catalog()
    assert data["policy"]["versioning"] == "exact-version-and-checksum-per-execution"
    assert data["policy"]["no_unpinned_latest"] is True
    assert all(item["profile"] in {
        "metadata-only", "compile-smoke", "upstream-suite", "hardware-or-accelerator"
    } for item in data["systems"])


def test_summary_is_consistent():
    summary = catalogue_summary(load_catalog())
    assert sum(summary["categories"].values()) == summary["systems"]
    assert sum(summary["profiles"].values()) == summary["systems"]


def test_invalid_catalogue_is_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema_version: 1\nsystems:\n  - id: 'Bad ID'\n    name: Bad\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing fields|invalid id"):
        load_catalog(bad)


def test_catalogue_is_present_in_source_tree():
    assert CATALOG_PATH.is_file()
