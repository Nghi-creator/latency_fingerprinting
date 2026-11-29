"""Invented matched-source calibration; no native collection or scientific admission."""

import hashlib
import json
from copy import deepcopy

import pytest

from latency_fingerprinting.evaluation.candidates import physical_challenge_candidate as method
from latency_fingerprinting.evaluation.responses.fixture_conditions import CONDITIONS
from tests.evaluation.protocols.test_physical_challenge_measurements import source

CONTEXT = "sha256:" + "a" * 64


def raw(identifier, arm=0, recipe=None):
    return json.dumps(source(recipe or "control_" + CONDITIONS[arm], identifier, arm))


def training(identical=False):
    blocks = {}
    for i in range(6):
        rows = {}
        for arm, condition in enumerate(CONDITIONS):
            value = raw(f"fit-{i}-{arm}", 0 if identical else arm, "control_" + condition)
            binding = method.declare_physical_binding(
                value,
                condition=condition,
                context_hash=CONTEXT,
                inspection_sha256="sha256:" + hashlib.sha256(value.encode()).hexdigest(),
            )
            rows[condition] = dict(source=value, binding=binding)
        blocks[f"fit-{i}"] = rows
    return blocks


def score(value, blocks, **kw):
    return method.score_physical_candidate(
        value,
        blocks,
        **(
            dict(
                session_id="one-session",
                query_session_id="one-session",
                query_block_id="later",
                context_hash=CONTEXT,
            )
            | kw
        ),
    )


def test_fresh_control_fit_and_truth_free_scores_use_separate_method():
    blocks = training()
    before = deepcopy(blocks)
    fitted = method.fit_physical_candidate(blocks, session_id="one-session")
    assert fitted["state"] == "candidate_calibration_available"
    assert fitted["method_spec"] == method.physical_candidate_spec()
    assert fitted["calibration_query_count"] == 18
    for fold in fitted["folds"]:
        assert len(fold["training_block_ids"]) == 5
        assert fold["held_out_block_id"] not in fold["training_block_ids"]
    for arm, condition in enumerate(CONDITIONS):
        result = score(raw(f"new-{arm}", arm), blocks)
        assert result["predicted_condition"] == condition
        assert result["numerical_comparison_performed"]
        assert result["experiment_id"] == fitted["experiment_id"]
        assert not result["empirical_acceptance"] and not result["scoring_authority"]
    assert blocks == before


def test_mixture_receives_numerical_decision_without_truth_or_forced_abstention():
    result = score(raw("mixture", 0, "mixed_delay_pressure"), training())
    assert result["numerical_comparison_performed"]
    assert result["predicted_condition"] == "no_injected_fault"
    assert result["diagnostic_label"] is None


@pytest.mark.parametrize("recipe", ["delay_to_pressure", "pressure_to_delay"])
def test_changes_are_structurally_rejected_without_distances(recipe):
    result = score(raw("changing", recipe=recipe), training())
    assert result["state"] == "rejected_changing_pair"
    assert "changing_pair_not_stable" in result["reason_codes"]
    assert result["distances"] == {} and result["predicted_condition"] is None
    assert result["numerical_comparison_performed"] is False


@pytest.mark.parametrize("damage", ["session", "context", "block", "source", "runtime"])
def test_query_eligibility_failures_are_not_computed_abstentions(damage):
    blocks = training()
    value = raw("later")
    kw = {}
    if damage == "session":
        kw["query_session_id"] = "other"
    elif damage == "context":
        kw["context_hash"] = "sha256:" + "b" * 64
    elif damage == "block":
        kw["query_block_id"] = "fit-0"
    elif damage == "source":
        value = blocks["fit-0"][CONDITIONS[0]]["source"]
    else:
        a = json.loads(value)
        a["context"]["software_hash"] = "f" * 64
        value = json.dumps(a)
    result = score(value, blocks, **kw)
    assert result["state"] == "rejected_query_input"
    assert result["numerical_comparison_performed"] is False


def test_wrong_control_or_mixture_cannot_train_even_with_rebuilt_binding():
    blocks = training()
    slot = blocks["fit-0"][CONDITIONS[0]]
    for value in [raw("wrong", 1), raw("mixture", recipe="mixed_delay_pressure")]:
        with pytest.raises(ValueError):
            method.declare_physical_binding(
                value, condition=CONDITIONS[0], context_hash=CONTEXT, inspection_sha256=CONTEXT
            )
    slot["source"] = raw("wrong", 1)
    with pytest.raises(ValueError):
        method.fit_physical_candidate(blocks, session_id="one-session")


def test_failed_calibration_and_missing_query_measurements_remain_unavailable():
    blocks = training(identical=True)
    fit = method.fit_physical_candidate(blocks, session_id="one-session")
    assert fit["state"] == "unavailable" and fit["thresholds"] is None
    assert score(raw("fresh"), blocks)["state"] == "unavailable"
    a = json.loads(raw("missing"))
    a["events"] = [e for e in a["events"] if e["kind"] != "n11_encoded_event_trace"]
    result = score(json.dumps(a), training())
    assert result["state"] == "unavailable" and result["distances"] == {}
