"""Cross-file identity and stream-sequence validation for Pixelated bundles."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from .pixelated_bundle_common import PixelatedBundleError, finite_number, utc_datetime

FORMAL_CAPTURE_EVENTS = frozenset(
    {
        "research_recording_completed",
        "research_recording_started",
        "research_run_cancelled",
        "research_run_invalidated",
        "research_warmup_started",
    }
)


PACKET_LOSS_EVIDENCE_FIELDS = frozenset({"packets_received_total", "packet_loss_stream_id"})


def validate_packet_loss_continuity(rows: Sequence[Mapping[str, str]]) -> bool:
    """Check every adjacent pair, including transitions between analysis windows.

    Historical archives without either field are readable but lack this evidence.
    Once either field is present, both must be present and valid in every row.
    """
    if not rows or not any(PACKET_LOSS_EVIDENCE_FIELDS & row.keys() for row in rows):
        return False
    prior: tuple[str, int, int] | None = None
    for index, row in enumerate(rows, start=2):
        label = f"packet evidence at stream-telemetry.csv row {index}"
        stream_id = row.get("packet_loss_stream_id", "")
        if not stream_id or stream_id != stream_id.strip() or len(stream_id) > 128:
            raise PixelatedBundleError(
                f"{label}: packet-loss stream identity is missing or invalid"
            )
        counters = []
        for field in ("packets_received_total", "packets_lost_total"):
            raw = row.get(field, "")
            if not raw.isascii() or not raw.isdecimal() or len(raw) > 16:
                raise PixelatedBundleError(f"{label}: {field} must be a non-negative integer")
            count = int(raw)
            if count > 2**53 - 1:
                raise PixelatedBundleError(f"{label}: {field} exceeds the safe integer range")
            counters.append(count)
        received, lost = counters
        if prior is not None:
            prior_id, prior_received, prior_lost = prior
            if stream_id != prior_id or received < prior_received:
                raise PixelatedBundleError(f"{label}: packet-loss stream or receive counter reset")
            if prior_lost - lost > received - prior_received:
                raise PixelatedBundleError(
                    f"{label}: packet-loss recovery exceeds received packets"
                )
        prior = stream_id, received, lost
    return True


def validate_dropped_frame_continuity(rows: Sequence[Mapping[str, str]], *, field: str) -> None:
    """Reject noninteger counts and resets across the whole fixed run, before slicing."""
    previous: int | None = None
    for index, row in enumerate(rows, start=1):
        raw = row.get(field, "")
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 16:
            raise PixelatedBundleError(f"{field} sample {index}: expected a non-negative integer")
        count = int(raw)
        if count > 2**53 - 1:
            raise PixelatedBundleError(f"{field} sample {index}: exceeds the safe integer range")
        if previous is not None and count < previous:
            raise PixelatedBundleError(f"{field} sample {index}: counter reset")
        previous = count


def validate_cross_file_identity(
    summary: Mapping[str, Any],
    telemetry_rows: Sequence[Mapping[str, str]],
    event_rows: Sequence[Mapping[str, str]],
    *,
    run_id: str,
    session_id: str,
    workload_id: str,
    player_mode: str,
) -> None:
    if summary.get("runId") != run_id or summary.get("sessionId") != session_id:
        raise PixelatedBundleError("summary.json run/session identity disagrees with metadata")
    recording = summary.get("recording")
    if not isinstance(recording, dict):
        raise PixelatedBundleError("summary.json requires object 'recording'")
    if type(recording.get("sampleCount")) is not int or recording["sampleCount"] != len(
        telemetry_rows
    ):
        raise PixelatedBundleError("summary.json sample count disagrees with telemetry")
    final_session_event_count = sum(row.get("session_id") == session_id for row in event_rows)
    if type(summary.get("eventCount")) is not int or (
        summary["eventCount"] != final_session_event_count
    ):
        raise PixelatedBundleError("summary.json event count disagrees with events")

    for index, row in enumerate(telemetry_rows, start=2):
        if row.get("session_id") != session_id:
            raise PixelatedBundleError(
                f"stream-telemetry.csv row {index} session_id disagrees with metadata"
            )
        if row.get("game_id") != workload_id:
            raise PixelatedBundleError(
                f"stream-telemetry.csv row {index} workload disagrees with metadata"
            )
        if row.get("player_mode") != player_mode:
            raise PixelatedBundleError(
                f"stream-telemetry.csv row {index} player mode disagrees with metadata"
            )

    final_session_seen = False
    previous_elapsed: float | None = None
    previous_timestamp: datetime | None = None
    first_elapsed: float | None = None
    first_timestamp: datetime | None = None
    for index, row in enumerate(event_rows, start=2):
        if row.get("run_id") != run_id:
            raise PixelatedBundleError(
                f"stream-events.csv row {index} run_id disagrees with metadata"
            )
        elapsed = finite_number(
            row.get("elapsed_ms", ""),
            source=f"stream-events.csv row {index} elapsed_ms",
        )
        if elapsed < 0 or (previous_elapsed is not None and elapsed < previous_elapsed):
            raise PixelatedBundleError(
                "stream-events.csv elapsed_ms must be non-negative and monotonic"
            )
        timestamp = utc_datetime(
            row.get("captured_at", ""),
            source=f"stream-events.csv row {index} captured_at",
        )
        if previous_timestamp is not None and timestamp < previous_timestamp:
            raise PixelatedBundleError("stream-events.csv captured_at must be monotonic")
        if first_elapsed is None or first_timestamp is None:
            first_elapsed = elapsed
            first_timestamp = timestamp
        wall_elapsed_s = (timestamp - first_timestamp).total_seconds()
        declared_elapsed_s = (elapsed - first_elapsed) / 1000
        if not math.isclose(wall_elapsed_s, declared_elapsed_s, rel_tol=1e-6, abs_tol=0.001):
            raise PixelatedBundleError(
                f"stream-events.csv row {index} wall-clock and elapsed times disagree"
            )
        previous_elapsed = elapsed
        previous_timestamp = timestamp
        row_session_id = row.get("session_id")
        if row_session_id == session_id:
            final_session_seen = True
            continue
        if row.get("event") in FORMAL_CAPTURE_EVENTS:
            raise PixelatedBundleError(
                f"stream-events.csv row {index} formal capture event "
                "disagrees with metadata session"
            )
        if final_session_seen:
            raise PixelatedBundleError(
                f"stream-events.csv row {index} switches away from metadata session"
            )
    if event_rows and not final_session_seen:
        raise PixelatedBundleError("stream-events.csv never binds to the metadata session")


def validity_reasons(
    telemetry_rows: Sequence[Mapping[str, str]],
    event_rows: Sequence[Mapping[str, str]],
) -> list[str]:
    reasons: list[str] = []
    if any(row.get("status") != "playing" for row in telemetry_rows):
        reasons.append("telemetry window includes inactive playback")
    if any(row.get("connection_state") != "connected" for row in telemetry_rows):
        reasons.append("telemetry window includes a non-connected peer state")
    if any(
        row.get("ice_connection_state") not in {"connected", "completed"} for row in telemetry_rows
    ):
        reasons.append("telemetry window includes an unusable ICE state")
    if any((row.get("last_engine_error") or "").strip() for row in telemetry_rows):
        reasons.append("telemetry window includes an engine error")
    events = {row.get("event") for row in event_rows}
    if "connection_disconnected" in events:
        reasons.append("window includes a connection-disconnected event")
    if "engine_error" in events:
        reasons.append("window includes an engine-error event")
    return reasons


__all__ = [
    "validate_cross_file_identity",
    "validity_reasons",
]
