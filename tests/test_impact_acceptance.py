# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""P3.4/P3.5 fail-closed impact and four-case acceptance predicates."""

from repsynth.acceptance import _d2_state
from repsynth.graph import _impact_ok, _same_artefacts


def test_impact_requires_successful_baseline_changed_and_restore_builds():
    same = {"a", "b"}
    assert _impact_ok(same, same, same, 0, 0, 0, True)
    assert not _impact_ok(same, same, same, 1, 0, 0, True)
    assert not _impact_ok(same, same, same, 0, 1, 0, True)
    assert not _impact_ok(same, same, same, 0, 0, 1, True)
    assert not _impact_ok(same, same, same, 0, 0, 0, False)


def test_d2_partial_cases_are_unproven_not_done():
    assert _d2_state({"a": 0, "c": 0, "d": 0}, ["case b requires P6.3"]) == "wired_unproven"


def test_d2_missing_case_without_blocker_is_still_unproven():
    assert _d2_state({"a": 0, "c": 0, "d": 0}, []) == "wired_unproven"


def test_d2_any_failed_case_fails():
    assert _d2_state({"a": 0, "c": 1, "d": 0}, ["case b requires P6.3"]) == "failed"


def test_d2_done_requires_all_four_successful_cases():
    assert _d2_state({"a": 0, "b": 0, "c": 0, "d": 0}, []) == "done"


def test_restoration_compares_added_and_removed_output_paths():
    baseline = {"existing.bin": "sha256:one"}
    assert _same_artefacts(baseline, {"existing.bin": "sha256:one", "new.bin": "absent"})
    assert not _same_artefacts(baseline, {"existing.bin": "sha256:one", "new.bin": "sha256:two"})
    assert not _same_artefacts(baseline, {"existing.bin": "sha256:changed"})



def test_d2_acceptance_command_exits_zero_only_when_done():
    from repsynth.acceptance import _d2_exit_code

    assert _d2_exit_code("done") == 0
    assert _d2_exit_code("wired_unproven") != 0
    assert _d2_exit_code("failed") != 0



def test_d2_clone_failure_is_retained_without_raising(monkeypatch, tmp_path):
    from subprocess import CompletedProcess

    from repsynth import acceptance

    monkeypatch.setattr(
        acceptance.subprocess,
        "run",
        lambda *args, **kwargs: CompletedProcess(args[0], 128, "", "repository clone failed"),
    )
    result = acceptance._clone_d2_worktree(tmp_path / "clone", tmp_path / "source")

    assert result == {"exit_code": 128, "stdout": "", "stderr": "repository clone failed"}


def test_d2_clone_os_error_becomes_recordable_failure(monkeypatch, tmp_path):
    from repsynth import acceptance

    def fail(*args, **kwargs):
        raise FileNotFoundError("git is unavailable")

    monkeypatch.setattr(acceptance.subprocess, "run", fail)
    result = acceptance._clone_d2_worktree(tmp_path / "clone", tmp_path / "source")

    assert result["exit_code"] == 127
    assert "git is unavailable" in result["stderr"]
