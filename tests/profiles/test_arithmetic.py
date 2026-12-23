"""Current arithmetic checked against independently frozen original numeric vectors."""

import json
from pathlib import Path

import pytest

from latency_fingerprinting.profiles.arithmetic import (
    absolute_deviation,
    candidate_support,
    feature_statistics,
    median,
)

VECTORS = json.loads(
    (
        Path(__file__).resolve().parents[2] / "tests/data/design_vectors/profile-statistics.json"
    ).read_bytes()
)


@pytest.mark.parametrize("case", VECTORS["numeric_cases"], ids=lambda case: case["case_id"])
def test_exact_binary64_rounding(case):
    def calculate():
        return (
            median(case["values"])
            if case["operation"] == "median"
            else absolute_deviation(*case["values"])
        )

    if case["error"]:
        with pytest.raises(ValueError, match="^invalid_profile_arithmetic$"):
            calculate()
    else:
        value = calculate()
        assert value.hex() == case["expected_hex"]
        assert value == case["expected_value"]


@pytest.mark.parametrize("case", VECTORS["feature_cases"], ids=lambda case: case["case_id"])
def test_feature_stats_against_frozen_independent_oracle(case):
    values = [median(group) for group in case["groups"] if group]
    expected = {k: v for k, v in case["expected"].items() if k != "group_medians"}
    assert feature_statistics(values, len(case["groups"])) == expected


@pytest.mark.parametrize("case", VECTORS["candidate_cases"], ids=lambda case: case["case_id"])
def test_candidate_gates(case):
    result = candidate_support(case["training_groups"], case["active_features"])
    assert result["state"] == case["expected_state"]
    assert result["reason_codes"] == case["expected_reasons"]


@pytest.mark.parametrize(
    "values",
    [
        [],
        [True],
        [None],
        ["1"],
        [float("nan")],
        [float("inf")],
        [float("-inf")],
        [10**1000],
        range(3),
        set([1]),
        iter([1]),
        [0.0] * 257,
    ],
)
def test_invalid_or_unbounded_arithmetic(values):
    with pytest.raises(ValueError, match="^invalid_profile_arithmetic$"):
        median(values)


def test_outlier_overflow_fails_even_with_no_supported_features():
    case = VECTORS["feature_overflow_case"]
    with pytest.raises(ValueError, match="^invalid_profile_arithmetic$"):
        feature_statistics([row[0] for row in case["groups"]], 3)
