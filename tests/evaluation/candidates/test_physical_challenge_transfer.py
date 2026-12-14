"""Invented later-session cases; no native collection or independence claim."""

import hashlib
import json
from copy import deepcopy

import pytest

from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates import physical_challenge_transfer as method
from latency_fingerprinting.evaluation.candidates.physical_challenge_candidate import (
    fit_physical_candidate,
)
from tests.evaluation.candidates.test_physical_challenge_candidate import raw, training

SOURCE = "sha256:" + "c" * 64


@pytest.fixture(scope="module")
def setup():
    blocks = training()
    fit = fit_physical_candidate(blocks, session_id="calibration-session")
    frozen = json.dumps(fit)
    context = json.loads(raw("context"))["context"]
    record = dict(
        schema_version="n11-transfer-session-record-v1",
        calibration_session_id="calibration-session",
        session_id="later-session",
        host_id="one-host",
        prior_session_ended_at_utc="2026-11-30T05:17:06Z",
        started_at_utc="2026-12-01T01:00:00Z",
        documented_by="invented-software-test",
        boundary_description="Invented recorded host suspension after calibration session",
        observed_context=dict(
            boot_identity="invented-boot",
            browser_version="invented-browser",
            background_load_description="invented idle host",
            source_manifest_hash=SOURCE,
            runtime_context_hash=fit["runtime_context_hash"],
            image_sha256=context["image"],
            host_platform=context["host_platform"],
            host_arch=context["host_arch"],
        ),
    )
    return blocks, frozen, record


def score(setup, value=None, **overrides):
    blocks, frozen, record = setup
    return method.score_physical_transfer(
        value or raw("fresh-transfer", 1),
        blocks,
        **(
            dict(
                frozen_calibration_json=frozen,
                expected_fit_sha256="sha256:" + hashlib.sha256(frozen.encode()).hexdigest(),
                expected_source_manifest_hash=SOURCE,
                calibration_ended_at_utc="2026-11-30T05:17:05Z",
                session_record=record,
                expected_session_record_hash=payload_hash(record),
                query_id="transfer-001",
                query_block_id="later-block",
                prior_queries=[],
            )
            | overrides
        ),
    )


def test_new_session_uses_unchanged_frozen_fit_and_arithmetic(setup):
    before = deepcopy(setup)
    decision = score(setup)
    assert decision["state"] == "candidate_condition_prediction"
    assert decision["predicted_condition"] == "owned_identity_delay"
    assert decision["calibration_session_id"] == "calibration-session"
    assert decision["query_session_id"] == "later-session"
    assert decision["numerical_comparison_performed"]
    assert decision["independent_support_groups"] == 0
    assert not decision["empirical_acceptance"] and not decision["scoring_authority"]
    assert decision["method_release"] == method.RELEASE
    assert setup == before
    from latency_fingerprinting.evaluation.candidates.physical_challenge_candidate import (
        score_physical_candidate,
    )

    original = score_physical_candidate(
        raw("fresh-transfer", 1),
        setup[0],
        session_id="calibration-session",
        query_session_id="calibration-session",
        query_block_id="later-block",
        context_hash=json.loads(setup[1])["context_hash"],
    )
    for key in ["distances", "robust_gap", "predicted_condition", "reason_codes"]:
        assert decision[key] == original[key]


@pytest.mark.parametrize("damage", ["fit_bytes", "fit_threshold", "record_hash", "boundary"])
def test_changed_fit_or_session_record_fails(setup, damage):
    overrides = {}
    if damage == "fit_bytes":
        overrides["frozen_calibration_json"] = setup[1] + " "
    elif damage == "fit_threshold":
        changed = json.loads(setup[1])
        changed["thresholds"]["minimum_gap"]["numerator"] = 0
        frozen = json.dumps(changed)
        overrides.update(
            frozen_calibration_json=frozen,
            expected_fit_sha256="sha256:" + hashlib.sha256(frozen.encode()).hexdigest(),
        )
    else:
        record = deepcopy(setup[2])
        record["boundary_description"] = ""
        overrides["session_record"] = record
        if damage == "boundary":
            overrides["expected_session_record_hash"] = payload_hash(record)
    with pytest.raises(ValueError, match=method.ERROR):
        score(setup, **overrides)


@pytest.mark.parametrize("damage", ["same_session", "runtime", "manifest", "block", "source"])
def test_ineligible_input_is_rejected_before_numerical_comparison(setup, damage):
    record = deepcopy(setup[2])
    kw = {}
    value = None
    if damage == "same_session":
        record["session_id"] = "calibration-session"
    elif damage == "runtime":
        record["observed_context"]["host_arch"] = "foreign-architecture"
    elif damage == "manifest":
        record["observed_context"]["source_manifest_hash"] = "sha256:" + "f" * 64
    elif damage == "block":
        kw["query_block_id"] = "fit-0"
    else:
        value = setup[0]["fit-0"]["owned_identity_delay"]["source"]
    decision = score(
        setup, value, session_record=record, expected_session_record_hash=payload_hash(record), **kw
    )
    assert decision["state"] == "rejected_query_input"
    assert decision["distances"] == {} and not decision["numerical_comparison_performed"]


def test_reused_or_forged_prior_predictions_are_not_admitted(setup):
    first = score(setup)
    reused = score(setup, prior_queries=[first])
    assert reused["state"] == "rejected_query_input"
    assert "query_id_reused" in reused["reason_codes"]
    assert "prior_query_source_or_clock_overlap" in reused["reason_codes"]
    changed = deepcopy(first)
    changed["query_id"] = "forged-id"
    with pytest.raises(ValueError):
        score(setup, prior_queries=[changed])


def test_changing_pair_and_missing_measurement_are_distinct_from_abstention(setup):
    changing = score(setup, raw("change", recipe="delay_to_pressure"))
    assert changing["state"] == "rejected_changing_pair" and not changing["distances"]
    missing = json.loads(raw("missing"))
    missing["events"] = [e for e in missing["events"] if e["kind"] != "n11_encoded_event_trace"]
    result = score(setup, json.dumps(missing))
    assert result["state"] == "unavailable" and not result["numerical_comparison_performed"]


def test_session_cannot_precede_baseline_or_change_record_within_same_session(setup):
    with pytest.raises(ValueError):
        score(setup, calibration_ended_at_utc="2026-12-02T01:00:00Z")
    first = score(setup)
    record = deepcopy(setup[2])
    record["boundary_description"] += " changed"
    result = score(
        setup,
        raw("new-query"),
        query_id="new-query",
        prior_queries=[first],
        session_record=record,
        expected_session_record_hash=payload_hash(record),
    )
    assert result["state"] == "rejected_query_input"
    assert "query_session_record_conflict" in result["reason_codes"]


def test_transfer_allocation_has_three_sessions_two_complete_blocks_each():
    from experiments.n11.physical_challenges.transfer import allocation

    rows = allocation("pxt1")
    assert len({c["acquisition_id"] for c in rows}) == len(rows) == 18
    assert len({c["session_id"] for c in rows}) == 3
    for i in range(0, 18, 3):
        assert {c["recipe"] for c in rows[i : i + 3]} == {
            "control_no_injected_fault",
            "control_owned_identity_delay",
            "control_owned_cpu_pressure",
        }
    assert all("condition" not in c for c in rows)
    with pytest.raises(ValueError):
        allocation("../old")


def test_pending_boundary_is_rejected_before_runtime_even_with_exact_approval(
    setup, tmp_path, monkeypatch
):
    from experiments.n11.physical_challenges import transfer_run

    proposal = tmp_path / "transfer.json"
    proposal.write_text(
        json.dumps(
            dict(
                transfer_id="pxt1",
                calibration_session_id="calibration-session",
                transfer_host_id="one-host",
                calibration_ended_at_utc="2026-01-01T00:00:00Z",
            )
        )
    )
    auth = tmp_path / "auth.json"
    auth.write_text(
        json.dumps(
            dict(
                state="approved",
                transfer_sha256="sha256:" + hashlib.sha256(proposal.read_bytes()).hexdigest(),
                scope="eighteen_query_three_later_session_transfer_only",
                maximum_acquisitions=18,
                retry_allowed=False,
            )
        )
    )
    record = deepcopy(setup[2])
    record.update(
        session_id="pxt1-session-01",
        prior_session_ended_at_utc="2026-01-01T00:00:00Z",
        started_at_utc="2026-01-02T00:00:00Z",
    )
    record_file = tmp_path / "record.json"
    record_file.write_text(json.dumps(record))
    boundary = tmp_path / "boundary.json"
    boundary.write_text('{"state":"pending"}')

    def forbidden(*args):
        raise AssertionError("runtime must not be reached")

    monkeypatch.setattr(transfer_run, "inspect", forbidden)
    with pytest.raises(ValueError, match="genuine later host boundary"):
        transfer_run.execute(proposal, auth, record_file, boundary, 1)
    assert not (tmp_path / "transfer.attempt.json").exists()


def test_operator_requires_next_original_plan_and_complete_ordered_history(
    setup, tmp_path, monkeypatch
):
    from experiments.n11.physical_challenges import transfer

    case = tmp_path / "case"
    case.mkdir()
    (case / "plan.json").write_text("{}")
    (case / "acquisition.json").write_text(raw("operator-query", 1))
    calls = []
    monkeypatch.setattr(transfer, "inspect_case", lambda *args: calls.append(args))
    cases = transfer.allocation("pxt1")
    cases[0]["plan_sha256"] = "sha256:" + hashlib.sha256(b"{}").hexdigest()
    p = dict(
        cases=cases,
        transfer_host_id="one-host",
        producer="synthetic-unused",
        frozen_fit_sha256="sha256:" + hashlib.sha256(setup[1].encode()).hexdigest(),
        source_manifest_hash=SOURCE,
        calibration_ended_at_utc="2026-11-30T05:17:05Z",
    )
    record = deepcopy(setup[2])
    record["session_id"] = cases[0]["session_id"]
    fitted = dict(blocks=setup[0], case_files={})
    args = dict(
        session_record=record, session_hash=payload_hash(record), case=case, prior_queries=[]
    )
    result = transfer.score_next(p, fitted, setup[1].encode(), **args)
    assert result["query_id"] == cases[0]["acquisition_id"] and len(calls) == 1
    with pytest.raises(ValueError, match="original plan"):
        (case / "plan.json").write_text('{"changed": true}')
        transfer.score_next(p, fitted, setup[1].encode(), **args)
    changed = deepcopy(result)
    changed["query_id"] = "unallocated"
    with pytest.raises(ValueError, match="prior query order"):
        transfer.score_next(p, fitted, setup[1].encode(), **(args | dict(prior_queries=[changed])))
