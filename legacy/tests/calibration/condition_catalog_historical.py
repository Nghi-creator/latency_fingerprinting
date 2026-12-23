"""Condition vocabulary comes from one catalog; historical labels never alias new causes."""

from typing import get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from latency_fingerprinting.calibration.contracts import Label
from latency_fingerprinting.config import (
    CONDITION_IDS,
    CONTROL_ID,
    HISTORICAL_CONDITION_IDS,
    StoredLabel,
    conditions_for,
)
from latency_fingerprinting.profile_matching.contracts import LABELS, MAX_MATRIX_SIZE


def test_current_condition_contract_uses_catalog():
    assert get_args(Label) == LABELS == CONDITION_IDS
    assert max(len(CONDITION_IDS), len(HISTORICAL_CONDITION_IDS)) + 1 == MAX_MATRIX_SIZE
    assert CONTROL_ID in CONDITION_IDS
    for condition in CONDITION_IDS:
        assert TypeAdapter(Label).validate_python(condition) == condition
    for condition in HISTORICAL_CONDITION_IDS:
        with pytest.raises(ValidationError):
            TypeAdapter(Label).validate_python(condition)
        assert TypeAdapter(StoredLabel).validate_python(condition) == condition
    assert conditions_for(CONDITION_IDS) == CONDITION_IDS
    assert conditions_for(HISTORICAL_CONDITION_IDS) == HISTORICAL_CONDITION_IDS
    with pytest.raises(ValueError, match="mixed"):
        conditions_for((CONDITION_IDS[0], HISTORICAL_CONDITION_IDS[0]))


def test_current_catalog_builds_and_evaluates_with_eight_matrix_axes(tmp_path):
    from latency_fingerprinting.profile_matching import evaluate_profile_snapshot
    from latency_fingerprinting.profiles import build_profile_snapshot
    from tests.evaluation.responses.test_median_readiness import source_dataset
    from tests.profile_matching.cases import policy as matching_policy
    from tests.profiles.cases import policy as profile_policy

    # Synthetic software test only; no claimed real or qualified evidence.
    source_dataset(tmp_path, count=1, real=False)
    snapshot = build_profile_snapshot(tmp_path, profile_policy())
    result = evaluate_profile_snapshot(tmp_path, snapshot, matching_policy(), mode="final_test")
    matrix = result.confusion_matrix
    assert set(matrix) == {*CONDITION_IDS, "unverified_truth"}
    assert all(set(row) == {*CONDITION_IDS, "unknown"} for row in matrix.values())
    assert result.counts.provisional_match_groups == 0
