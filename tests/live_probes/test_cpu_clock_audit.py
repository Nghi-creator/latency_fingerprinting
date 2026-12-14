"""Clock diagnostics must never substitute sample brackets for clock accuracy."""

import pytest

from latency_fingerprinting.live_probes.cpu_clock_audit import audit_cpu_clock


def test_discrepancy_is_reported_exactly_without_clamping_or_qualification():
    result = audit_cpu_clock([[0, 10, 0], [100, 110, 111]])
    assert result["state"] == "discrepancy_observed"
    assert result["discrepancies"] == [
        dict(interval=1, cpu_delta_ns=111, elapsed_upper_ns=110, excess_ns=1)
    ]
    assert result["accounted_percent"]["lower"] == dict(numerator="1110", denominator="11")
    assert result["clock_accuracy_bound_ns"] is None
    assert result["physical_utilization_qualified"] is False


def test_consistency_does_not_establish_a_clock_error_bound():
    result = audit_cpu_clock([[0, 10, 0], [100, 110, 50]])
    assert result["state"] == "no_discrepancy_observed"
    assert result["physical_utilization_qualified"] is False
    assert result["accounted_percent"]["upper"] == dict(numerator="500", denominator="9")


def test_zero_is_measured_zero():
    assert (
        audit_cpu_clock([[0, 10, 7], [100, 110, 7]])["accounted_percent"]["lower"]["numerator"]
        == "0"
    )


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [[0, 1, 0]],
        [[0, 1, 0]] * 193,
        [[0, 10, 0], [9, 20, 1]],
        [[0, 10, 2], [20, 30, 1]],
        [[0, 10, None], [20, 30, 1]],
        [[False, 10, 0], [20, 30, 1]],
        [[0, 10, 0], [20, 30, -1]],
        [[0, 10, 0, 1], [20, 30, 1]],
        [[0, 10, 0], [10, 20, 1]],
        [[0, 10, 0], [20, 30, 1.0]],
    ],
)
def test_invalid_or_missing_clock_evidence_is_rejected(rows):
    with pytest.raises(ValueError):
        audit_cpu_clock(rows)
