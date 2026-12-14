"""The documented 1 ms inclusive comparison is stable across float boundaries."""

import pytest

from latency_fingerprinting.adapters.pixelated_bundle_common import PixelatedBundleError
from latency_fingerprinting.adapters.pixelated_bundle_v2 import _validate_source_sequence
from latency_fingerprinting.adapters.pixelated_measurement_samples import _timestamps


@pytest.mark.parametrize("consumer", ["browser", "engine"])
@pytest.mark.parametrize(
    "interval,accepted", [("001000", True), ("001001", False), ("000999", True)]
)
def test_wall_clock_boundary(consumer, interval, accepted):
    rows = [
        {"elapsed_ms": "200", "captured_at": "2026-01-01T00:00:00Z"},
        {"elapsed_ms": "1200", "captured_at": f"2026-01-01T00:00:01.{interval}Z"},
    ]

    def verify():
        if consumer == "browser":
            return _timestamps(rows, (2, 3), "stream-telemetry.csv")
        return _validate_source_sequence("engine_runtime", rows)

    if accepted:
        verify()
    else:
        with pytest.raises(PixelatedBundleError, match="wall-clock and elapsed times disagree"):
            verify()
