# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""P4.9 acceptance must not pass an empty target set or an unretained failure."""

from repsynth.lanes.hindawi import _accepted, _prerequisite_blockers


def _state(unchanged=True):
    return {"before": {"commit": "abc"}, "after": {"commit": "abc" if unchanged else "def"}}


def test_empty_tier_a_set_is_not_accepted():
    assert not _accepted([], _state())


def test_all_targets_must_pass_or_have_retained_issue(tmp_path):
    assert not _accepted([{"sid": "x", "ok": False, "failed_at": "QEMU"}], _state(), tmp_path)


def test_retained_issue_allows_recorded_failure(tmp_path):
    issue = tmp_path / "reports" / "issues" / "hindawi_x.md"
    issue.parent.mkdir(parents=True)
    fence = chr(96) * 3
    issue.write_text("\n".join([
        "Command (run in a git archive export):", "", fence, "hin host hindi test.c", fence, "",
        "Exit code: 1", "", "Standard error (tail):", "", fence, "error", fence, "",
        "Standard output (tail):", "", fence, "output", fence,
    ]), encoding="utf-8")
    assert _accepted([{"sid": "x", "ok": False, "issue": "reports/issues/hindawi_x.md"}], _state(), tmp_path)


def test_successful_targets_require_unchanged_oracle():
    assert _accepted([{"sid": "x", "ok": True}], _state())
    assert not _accepted([{"sid": "x", "ok": True}], _state(unchanged=False))


def test_missing_issue_file_is_not_accepted(tmp_path):
    assert not _accepted([{"sid": "x", "ok": False, "issue": "reports/issues/missing.md"}], _state(), tmp_path)



def _write_packet_state(root, packet, state):
    import json

    path = root / "reports" / "status" / f"{packet}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"packet": packet, "state": state}), encoding="utf-8")


def test_p4_9_refuses_failed_p0_3_prerequisite(tmp_path):
    _write_packet_state(tmp_path, "P4.3", "done")
    _write_packet_state(tmp_path, "P0.3", "failed")
    assert _prerequisite_blockers(tmp_path) == ["P0.3 is failed; required state is done"]


def test_p4_9_refuses_missing_prerequisite_status(tmp_path):
    _write_packet_state(tmp_path, "P4.3", "done")
    assert _prerequisite_blockers(tmp_path) == ["P0.3 is missing; required state is done"]


def test_p4_9_requires_both_prerequisites_done(tmp_path):
    _write_packet_state(tmp_path, "P4.3", "done")
    _write_packet_state(tmp_path, "P0.3", "done")
    assert _prerequisite_blockers(tmp_path) == []


def test_incomplete_issue_text_does_not_satisfy_alternative_acceptance(tmp_path):
    issue = tmp_path / "reports" / "issues" / "hindawi_x.md"
    issue.parent.mkdir(parents=True)
    issue.write_text("a file exists, but no command/exit/output record", encoding="utf-8")
    assert not _accepted([{"sid": "x", "ok": False, "issue": "reports/issues/hindawi_x.md"}], _state(), tmp_path)



def test_issue_text_requires_a_nonempty_command_and_numeric_exit_code(tmp_path):
    issue = tmp_path / "reports" / "issues" / "hindawi_x.md"
    issue.parent.mkdir(parents=True)
    fence = chr(96) * 3
    issue.write_text("\n".join([
        "Command (run in export):", "", fence, "", fence, "",
        "Exit code: unknown", "", "Standard error (tail):", "", fence, "error", fence, "",
        "Standard output (tail):", "", fence, "output", fence,
    ]), encoding="utf-8")
    assert not _accepted([{"sid": "x", "ok": False, "issue": "reports/issues/hindawi_x.md"}], _state(), tmp_path)



def test_p4_9_setup_failure_is_recorded_before_return(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from repsynth.lanes import hindawi

    calls = {}

    monkeypatch.setattr(hindawi, "_prerequisite_blockers", lambda: [])
    monkeypatch.setattr(hindawi, "CLONE", tmp_path / "missing-clone")

    def fake_record(*args, **kwargs):
        calls["record"] = (args, kwargs)
        return hindawi.ROOT / "reports" / "records" / "P4.9_setup.json"

    def fake_status(*args, **kwargs):
        calls["status"] = (args, kwargs)

    monkeypatch.setattr(hindawi, "write_record", fake_record)
    monkeypatch.setattr(hindawi, "write_status", fake_status)

    assert hindawi.run(SimpleNamespace(argv=[])) == 1
    assert calls["record"][1]["state"] == "failed"
    assert calls["status"][0][1] == "failed"
