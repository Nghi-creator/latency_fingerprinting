"""Test-only timing fixtures, not empirical research evidence."""

import csv
import json
from datetime import UTC, datetime, timedelta

import pytest

from latency_fingerprinting.adapters.pixelated_passive_run import (
    _validate_sample_times,
    ingest_pixelated_passive_run,
)
from latency_fingerprinting.calibration.passive_run import PassiveRun, feature_values
from latency_fingerprinting.cli import main
from latency_fingerprinting.json_io import canonical_json
from latency_fingerprinting.profile_matching.policy_release import SCORING_FEATURES

from .support import copy_v2_bundle, write_tar


def _times():
    return list(range(250, 60000, 1000))


def test_fixed_bins_count_real_rows_and_allow_boundary_jitter():
    # A sample crossing the boundary creates 9 + 11, not a missing row.
    times = _times()
    times[9] = 10000
    # The first interval would be 1750ms if the previous time were unchanged.
    times[8] = 8750
    assert _validate_sample_times(times) == [9, 11, 10, 10, 10, 10]
    with pytest.raises(ValueError, match="total=59"):
        _validate_sample_times(times[:-1])
    with pytest.raises(ValueError):
        _validate_sample_times(times[:3] + [10000 + j * 500 for j in range(17)] + times[20:])
    with pytest.raises(ValueError):
        _validate_sample_times(_times()[:5] + [5851] + _times()[6:])  # gap exceeds 1500ms


def _read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def _write(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _fixture(tmp_path, *, short=False):
    bundle = copy_v2_bundle(tmp_path)
    start = datetime(2026, 8, 10, 2, 3, 4, tzinfo=UTC)

    def at(ms):
        return (
            (start + timedelta(milliseconds=ms))
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )

    bpath = bundle / "stream-telemetry.csv"
    epath = bundle / "engine-telemetry.csv"
    bseed = _read(bpath)[0]
    eseeds = _read(epath)[:2]
    btimes = _times()
    etimes = list(range(500, 60000, 1000))[:-1] if short else list(range(500, 60000, 1000))
    browser = [
        dict(
            bseed,
            captured_at=at(t),
            elapsed_ms=t,
            frames_decoded=100 + i * 60,
            frames_dropped=i,
            packets_lost_total=i,
            packets_received_total=100 + i * 10,
            packet_loss_stream_id="synthetic-stream",
            packets_lost_delta=1,
            freeze_count=i,
            freeze_duration_total_ms=i * 10,
            key_frames_decoded=i + 1,
        )
        for i, t in enumerate(btimes)
    ]
    engine = []
    for i, t in enumerate(etimes):
        engine += [
            dict(
                seed,
                captured_at=at(t),
                elapsed_ms=t - 100,
                **(
                    {
                        "frames_in_total": 100 + i * 60,
                        "frames_out_total": 98 + i * 59,
                        "frames_dropped_total": i + 1,
                    }
                    if seed["source"] == "encoder_pipeline"
                    else {}
                ),
            )
            for seed in eseeds
        ]
    _write(bpath, browser)
    _write(epath, engine)
    events = [
        dict(
            captured_at=at(t),
            elapsed_ms=t + 15000,
            run_id=eseeds[0]["run_id"],
            session_id=bseed["session_id"],
            event=name,
            details_json=json.dumps(details),
        )
        for t, name, details in [
            (-15000, "research_warmup_started", {"durationMs": 15000}),
            (0, "research_recording_started", {"durationMs": 60000}),
            (60000, "research_recording_completed", {"completionKind": "automatic"}),
        ]
    ]
    _write(bundle / "stream-events.csv", events)
    summary = json.loads((bundle / "summary.json").read_text())
    summary["eventCount"] = 3
    summary["recording"] = {"durationMs": 59000, "sampleCount": 60}
    for name, n in [
        ("browserWebrtc", 60),
        ("engineRuntime", len(etimes)),
        ("encoderPipeline", len(etimes)),
    ]:
        summary["validity"]["sources"][name] = {"sampleCount": n, "availableSampleCount": n}
    (bundle / "summary.json").write_text(json.dumps(summary))
    return bundle


def test_real_shape_fixture_adopts_six_windows_without_boundary_anchors(tmp_path, context_v2):
    bundle = _fixture(tmp_path)
    archive = tmp_path / "fixture.tar"
    write_tar(bundle, archive)
    before = archive.read_bytes()
    run = ingest_pixelated_passive_run(
        archive, context=context_v2, phase="degraded", comparison_case_id="controlled-case-001"
    )
    assert len(run.windows) == 6
    assert [w.clock.elapsed_start_ms for w in run.windows] == [0, 10000, 20000, 30000, 40000, 50000]
    assert all(w.clock.duration_ms == 10000 for w in run.windows)
    assert all(feature_values(run)[n] is not None for n in SCORING_FEATURES)
    assert run.windows[0].measurements["host.game_cpu_percent"].summary.window_start_ms == 500
    assert run.windows[0].measurements["client.frames_decoded_rate_fps"].summary.value == 60
    assert PassiveRun.model_validate_json(canonical_json(run)) == run
    ctx = tmp_path / "context.json"
    ctx.write_text(canonical_json(context_v2))
    dest = tmp_path / "run.json"
    assert (
        main(
            [
                "ingest-pixelated-run",
                "--bundle",
                str(archive),
                "--context",
                str(ctx),
                "--phase",
                "degraded",
                "--output",
                str(dest),
            ]
        )
        == 0
    )
    assert PassiveRun.model_validate_json(dest.read_text()) == run
    # A supplied legacy identity still must match the manifest.
    with pytest.raises(ValueError, match="comparison case disagrees"):
        ingest_pixelated_passive_run(
            archive, context=context_v2, phase="degraded", comparison_case_id="wrong-case"
        )
    assert archive.read_bytes() == before


def test_missing_final_engine_row_rejected(tmp_path, context_v2):
    bundle = _fixture(tmp_path, short=True)
    with pytest.raises(ValueError, match="engine_runtime.*total=59"):
        ingest_pixelated_passive_run(
            bundle, context=context_v2, phase="degraded", comparison_case_id="controlled-case-001"
        )


@pytest.mark.parametrize(
    "change",
    [
        {"packet_loss_stream_id": "other"},
        {"packets_received_total": "0"},
        {"packets_received_total": ""},
        {"packets_received_total": "190", "packets_lost_total": "8"},
        {"packets_received_total": "200.5"},
    ],
)
def test_packet_evidence_across_window_boundary(tmp_path, context_v2, change):
    bundle = _fixture(tmp_path)
    path = bundle / "stream-telemetry.csv"
    rows = _read(path)
    rows[10].update(change)
    _write(path, rows)
    with pytest.raises(ValueError, match="packet evidence"):
        ingest_pixelated_passive_run(bundle, context=context_v2, phase="degraded")


def test_compatibility_groups_partition_identical_synthetic_inputs(tmp_path, context_v2):
    from latency_fingerprinting.calibration.records import partition_id

    bundle = _fixture(tmp_path)
    partitions = set()
    for group in ("synthetic-visible", "synthetic-hidden"):
        context = context_v2.model_copy(update={"compatibility_group": group})
        run = ingest_pixelated_passive_run(bundle, context=context, phase="degraded")
        partitions.add(partition_id(run, "passive_run"))
    assert len(partitions) == 2


@pytest.mark.parametrize("fault", [None, "stream", "metric", "whitespace", "count", "unmuted"])
def test_cli_preflight_distinguishes_timing_from_strict_adoption(tmp_path, context_v2, fault):
    bundle = _fixture(tmp_path)
    path = bundle / "stream-telemetry.csv"
    rows = _read(path)
    if fault == "stream":
        rows[10]["packet_loss_stream_id"] = "replacement"
    elif fault == "whitespace":
        rows[10]["packet_loss_stream_id"] += " "
    elif fault == "metric":
        rows[10]["jitter_ms"] = ""
    _write(path, rows)
    metadata_path = bundle / "run-metadata.json"
    metadata = json.loads(metadata_path.read_text())
    metadata["runConfiguration"] = {
        "audioMuted": fault != "unmuted",
        "audioVolume": 0,
        "warmupDurationMs": 15000,
        "recordingDurationMs": 60000,
        "phase": "degraded",
        "streamProfileId": metadata["streamProfile"]["id"],
    }
    metadata_path.write_text(json.dumps(metadata))
    events = bundle / "stream-events.csv"
    event_rows = _read(events)
    event_rows[-1]["details_json"] = json.dumps(
        {
            "completionKind": "automatic",
            "sampleCount": 60,
            "computeSampleCount": 120 if fault == "count" else 60,
        }
    )
    _write(events, event_rows)
    archive = tmp_path / "synthetic.tar"
    write_tar(bundle, archive)
    ctx = tmp_path / "ctx.json"
    ctx.write_text(canonical_json(context_v2))
    dest = tmp_path / "inspection.json"
    args = ["--bundle", str(archive), "--context", str(ctx), "--phase", "degraded"]
    assert main(["inspect-pixelated-run", *args, "--output", str(dest)]) == 0
    report = json.loads(dest.read_text())
    assert report["fixed_recording_coverage"]["ready"] is (fault != "count")
    assert not report["exact_anchor_check_passed"]
    assert report["fixed_run_ingestible"] is (fault is None)
    if fault in {"stream", "whitespace"}:
        assert any("packet evidence" in warning for warning in report["warnings"])
    run = tmp_path / "run.json"
    assert main(["ingest-pixelated-run", *args, "--output", str(run)]) == int(fault is not None)
    assert run.exists() is (fault is None)


@pytest.mark.parametrize(
    "fault",
    [
        "manual",
        "research_run_cancelled",
        "research_run_invalidated",
        "connection_failed",
        "bad_details",
        "duplicate_key",
    ],
)
def test_fixed_ingestion_rejects_interrupted_or_ambiguous_events(tmp_path, context_v2, fault):
    bundle = _fixture(tmp_path)
    path = bundle / "stream-events.csv"
    rows = _read(path)
    if fault == "manual":
        rows[-1]["details_json"] = '{"completionKind":"manual"}'
    elif fault == "bad_details":
        rows[0]["details_json"] = "[]"
    elif fault == "duplicate_key":
        rows[-1]["details_json"] = '{"completionKind":"manual","completionKind":"automatic"}'
    else:
        rows.append(dict(rows[-1], event=fault, details_json="{}"))
        summary = bundle / "summary.json"
        summary.write_text(json.dumps(dict(json.loads(summary.read_text()), eventCount=len(rows))))
    _write(path, rows)
    with pytest.raises(ValueError):
        ingest_pixelated_passive_run(bundle, context=context_v2, phase="degraded")


@pytest.mark.parametrize(
    ("file", "index", "field", "value"),
    [
        ("stream-telemetry.csv", 15, "frames_dropped", "0"),
        ("stream-telemetry.csv", 10, "frames_dropped", "0"),
        ("stream-telemetry.csv", 15, "frames_dropped", "15.25"),
        ("stream-telemetry.csv", 15, "frames_dropped", str(2**53)),
        ("engine-telemetry.csv", 31, "frames_dropped_total", "0"),
        ("engine-telemetry.csv", 21, "frames_dropped_total", "0"),
        ("engine-telemetry.csv", 31, "frames_dropped_total", "15.25"),
        ("engine-telemetry.csv", 31, "frames_dropped_total", str(2**53)),
    ],
)
def test_fixed_run_rejects_dropped_frame_counter_resets_and_invalid_counts(
    tmp_path, context_v2, file, index, field, value
):
    bundle = _fixture(tmp_path)
    path = bundle / file
    rows = _read(path)
    rows[index][field] = value
    _write(path, rows)
    with pytest.raises(ValueError, match=field):
        ingest_pixelated_passive_run(bundle, context=context_v2, phase="degraded")


@pytest.mark.parametrize(
    "counts",
    [
        {"sampleCount": 59, "computeSampleCount": 60},
        {"sampleCount": 60, "computeSampleCount": 120},
        {"sampleCount": "60", "computeSampleCount": 60},
    ],
)
def test_fixed_ingestion_rejects_conflicting_completion_counts(tmp_path, context_v2, counts):
    bundle = _fixture(tmp_path)
    events = bundle / "stream-events.csv"
    rows = _read(events)
    rows[-1]["details_json"] = json.dumps({"completionKind": "automatic", **counts})
    _write(events, rows)
    with pytest.raises(ValueError, match="completion count"):
        ingest_pixelated_passive_run(bundle, context=context_v2, phase="degraded")


@pytest.mark.parametrize(
    "change",
    [
        {"audioMuted": False},
        {"audioVolume": False},
        {"warmupDurationMs": 1000},
        {"recordingDurationMs": 59000},
        {"interventionLabel": "probe"},
        {"phase": "healthy"},
        {"streamProfileId": "other"},
    ],
)
def test_fixed_ingestion_rejects_contradictory_native_configuration(tmp_path, context_v2, change):
    bundle = _fixture(tmp_path)
    path = bundle / "run-metadata.json"
    metadata = json.loads(path.read_text())
    metadata["runConfiguration"] = {
        "audioMuted": True,
        "audioVolume": 0,
        "warmupDurationMs": 15000,
        "recordingDurationMs": 60000,
        "phase": "degraded",
        "streamProfileId": metadata["streamProfile"]["id"],
        **change,
    }
    path.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="run configuration"):
        ingest_pixelated_passive_run(bundle, context=context_v2, phase="degraded")


@pytest.mark.parametrize("fault", ["different_source_rows", "incomplete_source_rows"])
def test_fixed_record_rejects_inconsistent_scoring_evidence(tmp_path, context_v2, fault):
    bundle = _fixture(tmp_path)
    run = ingest_pixelated_passive_run(bundle, context=context_v2, phase="degraded")
    payload = run.model_dump(mode="json", by_alias=True)
    summary = payload["windows"][1]["measurements"]["host.game_rss_mib"]["summary"]
    if fault == "different_source_rows":
        summary["usableSourceRows"] = [row + 1000 for row in summary["usableSourceRows"]]
    else:
        summary["usableSourceRows"].pop(1)
        summary["usableSampleCount"] -= 1
        summary["acceptedIntervalCount"] -= 1
    with pytest.raises(ValueError, match="fixed recording.*scoring source"):
        PassiveRun.model_validate(payload)
