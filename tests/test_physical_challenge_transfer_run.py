"""Synthetic bounded session orchestration; never launches a browser or container."""

import json

import pytest

from experiments.n11.physical_challenges.transfer import allocation
from experiments.n11.physical_challenges.transfer_run import execute, run_session


def setup(tmp_path):
    p = dict(content_hash="synthetic", cases=allocation("synthetic"))
    (tmp_path / "exclusions.json").write_text(json.dumps(dict(excluded_case_ids=["old"])))
    calls = []

    def acquire(case):
        calls.append(case["acquisition_id"])
        directory = tmp_path / case["acquisition_id"]
        directory.mkdir()
        return directory

    return p, calls, acquire


def test_three_real_session_placeholders_do_not_automatically_advance(tmp_path):
    p, calls, acquire = setup(tmp_path)
    for index in range(1, 4):
        record = dict(prior_session_ended_at_utc="2026-01-01T00:00:00Z")
        if index > 1:
            record["prior_session_ended_at_utc"] = json.loads(
                (tmp_path / f"session-{index - 1:02d}/session-result.json").read_text()
            )["ended_at_utc"]
        run_session(
            tmp_path,
            p,
            index,
            record=record,
            check=lambda: None,
            acquire=acquire,
            score=lambda *args: dict(state="abstain", predicted_condition=None),
        )
        assert len(calls) == index * 6
        assert (tmp_path / "transfer-result.json").exists() == (index == 3)
    result = json.loads((tmp_path / "transfer-result.json").read_text())
    assert result["state"] == "completed" and len(result["cases"]) == 18
    assert all(c["status"] == "verified" for c in result["cases"])
    assert (
        len(json.loads((tmp_path / "exclusions-next.json").read_text())["excluded_case_ids"]) == 19
    )
    with pytest.raises(ValueError, match="already closed"):
        run_session(tmp_path, p, 3, record=record, check=lambda: None, acquire=acquire, score=None)


@pytest.mark.parametrize("failure", ["acquisition", "source_rejection"])
def test_one_failure_closes_entire_suffix_with_original_prediction_retained(tmp_path, failure):
    p, calls, acquire = setup(tmp_path)

    def failing(case):
        if len(calls) == 1 and failure == "acquisition":
            raise RuntimeError("synthetic failure")
        return acquire(case)

    def score(*args):
        return dict(state="unavailable" if len(calls) == 2 else "abstain", predicted_condition=None)

    with pytest.raises((ValueError, RuntimeError)):
        run_session(tmp_path, p, 1, record={}, check=lambda: None, acquire=failing, score=score)
    result = json.loads((tmp_path / "transfer-result.json").read_text())
    assert result["state"] == "failed_closed"
    assert [c["status"] for c in result["cases"]] == ["verified", "failed_or_uncertain"] + [
        "unstarted"
    ] * 16
    if failure == "source_rejection":
        assert (tmp_path / p["cases"][1]["acquisition_id"] / "prediction.json").exists()
    with pytest.raises(ValueError, match="already closed"):
        run_session(tmp_path, p, 2, record={}, check=lambda: None, acquire=failing, score=score)


def test_next_session_requires_prior_completion(tmp_path):
    p, _, acquire = setup(tmp_path)
    with pytest.raises(FileNotFoundError):
        run_session(tmp_path, p, 2, record={}, check=lambda: None, acquire=acquire, score=None)
    assert not (tmp_path / "session-02").exists()


def test_pending_approval_fails_before_runtime_or_attempt(tmp_path):
    proposal = tmp_path / "transfer.json"
    proposal.write_text("{}")
    auth = tmp_path / "authorization.json"
    auth.write_text('{"state":"pending"}')
    with pytest.raises(ValueError, match="collection approval"):
        execute(proposal, auth, tmp_path / "missing-record", tmp_path / "missing-boundary", 1)
    assert not (tmp_path / "transfer.attempt.json").exists()
