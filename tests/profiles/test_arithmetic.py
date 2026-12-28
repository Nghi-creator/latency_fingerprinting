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
from latency_fingerprinting.profiles.policy_release import FEATURE_NAMES, SCORING_FEATURES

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
    # Preserve the original arithmetic oracle. Only the two old zero-MAD
    # eligibility expectations changed in policy 2.1.
    if case["case_id"] == "constant":
        expected.update(state="supported", reason_codes=[], weight=1.0)
    elif case["case_id"] == "one_observation":
        expected["reason_codes"] = ["insufficient_group_support", "insufficient_availability"]
    assert feature_statistics(values, len(case["groups"])) == expected


def test_support_depends_on_feature_identity_instead_of_count():
    scoring = set(SCORING_FEATURES)
    assert candidate_support(5, scoring)["state"] == "provisional"
    assert candidate_support(5, set(FEATURE_NAMES))["state"] == "provisional"
    for missing in scoring:
        result = candidate_support(5, set(FEATURE_NAMES) - {missing})
        assert result["reason_codes"] == ["insufficient_scoring_support"]
    assert candidate_support(4, set())["reason_codes"] == [
        "insufficient_training_groups",
        "insufficient_scoring_support",
    ]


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


def test_profile_support_gates_are_one_immutable_release():
    from latency_fingerprinting.config import PROFILE_GATES as config_gates
    from latency_fingerprinting.profiles.policy_release import (
        PROFILE_GATES as policy_gates,
    )
    from latency_fingerprinting.profiles.policy_release import (
        passive_run_policy_payload,
    )

    original = passive_run_policy_payload()
    for gates in (config_gates, policy_gates):
        with pytest.raises(TypeError):
            gates["minimum_training_groups"] = 1
        with pytest.raises(TypeError):
            gates["minimum_feature_availability"]["numerator"] = 1
    assert config_gates is policy_gates
    editable = passive_run_policy_payload()
    editable["gates"]["minimum_training_groups"] = 1
    assert passive_run_policy_payload() == original
