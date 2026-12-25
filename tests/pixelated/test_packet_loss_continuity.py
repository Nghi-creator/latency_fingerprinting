"""Packet-loss recovery validation against arrivals and stream continuity."""

import pytest

from latency_fingerprinting.adapters.pixelated_bundle_common import PixelatedBundleError
from latency_fingerprinting.adapters.pixelated_bundle_validation import (
    validate_packet_loss_continuity,
)


def row(lost: int, received: int, stream: str = "same") -> dict[str, str]:
    return {
        "packets_lost_total": str(lost),
        "packets_received_total": str(received),
        "packet_loss_stream_id": stream,
    }


def test_large_recovery_is_valid_when_supported_by_arrivals() -> None:
    assert validate_packet_loss_continuity([row(50, 100), row(1, 149)])


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([row(5, 100, " same")], "identity"),
        ([row(5, 100, "x" * 129)], "identity"),
        ([{**row(5, 100), "packets_received_total": "100 "}], "integer"),
        ([row(5, 2**53)], "safe integer"),
        ([row(50, 100), row(1, 128)], "exceeds"),
        ([row(5, 100), row(0, 150, "replaced")], "reset"),
        ([row(5, 100), row(0, 90)], "reset"),
        ([row(5, 100), {"packets_lost_total": "1"}], "identity"),
        ([row(5, 100), {**row(1, 104), "packets_received_total": ""}], "integer"),
    ],
)
def test_invalid_recovery_is_rejected(rows: list[dict[str, str]], reason: str) -> None:
    with pytest.raises(PixelatedBundleError, match=reason):
        validate_packet_loss_continuity(rows)


def test_historical_archive_is_not_claimed_to_have_guard_evidence() -> None:
    assert not validate_packet_loss_continuity([{"packets_lost_total": "50"}])
