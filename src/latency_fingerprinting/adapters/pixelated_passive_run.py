"""Fixed recording-event windows; actual source intervals, never rounded or padded."""

from dataclasses import replace
from datetime import timedelta
from types import MappingProxyType

from ..calibration.passive_run import PassiveRun
from ..config import read_config
from ..json_io import decode_bounded_json, payload_hash
from ..models import (
    ContextKey,
    MetricSource,
    ObservationContext,
    PassiveWindowPhase,
    ProvenanceKind,
)
from ..profile_matching.policy_release import SCORING_FEATURES
from .pixelated_bundle_common import utc_datetime
from .pixelated_measurement_samples import load_pixelated_measurement_samples
from .pixelated_observation import _adopt_samples
from .pixelated_windows import _slice_support

METHOD_VERSION = "1.3.0"
TEMPORAL_CONTRACT = "recording_event_fixed_windows_v1"
PROTOCOL = read_config("passive_protocol.json")


def _ms(delta):
    return delta / timedelta(milliseconds=1)


def _recording_start(raw):
    if [event[0] for event in raw.recording_events] != [
        "research_warmup_started",
        "research_recording_started",
        "research_recording_completed",
    ]:
        raise ValueError("unique ordered warmup, recording start and completion required")
    warmup, start, completion = raw.recording_events
    w, s, e = (utc_datetime(event[1], source=event[0]) for event in (warmup, start, completion))
    duration = PROTOCOL["window_count"] * PROTOCOL["window_duration_ms"]
    details = [decode_bounded_json(event[2]) for event in (warmup, start, completion)]
    if not all(isinstance(item, dict) for item in details):
        raise ValueError("invalid recording event details")
    if (
        details[2].get("completionKind") != "automatic"
        or details[0].get("durationMs") != PROTOCOL["warmup_ms"]
        or details[1].get("durationMs") != duration
        or not PROTOCOL["warmup_ms"]
        <= _ms(s - w)
        <= PROTOCOL["warmup_ms"] + PROTOCOL["max_sample_gap_ms"]
        or not duration <= _ms(e - s) <= duration + PROTOCOL["max_finalize_delay_ms"]
    ):
        raise ValueError("recording events do not establish full protocol duration")
    # Older captures omit counts. One compute poll emits two paired CSV rows.
    for key, source in (
        ("sampleCount", MetricSource.BROWSER_WEBRTC),
        ("computeSampleCount", MetricSource.ENGINE_RUNTIME),
    ):
        if key in details[2]:
            count = details[2][key]
            if type(count) is not int or count != len(raw.available_source_rows[source]):
                raise ValueError(f"recording completion count disagrees with {source.value}")
    return s, e


def _validate_sample_times(times):
    """Check one source's real times for counts, gaps and complete run coverage."""
    duration = PROTOCOL["window_count"] * PROTOCOL["window_duration_ms"]
    size = PROTOCOL["window_duration_ms"]
    counts = [
        sum(i * size <= t < (i + 1) * size for t in times) for i in range(PROTOCOL["window_count"])
    ]
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    if (
        len(times) < PROTOCOL["min_samples_per_run"]
        or any(
            not PROTOCOL["min_samples_per_window"] <= n <= PROTOCOL["max_samples_per_window"]
            for n in counts
        )
        or any(not 0 < g <= PROTOCOL["max_sample_gap_ms"] for g in gaps)
        or not times
        or not 0 <= times[0] <= PROTOCOL["max_sample_gap_ms"]
        or not 0 < duration - times[-1] <= PROTOCOL["max_sample_gap_ms"]
    ):
        raise ValueError(f"source sample coverage rejected: total={len(times)}, windows={counts}")
    return counts


def inspect_fixed_window_coverage(raw):
    try:
        start, completion = _recording_start(raw)
    except ValueError as exc:
        return {"ready": False, "reason": str(exc), "sources": {}}
    duration = PROTOCOL["window_count"] * PROTOCOL["window_duration_ms"]
    size = PROTOCOL["window_duration_ms"]
    report = {}
    for source in MetricSource:
        series = next(s for s in raw.series.values() if s.source == source)
        available = set(raw.available_source_rows[source])
        times = [
            _ms(s.captured_at - start)
            for s in series.samples
            if s.source_row in available and 0 <= _ms(s.captured_at - start) < duration
        ]
        counts = [
            sum(i * size <= t < (i + 1) * size for t in times)
            for i in range(PROTOCOL["window_count"])
        ]
        reason = None
        if any(
            s.captured_at < start or s.captured_at > completion or s.source_row not in available
            for s in series.samples
        ):
            reason = "unavailable or out-of-recording source rows"
        else:
            try:
                _validate_sample_times(times)
            except ValueError as exc:
                reason = str(exc)
        report[source.value] = {
            "valid_rows": len(times),
            "window_rows": counts,
            "max_gap_ms": max(
                [b - a for a, b in zip(times, times[1:], strict=False)], default=None
            ),
            "coverage_accepted": reason is None,
            "reason": reason,
        }
    return {
        "ready": all(r["coverage_accepted"] for r in report.values())
        and not raw.adoption.invalid_reason_codes
        and not raw.private_acquisition,
        "sources": report,
        "reason": None,
    }


def ingest_pixelated_passive_run(
    bundle_path,
    *,
    context,
    phase,
    comparison_case_id=None,
    provenance=ProvenanceKind.CONTROLLED_REAL,
    confounder_codes=(),
):
    """Six nonoverlapping 10s intervals on the recording event clock.

    The UTC captured_at timestamps are unchanged. Derived elapsed coordinates use the
    common recording start, rather than each recorder's independently initialized offset.
    Metrics use the actual span of their own source within each interval; counter
    intervals crossing a boundary are not counted in either slice. No extrapolation.
    """
    if provenance not in {ProvenanceKind.CONTROLLED_REAL, ProvenanceKind.ORGANIC_REAL}:
        raise ValueError("real provenance required")
    if not isinstance(confounder_codes, (tuple, list)):
        raise ValueError("ordered confounder codes required")
    context = ContextKey.model_validate(context)
    data = context.model_dump(mode="json")
    marker = data["versions"].get("pixelatedTemporalContract")
    if marker not in (None, TEMPORAL_CONTRACT):
        raise ValueError("incompatible temporal contract")
    data["versions"]["pixelatedTemporalContract"] = TEMPORAL_CONTRACT
    context = ContextKey.model_validate(data)
    snapshot = ObservationContext.model_validate(context.model_dump(mode="json"))
    phase = PassiveWindowPhase(phase)
    raw = load_pixelated_measurement_samples(
        bundle_path,
        context=context,
        phase=phase,
        comparison_case_id=comparison_case_id,
        include_adoption_metadata=True,
        require_packet_evidence=True,
    )
    comparison_case_id = raw.comparison_case_id
    if raw.private_acquisition or raw.adoption.invalid_reason_codes:
        raise ValueError("producer capture is not valid for protocol adoption")
    start, completed = _recording_start(raw)
    duration = PROTOCOL["window_count"] * PROTOCOL["window_duration_ms"]
    normalized = {}
    for name, series in raw.series.items():
        if any(
            sample.captured_at < start or sample.captured_at > completed
            for sample in series.samples
        ):
            raise ValueError("source sample outside recorded interval")
        normalized[name] = replace(
            series,
            samples=tuple(
                sample.model_copy(update={"elapsed_ms": _ms(sample.captured_at - start)})
                for sample in series.samples
                if _ms(sample.captured_at - start) < duration
            ),
        )
    for source in MetricSource:
        series = next(s for s in normalized.values() if s.source == source)
        available = set(raw.available_source_rows[source])
        if any(s.source_row not in available for s in series.samples):
            raise ValueError(f"{source.value}: unavailable source row")
        try:
            _validate_sample_times([s.elapsed_ms for s in series.samples])
        except ValueError as exc:
            raise ValueError(f"{source.value}: {exc}") from None
    windows = []
    size = PROTOCOL["window_duration_ms"]
    for i in range(PROTOCOL["window_count"]):
        lo, hi = i * size, (i + 1) * size
        series = {
            name: replace(s, samples=tuple(x for x in s.samples if lo <= x.elapsed_ms < hi))
            for name, s in normalized.items()
        }
        support, reasons = _slice_support(raw, series)
        sliced = replace(
            raw,
            started_at=start + timedelta(milliseconds=lo),
            ended_at=start + timedelta(milliseconds=hi),
            elapsed_start_ms=lo,
            elapsed_end_ms=hi,
            series=MappingProxyType(series),
            adoption=replace(
                raw.adoption, sources=MappingProxyType(support), invalid_reason_codes=tuple(reasons)
            ),
        )
        identity = payload_hash(
            dict(
                source_hash="sha256:" + raw.checksum,
                method_version=METHOD_VERSION,
                bounds=[lo, hi],
                context=snapshot.model_dump(mode="json"),
                phase=phase.value,
                comparison_case_id=comparison_case_id,
                provenance=str(provenance),
                confounder_codes=list(confounder_codes),
            )
        )
        window = _adopt_samples(
            sliced,
            snapshot,
            phase,
            comparison_case_id,
            provenance,
            tuple(confounder_codes),
            window_id="pixelated-fixed-" + identity[7:],
            method_version=METHOD_VERSION,
            source_local=True,
        )
        if not window.validity.is_valid or any(
            name not in window.measurements
            or window.measurements[name].summary.status.value != "complete"
            for name in SCORING_FEATURES
        ):
            raise ValueError("required scoring metric incomplete")
        windows.append(window)
    return PassiveRun(schema_version="passive-calibration-run-v1", windows=tuple(windows))
