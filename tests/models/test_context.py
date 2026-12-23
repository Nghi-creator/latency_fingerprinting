"""Current context identity and strict JSON fields."""

import pytest

from latency_fingerprinting.models import ContextKey

from .observation_cases import window_payload


def make_context(profile):
    d = window_payload()["context"]
    d["nominalStreamProfile"] = profile
    return ContextKey.model_validate(d)


def test_context_requires_nonempty_profile():
    with pytest.raises(ValueError):
        make_context({})


@pytest.mark.parametrize(
    "left,right", [(True, 1), (False, 0), ([True], [1]), ({"x": False}, {"x": 0})]
)
def test_context_identity_distinguishes_booleans_from_numbers(left, right):
    a, b = make_context({"setting": left}), make_context({"setting": right})
    assert not a.has_same_identity(b)
    assert not b.has_same_identity(a)


def test_context_identity_accepts_equivalent_numbers():
    a = make_context({"fps": 60, "nested": [1, {"x": 2}]})
    b = make_context({"nested": [1.0, {"x": 2.0}], "fps": 60.0})
    assert a.has_same_identity(b)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_context_rejects_nonfinite_values(value):
    with pytest.raises(ValueError):
        make_context({"layers": [{"bitrateKbps": value}]})


def test_context_rejects_unknown_fields():
    payload = make_context({"fps": 60}).model_dump()
    payload["undeclared_field"] = "not allowed"
    with pytest.raises(ValueError):
        ContextKey.model_validate(payload)
