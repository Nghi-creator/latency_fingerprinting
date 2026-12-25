"""Bounded raw sample extraction without rate, total or gauge aggregation."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import MappingProxyType

from ..config import read_config
from ..measurement.metric_registry import CANONICAL_METRIC_REGISTRY
from ..models import (
    ContextKey,
    MeasurementSample,
    MetricDefinition,
    MetricSource,
    PassiveWindowPhase,
)
from .pixelated_adoption_metadata import PixelatedAdoptionMetadata, _available, adoption_metadata
from .pixelated_bundle import (
    ENGINE_TELEMETRY_COLUMNS,
    V2_REQUIRED_FILES,
    engine_effective_settings,
    validate_engine_rows,
    validate_engine_window_alignment,
    validate_event_privacy,
    validate_manifest,
    validate_metadata_privacy,
    validate_summary,
    validity_reasons,
)
from .pixelated_bundle_common import (
    PixelatedBundleError,
    finite_number,
    interval_clocks_agree,
    utc_datetime,
)
from .pixelated_bundle_contract import (
    EVENT_COLUMNS,
    READABLE_FILES,
    TELEMETRY_COLUMNS,
    validate_metadata,
)
from .pixelated_bundle_io import bundle_checksum, csv_rows, json_object, read_bundle
from .pixelated_bundle_validation import (
    validate_cross_file_identity,
    validate_dropped_frame_continuity,
    validate_packet_loss_continuity,
)


@dataclass(frozen=True, slots=True)
class MetricSampleSeries:
    """Source identity and ordered raw evidence for one registered output."""

    metric_name: str
    source: MetricSource
    source_file: str
    samples: tuple[MeasurementSample, ...]
    missing_reason: str | None = None


@dataclass(frozen=True, slots=True)
class PixelatedMeasurementSamples:
    """One parsed bundle, with shared sample tuples for rate/total definitions."""

    registry_version: str
    checksum: str
    started_at: datetime
    ended_at: datetime
    elapsed_start_ms: float
    elapsed_end_ms: float
    series: Mapping[str, MetricSampleSeries]
    clock_provenance: str = "wall_clock_derived_elapsed"
    warnings: tuple[str, ...] = (
        "Exported elapsed timestamps are wall-clock-derived; monotonic capture is unverified.",
    )
    source_local_phase_json: bytes | None = None
    adoption: PixelatedAdoptionMetadata | None = None
    available_source_rows: Mapping[MetricSource, tuple[int, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    private_acquisition: bool = False
    recording_events: tuple[tuple[str, str, str], ...] = ()
    comparison_case_id: str | None = None


def _source_file(source: MetricSource) -> str:
    return (
        "stream-telemetry.csv" if source is MetricSource.BROWSER_WEBRTC else "engine-telemetry.csv"
    )


def _timestamps(
    rows: Sequence[Mapping[str, str]], indices: Sequence[int], source_file: str
) -> tuple[tuple[float, datetime], ...]:
    times: list[tuple[float, datetime]] = []
    for row, index in zip(rows, indices, strict=True):
        label = f"{source_file} row {index}"
        elapsed = finite_number(row["elapsed_ms"], source=f"{label} elapsed_ms")
        timestamp = utc_datetime(row["captured_at"], source=f"{label} captured_at")
        if elapsed < 0:
            raise PixelatedBundleError(f"{label} elapsed_ms cannot be negative")
        if times:
            if elapsed <= times[-1][0]:
                raise PixelatedBundleError(f"{label} elapsed_ms must be strictly increasing")
            if timestamp <= times[-1][1]:
                raise PixelatedBundleError(f"{label} captured_at must be strictly increasing")
            if not interval_clocks_agree(
                timestamp - times[0][1],
                rows[0]["elapsed_ms"],
                row["elapsed_ms"],
                relative_tolerance="0.000001",
            ):
                raise PixelatedBundleError(f"{label} wall-clock and elapsed times disagree")
        times.append((elapsed, timestamp))
    return tuple(times)


def _samples(
    definition: MetricDefinition,
    rows: Sequence[Mapping[str, str]],
    indices: Sequence[int],
    times: Sequence[tuple[float, datetime]],
    measurement_support: Mapping[str, str],
) -> tuple[MeasurementSample, ...]:
    raw_field = definition.raw_fields[0]
    head, *tail = raw_field.split("_")
    support_key = f"{definition.source}.{head}{''.join(word.capitalize() for word in tail)}"
    support = measurement_support.get(support_key)
    source_file = _source_file(definition.source)
    samples = []
    for row, index, (elapsed, timestamp) in zip(rows, indices, times, strict=True):
        available = True
        missing = None
        rejected = None
        value = None
        label = f"{source_file} row {index} {raw_field}"
        if support in {"unsupported", "unavailable"}:
            available = False
            missing = f"{label}: metric is declared {support}"
        elif definition.source is MetricSource.BROWSER_WEBRTC:
            if (
                row["status"] != "playing"
                or row["connection_state"] != "connected"
                or row["ice_connection_state"] not in {"connected", "completed"}
                or row["last_engine_error"].strip()
            ):
                available = False
                missing = f"{label}: browser source is inactive, disconnected or has an error"
        elif row["available"].strip().lower() != "true":
            available = False
            missing = f"{label}: source row is unavailable"
        if available:
            raw = (row.get(raw_field) or "").strip()
            if not raw:
                if definition.source is MetricSource.BROWSER_WEBRTC:
                    missing = f"{label}: source field is missing"
                else:
                    rejected = f"{label}: available source row is missing a required numeric cell"
            else:
                try:
                    value = finite_number(raw, source=label)
                except PixelatedBundleError:
                    rejected = f"{label}: value must be finite and numeric"
                else:
                    if definition.non_negative and value < 0:
                        value = None
                        rejected = f"{label}: value cannot be negative"
        samples.append(
            MeasurementSample(
                elapsed_ms=elapsed,
                captured_at=timestamp,
                value=value,
                available=available,
                source_row=index,
                missing_reason=missing,
                rejection_reason=rejected,
            )
        )
    return tuple(samples)


def _validate_fixed_configuration(metadata, manifest):
    # Historical v2 exports can predate runConfiguration. When supplied, it
    # must agree with the native receiver and the validated manifest.
    if "runConfiguration" not in metadata:
        return
    config = metadata["runConfiguration"]
    protocol = read_config("passive_protocol.json")
    if (
        not isinstance(config, dict)
        or config.get("audioMuted") is not True
        or type(config.get("audioVolume")) not in (int, float)
        or config["audioVolume"] != 0
        or config.get("warmupDurationMs") != protocol["warmup_ms"]
        or config.get("recordingDurationMs")
        != protocol["window_count"] * protocol["window_duration_ms"]
        or config.get("phase") != manifest["phase"]
        or config.get("streamProfileId") != metadata["streamProfile"]["id"]
        or config.get("interventionLabel", "none") != "none"
    ):
        raise PixelatedBundleError("run configuration disagrees with fixed passive capture")


def load_pixelated_measurement_samples(
    bundle_path: Path,
    *,
    phase: PassiveWindowPhase,
    comparison_case_id: str | None,
    context: ContextKey,
    include_adoption_metadata: bool = False,
    require_packet_evidence: bool = False,
    inspection_only: bool = False,
) -> PixelatedMeasurementSamples:
    """Validate the existing bundle envelope and extract canonical raw evidence once.

    Invalid identity/clock/file contracts raise PixelatedBundleError. Numeric metric
    cells become missing/rejected sample evidence. No P0 aggregation is invoked.
    """

    if comparison_case_id is not None and not comparison_case_id.strip():
        raise PixelatedBundleError("comparison_case_id cannot be empty")
    files = read_bundle(
        bundle_path, readable_files=READABLE_FILES, required_files=V2_REQUIRED_FILES
    )
    metadata = json_object(files, "run-metadata.json")
    summary = json_object(files, "summary.json")
    manifest = json_object(files, "bundle-manifest.json")
    if comparison_case_id is None:
        declared_case = manifest.get("comparisonCaseId")
        if not isinstance(declared_case, str) or not declared_case.strip():
            raise PixelatedBundleError("bundle manifest comparison identity is missing")
        comparison_case_id = declared_case
    if context.versions.get("pixelatedBundleSchema") != "2":
        raise PixelatedBundleError("current passive ingestion requires bundle schema 2")
    browser_rows = csv_rows(files, "stream-telemetry.csv", TELEMETRY_COLUMNS)
    events = csv_rows(files, "stream-events.csv", EVENT_COLUMNS)
    if not browser_rows:
        raise PixelatedBundleError("stream-telemetry.csv requires at least one data row")
    run_id, session_id, workload_id, player_mode, settings = validate_metadata(metadata)
    if workload_id != context.workload_id:
        raise PixelatedBundleError(
            "run-metadata.json workload identity disagrees with the explicit context"
        )
    validate_cross_file_identity(
        summary,
        browser_rows,
        events,
        run_id=run_id,
        session_id=session_id,
        workload_id=workload_id,
        player_mode=player_mode,
    )
    packet_warning = (
        "Historical archive lacks packet receipt and stream continuity evidence; "
        "not qualified under the packet-loss consistency gate."
    )
    try:
        packet_loss_verified = validate_packet_loss_continuity(browser_rows)
    except PixelatedBundleError as exc:
        if not inspection_only or require_packet_evidence:
            raise
        # Preserve timing diagnostics. The CLI separately attempts strict adoption.
        packet_loss_verified = False
        packet_warning = str(exc)
    if require_packet_evidence and not packet_loss_verified:
        raise PixelatedBundleError("missing packet evidence for fixed run")
    browser_indices = tuple(range(2, len(browser_rows) + 2))
    browser_times = _timestamps(browser_rows, browser_indices, "stream-telemetry.csv")
    elapsed_start, started_at = browser_times[0]
    elapsed_end, ended_at = browser_times[-1]
    duration_ms = (ended_at - started_at).total_seconds() * 1000
    if duration_ms <= 0:
        raise PixelatedBundleError("telemetry window duration must be greater than zero")
    source_rows: dict[MetricSource, list[dict[str, str]]] = {
        MetricSource.BROWSER_WEBRTC: browser_rows,
        MetricSource.ENGINE_RUNTIME: [],
        MetricSource.ENCODER_PIPELINE: [],
    }
    source_indices: dict[MetricSource, tuple[int, ...]] = {
        MetricSource.BROWSER_WEBRTC: browser_indices,
        MetricSource.ENGINE_RUNTIME: (),
        MetricSource.ENCODER_PIPELINE: (),
    }
    source_times = {MetricSource.BROWSER_WEBRTC: browser_times}
    validate_metadata_privacy(metadata)
    validate_manifest(
        manifest, files, comparison_case_id=comparison_case_id, phase=phase, run_id=run_id
    )
    validate_event_privacy(events)
    engine_rows = csv_rows(files, "engine-telemetry.csv", ENGINE_TELEMETRY_COLUMNS)
    for source in (MetricSource.ENGINE_RUNTIME, MetricSource.ENCODER_PIPELINE):
        selected = [
            (index, row)
            for index, row in enumerate(engine_rows, start=2)
            if row["source"] == source
        ]
        source_rows[source] = [row for _, row in selected]
        source_indices[source] = tuple(index for index, _ in selected)
        source_times[source] = _timestamps(
            source_rows[source], source_indices[source], "engine-telemetry.csv"
        )
    validate_engine_rows(
        engine_rows,
        run_id=run_id,
        session_id=session_id,
        workload_id=workload_id,
        allow_empty=metadata.get("scenario") == "browser_only_baseline",
    )
    if require_packet_evidence:
        _validate_fixed_configuration(metadata, manifest)
        validate_dropped_frame_continuity(browser_rows, field="frames_dropped")
        validate_dropped_frame_continuity(
            source_rows[MetricSource.ENCODER_PIPELINE], field="frames_dropped_total"
        )
    settings.update(engine_effective_settings(engine_rows))
    validate_engine_window_alignment(
        engine_rows,
        started_at=started_at,
        ended_at=ended_at,
        elapsed_start_ms=elapsed_start,
        elapsed_end_ms=elapsed_end,
    )
    validate_summary(
        summary, engine_rows, telemetry_count=len(browser_rows), duration_ms=duration_ms
    )
    # Also cross-check declared source support against actual availability.
    validity_reasons(metadata, manifest, engine_rows)
    series: dict[str, MetricSampleSeries] = {}
    cache: dict[tuple[MetricSource, tuple[str, ...], bool], tuple[MeasurementSample, ...]] = {}
    for definition in CANONICAL_METRIC_REGISTRY.definitions:
        source = definition.source
        key = (source, definition.raw_fields, definition.non_negative)
        if key not in cache:
            cache[key] = _samples(
                definition,
                source_rows[source],
                source_indices[source],
                source_times.get(source, ()),
                manifest["measurementSupport"],
            )
        series[definition.name] = MetricSampleSeries(
            metric_name=definition.name,
            source=source,
            source_file=_source_file(source),
            samples=cache[key],
            missing_reason="source has no supplied rows" if not source_rows[source] else None,
        )
    return PixelatedMeasurementSamples(
        comparison_case_id=comparison_case_id,
        warnings=(
            "Exported elapsed timestamps are wall-clock-derived; monotonic capture is unverified.",
            *(() if packet_loss_verified else (packet_warning,)),
        ),
        private_acquisition="privateHealthyAcquisition" in manifest,
        recording_events=tuple(
            (row["event"], row["captured_at"], row["details_json"])
            for row in events
            if row["event"]
            in {
                "research_warmup_started",
                "research_recording_started",
                "research_recording_completed",
                "research_run_cancelled",
                "research_run_invalidated",
                "connection_failed",
                "connection_disconnected",
                "engine_error",
            }
        ),
        source_local_phase_json=json.dumps(
            manifest["sourceLocalPhase"], sort_keys=True, allow_nan=False
        ).encode()
        if "sourceLocalPhase" in manifest
        else None,
        registry_version=CANONICAL_METRIC_REGISTRY.registry_version,
        checksum=bundle_checksum(files),
        started_at=started_at,
        ended_at=ended_at,
        elapsed_start_ms=elapsed_start,
        elapsed_end_ms=elapsed_end,
        series=MappingProxyType(series),
        available_source_rows=MappingProxyType(
            {
                source: tuple(
                    index
                    for index, row in zip(source_indices[source], rows, strict=True)
                    if _available(row, source)
                )
                for source, rows in source_rows.items()
            }
        ),
        adoption=adoption_metadata(
            run_id=run_id,
            metadata=metadata,
            summary=summary,
            manifest=manifest,
            settings=settings,
            source_rows=source_rows,
            events=events,
        )
        if include_adoption_metadata
        else None,
    )


__all__ = [
    "MetricSampleSeries",
    "PixelatedMeasurementSamples",
    "load_pixelated_measurement_samples",
]
