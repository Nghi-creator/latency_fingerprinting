"""Current distance arithmetic checked against independent numeric vectors."""

import json
from pathlib import Path

import pytest

from latency_fingerprinting.profile_matching import arithmetic

VECTORS = json.loads(
    (
        Path(__file__).resolve().parents[2] / "tests/data/design_vectors/profile-matching.json"
    ).read_bytes()
)


@pytest.mark.parametrize("case", VECTORS["numeric_cases"], ids=lambda c: c["case_id"])
def test_fraction_arithmetic_matches_preimplementation_literals(case):
    operation = getattr(
        arithmetic,
        dict(deviation="deviation", standardize="standardize", mean="mean", margin="margin")[
            case["operation"]
        ],
    )
    args = [case["values"]] if case["operation"] == "mean" else case["values"]
    if case["error"]:
        with pytest.raises(ValueError, match="^invalid_profile_match_arithmetic$"):
            operation(*args)
    else:
        assert operation(*args).hex() == case["expected_hex"]


@pytest.mark.parametrize("value", [True, "1", None, float("inf"), float("nan"), 10**1000])
def test_invalid_arithmetic_is_fixed(value):
    with pytest.raises(ValueError, match="^invalid_profile_match_arithmetic$"):
        arithmetic.deviation(value, 0.0)


@pytest.mark.parametrize("value", [[], [0.0] * 23, iter([0.0]), [-1.0]])
def test_mean_is_bounded_and_nonnegative(value):
    with pytest.raises(ValueError, match="^invalid_profile_match_arithmetic$"):
        arithmetic.mean(value)
