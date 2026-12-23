"""Separately identified matched-control experiment; never grants diagnostic authority."""

from copy import deepcopy
from functools import partial

from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates.combined_interval_candidate import (
    _binding,
    _fit,
    _hash,
    _prepare,
    _score_candidate,
)
from latency_fingerprinting.evaluation.candidates.shared_window_candidate import (
    _evaluate,
    shared_window_candidate_spec,
)
from latency_fingerprinting.evaluation.projections.physical_challenge_projection import (
    physical_challenge_projection_spec,
    project_physical_challenge,
)
from latency_fingerprinting.evaluation.responses.fixture_conditions import CONDITIONS
from latency_fingerprinting.json_io import strict_json_loads

ERROR = "invalid_physical_challenge_candidate"
BINDING = "n11-physical-challenge-control-binding-v1"
_SPEC = {
    **shared_window_candidate_spec(condition_specific=True),
    "release": "n11-physical-challenge-condition-candidate-v1",
    "binding_release": BINDING,
    "projection_contract_hash": physical_challenge_projection_spec()["content_hash"],
    "source_method": "n11-physical-challenge-acquisition-v1",
    "training": "six_new_complete_blocks_of_matching_control_recipes_only",
    "query_truth": "no_single_condition_truth_input_mixture_not_forced_to_abstain",
    "structural_rejection": "changing_pair_has_no_numerical_distances_or_prediction",
    "eligibility": "input_rejection_and_unavailability_separate_from_computed_abstention",
    "scoring_authority": False,
}
_SPEC.pop("content_hash")
EVALUATOR = partial(_evaluate, condition_specific=True)


def physical_candidate_spec():
    return {**deepcopy(_SPEC), "content_hash": payload_hash(_SPEC)}


def _raw(source):
    if type(source) is not str or not 0 < len(source.encode()) <= 4 * 1024 * 1024:
        raise ValueError(ERROR)
    return strict_json_loads(source)


def _project(source):
    a = _raw(source)
    p = project_physical_challenge(source.encode())
    context = a["context"]
    if set(context) != {"image", "software_hash", "host_platform", "host_arch"}:
        raise ValueError(ERROR)
    _hash(context["image"])
    _hash("sha256:" + context["software_hash"])
    if any(type(context[k]) is not str or not context[k] for k in ("host_platform", "host_arch")):
        raise ValueError(ERROR)
    record = next(e for e in a["events"] if e["kind"] == "n11_challenge_resource_context")
    generation = record["context"]["generation"]
    return {
        **p,
        "projection_state": p["state"],
        "state": "available"
        if p["state"] == "descriptive_phase_rates_available"
        else "unavailable",
        "source_payload_hash": payload_hash(a),
        "runtime_context_hash": payload_hash(context),
        "source_worker_clock": "worker-monotonic-" + payload_hash(generation)[7:],
        "source_controller_clock": record["clock_id"],
        "response_id": p["projection_id"],
        "features": p["marginal_bounds"],
    }


def _control(source, condition):
    if condition not in CONDITIONS or _raw(source)["challenge_recipe"] != "control_" + condition:
        raise ValueError(ERROR)


def declare_physical_binding(source, *, condition, context_hash, inspection_sha256):
    """Bind a reviewed matching control; the caller must replay original custody first."""
    try:
        _control(source, condition)
        return _binding(
            _project(source),
            condition=condition,
            context_hash=context_hash,
            inspection_sha256=inspection_sha256,
            binding_release=BINDING,
        )
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, StopIteration):
        raise ValueError(ERROR) from None


def _prepare_controls(blocks):
    for rows in blocks.values():
        for condition, slot in rows.items():
            if slot is not None:
                _control(slot["source"], condition)
    return _prepare(blocks, projector=_project, binding_release=BINDING)


def fit_physical_candidate(blocks, *, session_id):
    """Reproject six fresh blocks; reuse unchanged exact arithmetic and all-fold gates."""
    try:
        return _fit(
            *_prepare_controls(blocks),
            session_id,
            method_spec=physical_candidate_spec(),
            evaluator=EVALUATOR,
        )
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, StopIteration):
        raise ValueError(ERROR) from None


def score_physical_candidate(
    source, blocks, *, session_id, query_session_id, query_block_id, context_hash
):
    """No query condition argument; structural and unavailable inputs never become abstentions."""
    try:
        _prepare_controls(blocks)
        projected = _project(source)
        result = _score_candidate(
            source,
            blocks,
            session_id=session_id,
            query_session_id=query_session_id,
            query_block_id=query_block_id,
            context_hash=context_hash,
            projector=_project,
            binding_release=BINDING,
            method_spec=physical_candidate_spec(),
            evaluator=EVALUATOR,
        )
        reasons = result["reason_codes"]
        guards = {
            "different_query_session",
            "query_block_overlap",
            "incompatible_query_context",
            "query_source_or_clock_overlap",
        }
        if guards.intersection(reasons):
            result["state"] = "rejected_query_input"
        elif projected["projection_state"] == "rejected_changing_pair":
            result["state"] = "rejected_changing_pair"
            result["reason_codes"] = [
                "changing_pair_not_stable" if r == "query_response_unavailable" else r
                for r in reasons
            ]
        elif "query_response_unavailable" in reasons or "calibration_unavailable" in reasons:
            result["state"] = "unavailable"
        return {
            **result,
            "query_projection_state": projected["projection_state"],
            "numerical_comparison_performed": bool(result["distances"]),
            "scoring_authority": False,
        }
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, StopIteration):
        raise ValueError(ERROR) from None
