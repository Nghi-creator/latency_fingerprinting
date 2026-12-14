"""Frozen physical-control calibration in externally documented later sessions."""

import hashlib
from fractions import Fraction

from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates.combined_interval_candidate import (
    _classify_candidate,
    _distance_report,
    _hash,
)
from latency_fingerprinting.evaluation.candidates.cross_session_candidate import (
    MAX_PRIOR_QUERIES,
    _session,
    _timestamp,
)
from latency_fingerprinting.evaluation.candidates.physical_challenge_candidate import (
    EVALUATOR,
    _project,
    _raw,
    fit_physical_candidate,
    physical_candidate_spec,
)
from latency_fingerprinting.evaluation.responses.median_response import _alias
from latency_fingerprinting.json_io import strict_json_loads

RELEASE = "n11-physical-challenge-cross-session-candidate-v1"
ERROR = "invalid_physical_challenge_transfer"


def physical_transfer_spec():
    spec = dict(
        release=RELEASE,
        baseline_method_hash=physical_candidate_spec()["content_hash"],
        calibration="rebuild_original_training_and_exactly_match_frozen_calibration",
        decision="unchanged_condition_certificates_nine_coordinates_radius_and_minimum_gap",
        query="later_documented_session_exact_source_runtime_fresh_id_clocks_and_block",
        session_authenticity="external_host_boundary_and_original_custody_review_required",
        independent_support_groups=0,
        empirical_acceptance=False,
        acquisition_authority=False,
    )
    return {**spec, "content_hash": payload_hash(spec)}


def score_physical_transfer(
    source,
    blocks,
    *,
    frozen_calibration_json,
    expected_fit_sha256,
    expected_source_manifest_hash,
    calibration_ended_at_utc,
    session_record,
    expected_session_record_hash,
    query_id,
    query_block_id,
    prior_queries,
):
    """No query truth or fitting update. Caller must verify original-file custody.

    Boundary text and hashes establish consistency, not authentic session changes.
    The complete ordered prior-query ledger is an external custody requirement.
    """
    try:
        _hash(expected_fit_sha256)
        _hash(expected_source_manifest_hash)
        _alias(query_id)
        _alias(query_block_id)
        if type(frozen_calibration_json) is not str:
            raise ValueError(ERROR)
        raw = frozen_calibration_json.encode()
        if not 0 < len(raw) <= 4 * 1024 * 1024 or (
            "sha256:" + hashlib.sha256(raw).hexdigest() != expected_fit_sha256
        ):
            raise ValueError(ERROR)
        frozen = strict_json_loads(frozen_calibration_json)
        calibration_session = frozen["session_id"]
        rebuilt = fit_physical_candidate(blocks, session_id=calibration_session)
        if payload_hash(rebuilt) != payload_hash(frozen):
            raise ValueError(ERROR)
        query_session = _session(session_record, expected_session_record_hash, calibration_session)
        if _timestamp(session_record["prior_session_ended_at_utc"]) < _timestamp(
            calibration_ended_at_utc
        ):
            raise ValueError(ERROR)
        response = _project(source)
        observed = session_record["observed_context"]
        runtime = _raw(source)["context"]
        guards = []
        if query_session == calibration_session:
            guards.append("query_session_matches_calibration")
        if observed["source_manifest_hash"] != expected_source_manifest_hash:
            guards.append("incompatible_source_manifest")
        if (
            observed["runtime_context_hash"] != response["runtime_context_hash"]
            or response["runtime_context_hash"] != rebuilt["runtime_context_hash"]
            or observed["image_sha256"] != runtime["image"]
            or observed["host_platform"] != runtime["host_platform"]
            or observed["host_arch"] != runtime["host_arch"]
        ):
            guards.append("incompatible_query_context")
        if query_block_id in rebuilt["training_block_ids"]:
            guards.append("query_block_overlap")
        clocks = {response["source_worker_clock"], response["source_controller_clock"]}
        if response["source_payload_hash"] in rebuilt["source_payload_hashes"] or (
            clocks & set(rebuilt["source_clock_ids"])
        ):
            guards.append("query_source_or_clock_overlap")
        if type(prior_queries) is not list or len(prior_queries) > MAX_PRIOR_QUERIES:
            raise ValueError(ERROR)
        prior_ids = set()
        for row in prior_queries:
            if (
                row["method_release"] != RELEASE
                or row["frozen_fit_sha256"] != expected_fit_sha256
                or row["calibration_session_id"] != calibration_session
                or row["source_manifest_hash"] != expected_source_manifest_hash
                or row["result_id"]
                != "physical-transfer-query-"
                + payload_hash({k: v for k, v in row.items() if k != "result_id"})[7:]
                or row["query_id"] in prior_ids
            ):
                raise ValueError(ERROR)
            prior_ids.add(row["query_id"])
            if row["query_session_id"] == query_session:
                if row["session_record_hash"] != expected_session_record_hash:
                    guards.append("query_session_record_conflict")
            elif _timestamp(session_record["prior_session_ended_at_utc"]) < _timestamp(
                row["query_session_started_at_utc"]
            ):
                guards.append("query_session_order_conflict")
            if row["query_id"] == query_id:
                guards.append("query_id_reused")
            if row["query_source_payload_hash"] == response["source_payload_hash"] or (
                clocks & {row["source_worker_clock"], row["source_controller_clock"]}
            ):
                guards.append("prior_query_source_or_clock_overlap")
            if row["query_block_id"] == query_block_id and row["query_session_id"] != query_session:
                guards.append("query_block_session_conflict")
        distances, gap, prediction, details = {}, None, None, {}
        reasons = guards.copy()
        if guards:
            state = "rejected_query_input"
        elif rebuilt["state"] == "unavailable":
            state, reasons = "unavailable", ["calibration_unavailable"]
        elif response["projection_state"] == "rejected_changing_pair":
            state, reasons = "rejected_changing_pair", ["changing_pair_not_stable"]
        elif response["state"] == "unavailable":
            state, reasons = "unavailable", ["query_response_unavailable"]
        else:
            centers = {
                c: {
                    name: tuple(Fraction(**box[edge]) for edge in ("lower", "upper"))
                    for name, box in features.items()
                }
                for c, features in rebuilt["centers"].items()
            }
            reasons, distances, gap, prediction, details = _classify_candidate(
                response, centers, rebuilt["thresholds"], EVALUATOR
            )
            state = "abstain" if reasons else "candidate_condition_prediction"
        report = dict(
            method_release=RELEASE,
            method_spec=physical_transfer_spec(),
            frozen_fit_sha256=expected_fit_sha256,
            source_manifest_hash=expected_source_manifest_hash,
            baseline_experiment_id=rebuilt["experiment_id"],
            calibration_session_id=calibration_session,
            query_session_id=query_session,
            query_session_started_at_utc=session_record["started_at_utc"],
            session_record_hash=expected_session_record_hash,
            query_id=query_id,
            query_block_id=query_block_id,
            query_response_id=response["response_id"],
            query_source_payload_hash=response["source_payload_hash"],
            source_worker_clock=response["source_worker_clock"],
            source_controller_clock=response["source_controller_clock"],
            state=state,
            reason_codes=list(dict.fromkeys(reasons)),
            predicted_condition=prediction,
            distances=_distance_report(distances),
            robust_gap=None
            if gap is None
            else dict(numerator=gap.numerator, denominator=gap.denominator),
            query_projection_state=response["projection_state"],
            numerical_comparison_performed=bool(distances),
            independent_support_groups=0,
            diagnostic_label=None,
            confidence=None,
            accepted_diagnostic_groups=0,
            scoring_authority=False,
            empirical_acceptance=False,
            acquisition_authority=False,
            **details,
        )
        return {**report, "result_id": "physical-transfer-query-" + payload_hash(report)[7:]}
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        UnicodeError,
        StopIteration,
    ):
        raise ValueError(ERROR) from None
