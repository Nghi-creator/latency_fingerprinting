"""Prospective study orchestration without acquisition, native processes or scoring truth."""

import json

import pytest

from experiments.n11.physical_challenges import study
from experiments.n11.physical_challenges.pilot import file_sha
from latency_fingerprinting.analytical.policy_release import payload_hash
from tests.evaluation.protocols.test_physical_challenge_study import protocol


def setup(tmp_path, *, calibration="candidate_calibration_available", failure=None, tamper=False):
    p = dict(
        method="n11-physical-challenge-study-v1",
        content_hash="sha256:" + "c" * 64,
        cases=protocol()["cases"],
    )
    acquired = []
    scores = []
    fits = []

    def acquire(c):
        acquired.append(c)
        d = tmp_path / c["acquisition_id"]
        d.mkdir()
        if failure == len(acquired):
            raise ValueError("invented acquisition failure")
        if tamper and c["role"] == "query":
            (tmp_path / "calibration.json").write_text("{}")
        return d

    def qualify(d):
        c = next(c for c in p["cases"] if c["acquisition_id"] == d.name)
        return dict(
            qualification=dict(
                state="source_components_consistent",
                projection=dict(
                    state="rejected_changing_pair"
                    if "_to_" in c["recipe"]
                    else "descriptive_phase_rates_available"
                ),
            ),
            owned_progress=dict(owned_injection_progress_verified=True),
        )

    def fit():
        assert len(acquired) == 18 and all(c["role"] == "training" for c in acquired)
        fits.append(True)
        return dict(calibration=dict(state=calibration), case_files={})

    def score(fitted, c, d):
        assert (tmp_path / "calibration-freeze.json").exists()
        freeze = json.loads((tmp_path / "calibration-freeze.json").read_text())
        assert freeze["calibration_sha256"] == file_sha(tmp_path / "calibration.json")
        assert freeze["before_query_acquisitions"] == 0
        scores.append(c["acquisition_id"])
        return dict(state="rejected_changing_pair" if "_to_" in c["recipe"] else "abstain")

    return p, acquired, scores, fits, acquire, qualify, fit, score


def test_complete_study_freezes_after_eighteen_and_keeps_abstentions_and_rejections(tmp_path):
    p, calls, scores, fits, acquire, qualify, fit, score = setup(tmp_path)
    study._run_study(tmp_path, p, lambda: None, acquire, qualify, fit, score)
    result = json.loads((tmp_path / "study-result.json").read_text())
    assert len(calls) == 30 and len(scores) == 12 and fits == [True]
    assert result["state"] == "completed" and all(
        c["status"] == "verified" for c in result["cases"]
    )
    assert sum(c.get("decision_state") == "rejected_changing_pair" for c in result["cases"]) == 6
    assert sum(c.get("decision_state") == "abstain" for c in result["cases"]) == 6
    with pytest.raises(FileExistsError):
        study._run_study(tmp_path, p, lambda: None, acquire, qualify, fit, score)
    assert len(calls) == 30


def test_failed_calibration_keeps_all_twelve_queries_unstarted(tmp_path):
    p, calls, scores, _, acquire, qualify, fit, score = setup(tmp_path, calibration="unavailable")
    study._run_study(
        tmp_path,
        p,
        lambda: None,
        acquire,
        qualify,
        fit,
        score,
        excluded_case_ids=protocol()["excluded_case_ids"],
    )
    result = json.loads((tmp_path / "study-result.json").read_text())
    assert result["state"] == "calibration_unavailable_closed" and len(calls) == 18 and not scores
    assert all(c["status"] == "unstarted" for c in result["cases"][18:])
    ledger = json.loads((tmp_path / "exclusions-next.json").read_text())
    assert len(ledger["excluded_case_ids"]) == 1014
    assert all(c["acquisition_id"] in ledger["excluded_case_ids"] for c in p["cases"])


def test_calibration_replay_failure_leaves_queries_unstarted(tmp_path):
    p, calls, scores, _, acquire, qualify, _, score = setup(tmp_path)

    def fit():
        raise ValueError("training replay failed")

    with pytest.raises(ValueError, match="training replay"):
        study._run_study(tmp_path, p, lambda: None, acquire, qualify, fit, score)
    result = json.loads((tmp_path / "study-result.json").read_text())
    assert len(calls) == 18 and not scores and result["state"] == "failed_closed"
    assert all(c["status"] == "unstarted" for c in result["cases"][18:])


@pytest.mark.parametrize("failure", [2, 20])
def test_any_failure_closes_suffix_without_replacements(tmp_path, failure):
    p, calls, _, _, acquire, qualify, fit, score = setup(tmp_path, failure=failure)
    with pytest.raises(ValueError, match="invented"):
        study._run_study(tmp_path, p, lambda: None, acquire, qualify, fit, score)
    result = json.loads((tmp_path / "study-result.json").read_text())
    assert result["state"] == "failed_closed" and len(calls) == failure
    assert result["cases"][failure - 1]["status"] == "failed_or_uncertain"
    assert all(c["status"] == "unstarted" for c in result["cases"][failure:])


def test_fit_tamper_during_acquisition_stops_before_numerical_comparison(tmp_path):
    p, calls, scores, _, acquire, qualify, fit, score = setup(tmp_path, tamper=True)
    with pytest.raises(ValueError, match="frozen calibration"):
        study._run_study(tmp_path, p, lambda: None, acquire, qualify, fit, score)
    assert len(calls) == 19 and not scores


def test_wrong_approval_stops_before_runtime_or_attempt(tmp_path, monkeypatch):
    proto = protocol()
    protocol_file = tmp_path / "protocol.json"
    protocol_file.write_text(json.dumps(proto))
    p = dict(
        method="n11-physical-challenge-study-v1",
        cases=proto["cases"],
        source_manifest_hash=proto["source_manifest_hash"],
        image=proto["image_sha256"],
        protocol_sha256=file_sha(protocol_file),
    )
    p["content_hash"] = payload_hash(p)
    file = tmp_path / "study.json"
    file.write_text(json.dumps(p))
    auth = tmp_path / "auth.json"
    auth.write_text("{}")

    def forbidden(*args):
        raise AssertionError("runtime must not be inspected")

    monkeypatch.setattr(study, "inspect_environment", forbidden)
    with pytest.raises(ValueError, match="exact thirty-case"):
        study.execute(file, auth)
    assert not (tmp_path / "study.attempt.json").exists()


def test_denominators_keep_unstarted_and_mixture_predictions_have_no_correctness():
    from experiments.n11.physical_challenges.outcomes import summarize_outcomes

    rows = [dict(c, status="unstarted") for c in protocol()["cases"]]
    rows[18].update(
        status="verified",
        decision_state="candidate_condition_prediction",
        predicted_condition="no_injected_fault",
    )
    rows[19].update(
        status="verified",
        decision_state="candidate_condition_prediction",
        predicted_condition="owned_identity_delay",
    )
    rows[20].update(
        status="verified", decision_state="rejected_changing_pair", predicted_condition=None
    )
    summary = summarize_outcomes(rows)
    assert summary["planned_queries"] == 12
    assert summary["groups"]["matched_controls"]["correct"] == 1
    assert summary["groups"]["matched_controls"]["planned"] == 3
    mixtures = summary["groups"]["mixtures"]
    assert "correct" not in mixtures and mixtures["outcomes"]["unstarted"] == 2
    assert mixtures["single_condition_accuracy"] == "not_defined_for_mixtures"
    assert summary["groups"]["changing"]["outcomes"]["rejected_changing_pair"] == 1
