"""Pixelated bundle-v2 identity, privacy, timing, and summary contracts."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from latency_fingerprinting.adapters import ingest_pixelated_v2
from latency_fingerprinting.adapters.pixelated_bundle_common import PixelatedBundleError
from latency_fingerprinting.models import ContextKey, PassiveWindowPhase

from .support import (
    VALID_V2_BUNDLE,
    copy_v2_bundle,
    ingest,
)


@pytest.mark.parametrize("field", ["telemetrySources", "measurementSupport"])
@pytest.mark.parametrize("value", [[], {}, None, True, 1, "invalid"])
def test_v2_manifest_support_values_raise_domain_errors(
    tmp_path: Path,
    context_v2: ContextKey,
    field: str,
    value: object,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    manifest_path = bundle / "bundle-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    key = next(iter(manifest[field]))
    manifest[field][key] = value
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match="support"):
        ingest(bundle, context_v2)


def test_v2_manifest_identity_and_privacy_are_enforced(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    manifest_path = bundle / "bundle-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["phase"] = "relief"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(PixelatedBundleError, match="phase disagrees"):
        ingest(bundle, context_v2)

    manifest["phase"] = "degraded"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    metadata_path = bundle / "run-metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["shareUrl"] = "https://private.test/join"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(PixelatedBundleError, match="must omit privacy field"):
        ingest(bundle, context_v2)


def test_v2_nested_metadata_privacy_fields_are_rejected(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    metadata_path = bundle / "run-metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["client"]["connection"] = {"shareUrl": "https://private.test/join"}
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match="shareUrl"):
        ingest(bundle, context_v2)


def test_bundle_schema_version_must_match_explicit_context(context_v2: ContextKey) -> None:
    context = context_v2.model_copy(
        update={"versions": {**context_v2.versions, "pixelatedBundleSchema": "1"}}
    )
    with pytest.raises(PixelatedBundleError, match="requires bundle schema 2"):
        ingest(VALID_V2_BUNDLE, context)


@pytest.mark.parametrize("declared_version", [None, "3"])
def test_bundle_schema_version_must_be_explicit_and_supported(
    context_v2: ContextKey,
    declared_version: str | None,
) -> None:
    versions = dict(context_v2.versions)
    if declared_version is None:
        versions.pop("pixelatedBundleSchema")
    else:
        versions["pixelatedBundleSchema"] = declared_version
    undeclared = context_v2.model_copy(update={"versions": versions})

    with pytest.raises(PixelatedBundleError, match="requires bundle schema 2"):
        ingest(VALID_V2_BUNDLE, undeclared)


def test_v2_bundle_cannot_be_downgraded_by_removing_manifest(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    (bundle / "bundle-manifest.json").unlink()
    (bundle / "engine-telemetry.csv").unlink()
    versions = dict(context_v2.versions)
    versions.pop("pixelatedBundleSchema")
    undeclared = context_v2.model_copy(update={"versions": versions})

    with pytest.raises(PixelatedBundleError, match="missing required files"):
        ingest(bundle, undeclared)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("required", False, "must declare required true"),
        ("mediaType", "text/plain", "requires media type"),
    ],
)
def test_v2_manifest_required_file_declarations_are_exact(
    tmp_path: Path,
    context_v2: ContextKey,
    field: str,
    value: object,
    message: str,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    manifest_path = bundle / "bundle-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    summary_entry = next(entry for entry in manifest["files"] if entry["name"] == "summary.json")
    summary_entry[field] = value
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match=message):
        ingest(bundle, context_v2)


def test_v2_manifest_rejects_unknown_required_files(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    manifest_path = bundle / "bundle-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"].append(
        {
            "name": "future-required.bin",
            "required": True,
            "mediaType": "application/octet-stream",
        }
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match="unsupported required file"):
        ingest(bundle, context_v2)


def test_bundle_workload_must_match_explicit_context(context_v2: ContextKey) -> None:
    incompatible = context_v2.model_copy(update={"workload_id": "different-workload"})
    with pytest.raises(PixelatedBundleError, match="workload identity disagrees"):
        ingest(VALID_V2_BUNDLE, incompatible)


def test_each_telemetry_timestamp_must_match_elapsed_time(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    telemetry_path = bundle / "stream-telemetry.csv"
    telemetry_path.write_text(
        telemetry_path.read_text(encoding="utf-8").replace(
            "2026-08-10T02:03:09.000Z,5000,",
            "2026-08-10T02:03:09.000Z,4000,",
        ),
        encoding="utf-8",
    )

    with pytest.raises(PixelatedBundleError, match="wall-clock and elapsed times disagree"):
        ingest(bundle, context_v2)


def test_event_timestamps_must_be_valid_and_match_elapsed_time(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    events_path = bundle / "stream-events.csv"
    events_path.write_text(
        events_path.read_text(encoding="utf-8").replace(
            "2026-08-10T02:03:04.000Z",
            "not-a-timestamp",
        ),
        encoding="utf-8",
    )
    with pytest.raises(PixelatedBundleError, match="must be an ISO 8601 timestamp"):
        ingest(bundle, context_v2)

    bundle = copy_v2_bundle(tmp_path, name="event-clock-mismatch")
    events_path = bundle / "stream-events.csv"
    with events_path.open("a", encoding="utf-8") as events_file:
        events_file.write(
            "2026-08-10T02:03:15.000Z,0,pixelated-sanitized-run-v2-001,"
            "anonymous-session-v2-001,research_recording_completed,\n"
        )
    summary_path = bundle / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["eventCount"] = 2
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    with pytest.raises(PixelatedBundleError, match="wall-clock and elapsed times disagree"):
        ingest(bundle, context_v2)


def test_v2_summary_available_counts_must_match_telemetry(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    summary_path = bundle / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["validity"]["sources"]["encoderPipeline"]["availableSampleCount"] = 999_999
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match="available sample count disagrees"):
        ingest(bundle, context_v2)


def test_engine_samples_must_align_with_browser_window(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    engine_path = bundle / "engine-telemetry.csv"
    engine_path.write_text(
        engine_path.read_text(encoding="utf-8").replace("2026-08-10", "2026-08-11"),
        encoding="utf-8",
    )

    with pytest.raises(PixelatedBundleError, match="outside the browser capture window"):
        ingest(bundle, context_v2)


def test_engine_and_encoder_samples_must_share_exact_poll_identities(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    engine_path = bundle / "engine-telemetry.csv"
    with engine_path.open(newline="", encoding="utf-8") as engine_file:
        rows = list(csv.DictReader(engine_file))
    headers = list(rows[0])
    for row in rows:
        if row["source"] != "encoder_pipeline":
            continue
        row["captured_at"] = row["captured_at"].replace(".000Z", ".500Z")
        row["elapsed_ms"] = str(int(row["elapsed_ms"]) + 500)
    with engine_path.open("w", newline="", encoding="utf-8") as engine_file:
        writer = csv.DictWriter(engine_file, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(PixelatedBundleError, match="poll identities must match exactly"):
        ingest(bundle, context_v2)


def test_v2_summary_invalidity_is_preserved_in_window(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    summary_path = bundle / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["validity"].update(
        {"isValid": False, "reasons": ["capture exporter marked the run invalid"]}
    )
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    window = ingest(bundle, context_v2)

    assert not window.validity.is_valid
    assert "producer_invalid" in window.validity.reason_codes


def test_v2_summary_duration_must_match_telemetry(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    summary_path = bundle / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["recording"]["durationMs"] = 1
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match="duration disagrees"):
        ingest(bundle, context_v2)


def test_v2_summary_duration_rejects_unrepresentable_json_integer(
    tmp_path: Path,
    context_v2: ContextKey,
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    summary_path = bundle / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["recording"]["durationMs"] = 10**400
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match="durationMs must be finite"):
        ingest(bundle, context_v2)


@pytest.mark.parametrize(
    ("manifest_phase", "window_phase"),
    [
        ("healthy", PassiveWindowPhase.BASELINE),
        ("degraded", PassiveWindowPhase.DEGRADED),
    ],
)
def test_v2_phase_contract_ingests_every_controlled_run_phase(
    tmp_path: Path,
    context_v2: ContextKey,
    manifest_phase: str,
    window_phase: PassiveWindowPhase,
) -> None:
    bundle = copy_v2_bundle(tmp_path, name=manifest_phase)
    original_run_id = "pixelated-sanitized-run-v2-001"
    run_id = f"pixelated-sanitized-run-v2-{manifest_phase}"
    for path in bundle.iterdir():
        path.write_text(
            path.read_text(encoding="utf-8").replace(original_run_id, run_id),
            encoding="utf-8",
        )
    manifest_path = bundle / "bundle-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["phase"] = manifest_phase
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    window = ingest_pixelated_v2(
        bundle,
        phase=window_phase,
        comparison_case_id="controlled-case-001",
        context=context_v2,
    )

    assert window.phase is window_phase
    assert window.run_id == run_id
    assert window.validity.is_valid


@pytest.mark.parametrize("edge", ["minimum", "maximum"])
def test_engine_window_alignment_handles_datetime_extremes(edge: str) -> None:
    from datetime import UTC, datetime, timedelta

    from latency_fingerprinting.adapters.pixelated_bundle import (
        validate_engine_window_alignment,
    )

    start = (
        datetime.min.replace(tzinfo=UTC)
        if edge == "minimum"
        else datetime.max.replace(tzinfo=UTC) - timedelta(seconds=2)
    )
    end = start + timedelta(seconds=2)
    rows = [{"captured_at": start.isoformat(), "elapsed_ms": "0"}]
    validate_engine_window_alignment(
        rows, started_at=start, ended_at=end, elapsed_start_ms=0, elapsed_end_ms=2000
    )


def test_support_validation_uses_the_same_boolean_cell_normalization() -> None:
    from latency_fingerprinting.adapters.pixelated_bundle import validity_reasons

    rows = [
        {"source": source, "available": " True "}
        for source in ("engine_runtime", "encoder_pipeline")
    ]
    assert (
        validity_reasons(
            {},
            {"telemetrySources": {row["source"]: "supported" for row in rows}},
            rows,
        )
        == []
    )


@pytest.mark.parametrize("kind", ["manifest", "summary"])
def test_v2_schema_versions_reject_float_equivalents(kind: str) -> None:
    from latency_fingerprinting.adapters.pixelated_bundle import (
        validate_manifest,
        validate_summary,
    )
    from latency_fingerprinting.models import PassiveWindowPhase

    with pytest.raises(PixelatedBundleError, match="schemaVersion 2"):
        if kind == "manifest":
            validate_manifest(
                {"schemaVersion": 2.0},
                {},
                comparison_case_id="case",
                phase=PassiveWindowPhase.DEGRADED,
                run_id="run",
            )
        else:
            validate_summary({"schemaVersion": 2.0}, [], telemetry_count=0, duration_ms=0)


@pytest.mark.parametrize("filename", ["bundle-manifest.json", "summary.json"])
@pytest.mark.parametrize("key", ["ENGINE_TOKEN", "rawPeerId", "username"])
def test_sanitized_bundle_rejects_private_nested_keys_in_manifest_and_summary(
    tmp_path: Path, context_v2: ContextKey, filename: str, key: str
) -> None:
    bundle = copy_v2_bundle(tmp_path)
    path = bundle / filename
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["extra"] = {"nested": [{key: "synthetic-secret-not-real"}]}
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PixelatedBundleError, match="privacy field"):
        ingest(bundle, context_v2)
