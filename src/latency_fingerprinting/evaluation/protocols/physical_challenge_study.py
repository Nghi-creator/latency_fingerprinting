"""Prospective, narrow matched-source fixture experiment; declarations are not approval."""

import re
from itertools import permutations

from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates.combined_interval_candidate import _hash
from latency_fingerprinting.evaluation.candidates.physical_challenge_candidate import (
    physical_candidate_spec,
)
from latency_fingerprinting.evaluation.responses.fixture_conditions import CONDITIONS
from latency_fingerprinting.evaluation.responses.median_response import _alias

RELEASE = "n11-physical-challenge-study-protocol-v1"
ERROR = "invalid_physical_challenge_study"
QUERY_ORDERS = (
    ("control_no_injected_fault", "mixed_delay_pressure", "delay_to_pressure", "pressure_to_delay"),
    (
        "mixed_delay_pressure",
        "control_owned_identity_delay",
        "pressure_to_delay",
        "delay_to_pressure",
    ),
    (
        "pressure_to_delay",
        "delay_to_pressure",
        "mixed_delay_pressure",
        "control_owned_cpu_pressure",
    ),
)


def create_physical_study(
    *, study_id, session_id, source_manifest_hash, image_sha256, excluded_case_ids
):
    """Create one fixed 18-fit/12-query proposal; no fitting, reservation or acquisition."""
    _alias(study_id)
    _alias(session_id)
    if re.fullmatch(r"[a-z][a-z0-9]{1,15}", study_id) is None:
        raise ValueError(ERROR)
    _hash(source_manifest_hash)
    _hash(image_sha256)
    excluded = list(excluded_case_ids)
    if not 984 <= len(excluded) <= 10000 or excluded != sorted(set(excluded)):
        raise ValueError(ERROR)
    for identifier in excluded:
        _alias(identifier)
    cases = []
    for i, order in enumerate(permutations(CONDITIONS)):
        for condition in order:
            cases.append(
                dict(
                    acquisition_id=f"n11-raw-{study_id}-cal-{len(cases) + 1:03d}",
                    role="training",
                    block_id=f"cal-{i + 1:02d}",
                    recipe="control_" + condition,
                    condition=condition,
                )
            )
    for i, order in enumerate(QUERY_ORDERS):
        for recipe in order:
            cases.append(
                dict(
                    acquisition_id=f"n11-raw-{study_id}-qry-{len(cases) - 17:03d}",
                    role="query",
                    block_id=f"query-{i + 1:02d}",
                    recipe=recipe,
                )
            )
    if set(excluded) & {c["acquisition_id"] for c in cases}:
        raise ValueError(ERROR)
    p = dict(
        schema_version=RELEASE,
        study_id=study_id,
        session_id=session_id,
        method_content_hash=physical_candidate_spec()["content_hash"],
        source_manifest_hash=source_manifest_hash,
        image_sha256=image_sha256,
        excluded_case_ids=excluded,
        cases=cases,
        maximum_acquisitions=30,
        training_acquisitions=18,
        query_acquisitions=12,
        session_scope="one_correlated_host_session_no_independent_groups",
        independent_support_groups=0,
        retry_allowed=False,
        resume_allowed=False,
        execution_rule="stop_suffix_no_queries_if_calibration_unavailable_no_replacement",
        calibration="six_leave_one_block_out_folds_all_18_certificates_required_freeze_before_queries",
        query_rule="score_without_single_condition_truth_then_report_by_predeclared_recipe",
        mixture_evaluation="report_candidate_or_abstention_no_single_condition_accuracy_target",
        changing_evaluation="structural_rejection_not_numerical_abstention",
        unavailable_evaluation="separate_from_computed_abstention_keep_planned_denominator",
        old_fit_reuse=False,
        threshold_tuning_on_queries=False,
        cross_session=False,
        diagnostic_label=None,
        scoring_authority=False,
        empirical_acceptance=False,
        acquisition_authority=False,
    )
    return {**p, "content_hash": payload_hash(p)}


def inspect_physical_study(p):
    try:
        expected = create_physical_study(
            **{
                k: p[k]
                for k in (
                    "study_id",
                    "session_id",
                    "source_manifest_hash",
                    "image_sha256",
                    "excluded_case_ids",
                )
            }
        )
        if p != expected:
            raise ValueError(ERROR)
        return dict(
            state="declarations_complete_pending_external_review",
            protocol_hash=p["content_hash"],
            maximum_acquisitions=30,
            acquisition_authority=False,
            empirical_acceptance=False,
        )
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise ValueError(ERROR) from None
