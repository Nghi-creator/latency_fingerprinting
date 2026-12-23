"""Compatibility receipt checks are software checks, never a study result."""

import base64
import hashlib
import json
from pathlib import Path

import pytest

from latency_fingerprinting.live_probes.cadence_compatibility import (
    METHOD,
    PHASES,
    SCHEDULE,
    decode_traces,
    inspect_cadence_compatibility,
    native_span,
)

from . import integrated_reconstruction_cases as cases


def chunks(value):
    raw = json.dumps(value).encode()
    return [
        dict(
            kind="n11_cadence_stage_chunk",
            method="n11-cadence-stage-compatibility-v1",
            peer="first",
            index=0,
            count=1,
            sha256=hashlib.sha256(raw).hexdigest(),
            payload=base64.b64encode(raw).decode(),
            live_authority=False,
        )
    ]


@pytest.mark.parametrize("change", ["hash", "duplicate", "count", "payload", "authority"])
def test_changed_chunk_custody_is_rejected(change):
    rows = chunks({"closed": True})
    if change == "duplicate":
        rows *= 2
    elif change == "payload":
        rows[0]["payload"] = "!"
    elif change == "authority":
        rows[0]["live_authority"] = True
    else:
        rows[0]["sha256" if change == "hash" else "count"] = "0" * 64 if change == "hash" else 2
    with pytest.raises(ValueError):
        decode_traces(rows)


def test_native_rate_uses_actual_read_span_and_rejects_counter_reset():
    rows = []
    for i in range(5):
        start = (10 + i / 2) * 1_000_000_000
        body = dict(
            read_start_ns=int(start),
            read_end_ns=int(start) + 100,
            encoded_counter_read=dict(
                method="native-encoded-counter-read-brackets-v1",
                read_start_ns=int(start) + 10,
                read_end_ns=int(start) + 20,
                value=100 + i * 15,
            ),
            encoded_buffers=100 + i * 15,
        )
        rows.append(dict(sequence=i + 1, received_ns=int(start) + 200, body=body))
    span = native_span(rows, 0, 9_000_000_000, 13_000_000_000)
    assert span["fps_lower"] == pytest.approx(30)
    rows[-1]["body"]["encoded_counter_read"]["value"] = 0
    with pytest.raises(ValueError):
        native_span(rows, 0, 9_000_000_000, 13_000_000_000)


def complete(condition="action"):
    run = cases.control()
    run.update(
        method="n10-contained-game-action-cost-acquisition-v2",
        role="contained_game_action_cost_not_qualification",
        condition=condition,
        mode=f"engineering-game-{'action' if condition == 'action' else 'unchanged'}-cost-v2",
        cadence_compatibility=dict(
            method=METHOD,
            producer_revision="a" * 40,
            fault_activations=0,
            container_exit_code=0,
            cleanup=dict(container_removed=True, browser_and_assets_released=True),
        ),
    )
    run["events"] = [
        e for e in run["events"] if e["kind"] not in ("control_dispatched", "control_result")
    ]
    run["events"][0]["mode"] = run["mode"]
    run["events"].append(
        dict(
            kind="n11_cadence_binding_context",
            method=METHOD,
            native_origin_ns=1_000_000_000,
            time_namespace=dict(device=1, inode=2),
            fault_activations=0,
            live_authority=False,
        )
    )
    edges = []
    generations = {p: dict(owner="owner", pipeline=p, peer=p) for p in ("first", "second")}
    native = [e for e in run["events"] if e["kind"] == "control_native"]
    for i, phase in enumerate(PHASES):
        start = 1_000_000_000 + SCHEDULE[phase]
        edges.extend(
            [
                dict(label=phase + "_start", at_ns=SCHEDULE[phase]),
                dict(label=phase + "_end", at_ns=SCHEDULE[phase] + 2_500_000_000),
            ]
        )
        for j, sample in enumerate(native[i]["samples"]):
            at = start + j * 250_000_000
            sample.update(read_start_ns=at, read_end_ns=at + 1000)
            for peer, w in sample["workers"].items():
                fps = 24 if i == 1 and condition == "action" and peer == "first" else 30
                w["settings"].update(configured_fps=fps, negotiated_fps=fps)
                count = i * 500 + int(j * fps / 4)
                w["capture_buffers"] = w["encoded_buffers"] = count
                w["native_generation"] = generations[peer]
                body = dict(
                    w["settings"],
                    state="playing",
                    connection_state="connected",
                    encoded_buffers=count,
                    read_start_ns=at,
                    read_end_ns=at + 100,
                    encoded_counter_read=dict(
                        method="native-encoded-counter-read-brackets-v1",
                        read_start_ns=at + 10,
                        read_end_ns=at + 20,
                        value=count,
                    ),
                )
                w["native_observation"] = dict(
                    sequence=i * 20 + j + 1, received_ns=at + 200, body=body
                )
    if condition == "unchanged":
        traces = [cases.trace(1), cases.trace(1)]
        run["continuity"] = [t[0] for t in traces]
        for i, w in enumerate(run["control_windows"]):
            w["quality"] = [cases.quality(t[1][i], 30) for t in traces]
    summary = dict(
        kind="action_cost_schedule",
        schedule=SCHEDULE,
        edges=edges,
        condition=condition,
        live_authority=False,
        journal_state="clean" if condition == "action" else "absent",
        actions=1 if condition == "action" else 0,
        reserved_ns=7_000_000_000 if condition == "action" else 0,
    )
    run["events"].append(summary)
    run["events"].append(
        dict(
            kind="action_cost_boundary",
            condition=condition,
            live_authority=False,
            request=cases.request(5_000_000_000) if condition == "action" else None,
        )
    )
    if condition == "action":
        run["events"].append(
            dict(
                kind="action_cost_result",
                result=dict(
                    request_id="request-1",
                    outcome="completed",
                    restoration="verified_by_port",
                    reason="duration_elapsed",
                    live_authority=False,
                ),
                ledger_state="clean",
                actions=1,
                reserved_ns=7_000_000_000,
            )
        )
    for peer in ("first", "second"):
        trace = json.loads(
            (
                Path(__file__).parents[2] / "fixtures/observability/host/trace-record.json"
            ).read_bytes()
        )
        trace["provenance"] = "producer_capture"
        stream = trace["streams"][0]
        stream["frames"] = []
        stream["events"] = []
        for phase in PHASES:
            for j in range(50):
                number = len(stream["frames"]) + 1
                frame = f"frame-{number}"
                stream["frames"].append(
                    dict(frame_id=frame, source_sequence=number, correlation="exact")
                )
                stamp = 1_000_000_000 + SCHEDULE[phase] + 200_000_000 + j * 38_000_000
                for k, boundary in enumerate(
                    (
                        "capture_output",
                        "pre_encode_queue_enter",
                        "pre_encode_queue_exit",
                        "encode_input",
                        "encode_output",
                    )
                ):
                    stream["events"].append(
                        dict(
                            sequence=len(stream["events"]) + 1,
                            frame_id=frame,
                            boundary=boundary,
                            timestamp_ns=stamp + k * 1000,
                        )
                    )
        stream["limits"].update(max_frames=2000, max_events=10000)
        stream["loss"] = {k: 0 for k in stream["loss"]}
        stream["loss"].update(
            offered_frames=150, sampled_frames=150, attempted_events=750, retained_events=750
        )
        receipt = dict(
            method=METHOD,
            generation=generations[peer],
            closed=True,
            live_authority=False,
            fault_activations=0,
            worker_origin_ns=0,
            time_namespace=dict(device=1, inode=2),
            stream_origins_ns=[0],
            trace=trace,
        )
        raw = json.dumps(receipt).encode()
        parts = [raw[i : i + 12000] for i in range(0, len(raw), 12000)]
        run["events"].extend(
            dict(
                kind="n11_cadence_stage_chunk",
                method=METHOD,
                peer=peer,
                index=i,
                count=len(parts),
                sha256=hashlib.sha256(raw).hexdigest(),
                payload=base64.b64encode(p).decode(),
                live_authority=False,
            )
            for i, p in enumerate(parts)
        )
    return run


@pytest.mark.parametrize("condition", ["unchanged", "action"])
def test_complete_software_fixture_never_grants_scientific_acceptance(condition):
    result = inspect_cadence_compatibility(complete(condition))
    assert result["state"] == "met"
    assert result["scientific_acceptance"] is False
    assert result["live_authority"] is False


@pytest.mark.parametrize(
    "change", ["generation", "counter", "namespace", "cleanup", "action", "setting"]
)
def test_binding_and_restoration_cannot_be_hidden(change):
    run = complete()
    sample = next(e for e in run["events"] if e["kind"] == "control_native")
    if change == "generation":
        sample["samples"][0]["workers"]["first"]["native_generation"]["pipeline"] = "other"
    elif change == "counter":
        sample["samples"][-1]["workers"]["first"]["native_observation"]["body"][
            "encoded_buffers"
        ] = 0
    elif change == "namespace":
        next(e for e in run["events"] if e["kind"] == "n11_cadence_binding_context")[
            "time_namespace"
        ]["inode"] = 3
    elif change == "cleanup":
        next(e for e in run["events"] if e["kind"] == "complete")["worker_cleanup"] = False
    elif change == "action":
        next(e for e in run["events"] if e["kind"] == "action_cost_result")["result"][
            "restoration"
        ] = "unknown"
    else:
        sample["samples"][0]["workers"]["first"]["settings"]["target_bitrate"] = 900000
    with pytest.raises(ValueError):
        inspect_cadence_compatibility(run)


def test_cli_keeps_original_report_and_existing_output_on_failure(tmp_path):
    from latency_fingerprinting.cli import main

    source = tmp_path / "source.json"
    output = tmp_path / "inspection.json"
    source.write_text(json.dumps(complete("unchanged")))
    original = source.read_bytes()
    assert (
        main(["inspect-cadence-compatibility", "--report", str(source), "--output", str(output)])
        == 0
    )
    assert json.loads(output.read_bytes())["state"] == "met"
    assert source.read_bytes() == original
    assert (
        main(["inspect-cadence-compatibility", "--report", str(source), "--output", str(source)])
        != 0
    )
    assert source.read_bytes() == original
    before = output.read_bytes()
    source.write_text('{"status":"failed"}')
    assert (
        main(["inspect-cadence-compatibility", "--report", str(source), "--output", str(output)])
        != 0
    )
    assert output.read_bytes() == before
