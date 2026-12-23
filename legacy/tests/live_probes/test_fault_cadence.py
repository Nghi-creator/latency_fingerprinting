"""Independent fault-sidecar reconstruction; healthy legacy semantics remain separate."""

import base64
import hashlib
import json
from copy import deepcopy

import pytest

from latency_fingerprinting.live_probes.cadence_compatibility import (
    decode_traces,
    inspect_cadence_compatibility,
)
from latency_fingerprinting.live_probes.fault_cadence import METHOD, inspect_fault_cadence

from .test_cadence_compatibility import complete


def fixture(condition="host_contention", cadence="action"):
    run = complete(cadence)
    if cadence == "action":
        next(e for e in run["events"] if e["kind"] == "action_cost_result")["at_ns"] = (
            11_200_000_000
        )
    schedule = next(e for e in run["events"] if e["kind"] == "action_cost_schedule")
    schedule["edges"].insert(2, dict(label="boundary", at_ns=6_000_000_000))
    traces = decode_traces(run["events"])
    metadata = run.pop("cadence_compatibility")
    metadata.update(method=METHOD, fault_condition=condition, fault_activations=1)
    run["fault_cadence"] = metadata
    context = next(e for e in run["events"] if e["kind"] == "n11_cadence_binding_context")
    context.update(kind="n11_fault_cadence_context", method=METHOD, fault_activations=1)
    generation = deepcopy(traces["first"]["generation"])
    phases = [("baseline", 4_000_000_000), ("during", 9_000_000_000), ("restored", 15_000_000_000)]
    samples = []
    for phase, at in phases:
        value = dict(phase=phase, observed_at_ns=at + 1000)
        value.update(
            dict(active_workers=1, worker_cpu_ns=at)
            if condition == "host_contention"
            else dict(sleep_time_us=50000)
        )
        samples.append(value)
    rows = []
    for i, at in enumerate(range(3_000_000_000, 17_600_000_000, 100_000_000)):
        value = dict(observed_at_ns=at + 1000)
        value.update(
            dict(active_workers=1, worker_cpu_ns=at)
            if condition == "host_contention"
            else dict(
                sequence=i + 1, sleep_time_us=50000, started=True, failed=False, expired=False
            )
        )
        rows.append(dict(read_start_ns=at, read_end_ns=at + 2000, value=value))
    receipt = dict(
        method=METHOD,
        condition=condition,
        generation=generation,
        samples=samples,
        operation_failed=False,
        fault_restoration="verified",
        live_authority=False,
        scientific_acceptance=False,
    )
    if condition == "host_contention":
        receipt.update(
            started=True,
            active_workers_requested=1,
            child_failsafe_ns=40_000_000_000,
            fault_lease_state="clean",
        )
    run["events"] = [e for e in run["events"] if e["kind"] != "n11_cadence_stage_chunk"]
    for peer, trace in traces.items():
        trace.update(
            method=METHOD,
            fault_condition=condition,
            producer_revision="a" * 40,
            worker_fault_applied=condition == "stage_pacing" and peer == "first",
            fault_activations=int(condition == "stage_pacing" and peer == "first"),
        )
        if condition == "stage_pacing":
            trace.update(
                samples=samples if peer == "first" else [],
                fault_restoration="verified",
                pacing_failed=False,
                pacing_expired=False,
            )
        raw = json.dumps(trace).encode()
        parts = [raw[i : i + 12000] for i in range(0, len(raw), 12000)]
        run["events"].extend(
            dict(
                kind="n11_fault_cadence_stage_chunk",
                method=METHOD,
                peer=peer,
                index=i,
                count=len(parts),
                sha256=hashlib.sha256(raw).hexdigest(),
                payload=base64.b64encode(part).decode(),
                live_authority=False,
            )
            for i, part in enumerate(parts)
        )
    sidecar = dict(
        kind="n11_fault_cadence_result",
        method=METHOD,
        fault_condition=condition,
        native_origin_ns=context["native_origin_ns"],
        time_namespace=context["time_namespace"],
        rows=rows,
        receipt=receipt,
        live_authority=False,
    )
    run["events"].append(sidecar)
    return run, sidecar


@pytest.mark.parametrize("fault", ["host_contention", "stage_pacing"])
@pytest.mark.parametrize("cadence", ["unchanged", "action"])
def test_owned_coexistence_is_not_impairment_or_legacy_acceptance(fault, cadence):
    run, _ = fixture(fault, cadence)
    result = inspect_fault_cadence(run)
    assert result["state"] == "available"
    assert result["coexistence"] == "verified"
    assert result["impairment_qualified"] is False
    assert result["scientific_acceptance"] is False
    with pytest.raises((KeyError, ValueError)):
        inspect_cadence_compatibility(run)


@pytest.mark.parametrize(
    "change",
    [
        "dirty",
        "generation",
        "missing_phase",
        "missing_window",
        "cpu_reset",
        "no_cpu",
        "witness_cpu",
        "late",
        "gap",
        "false_active",
        "changed_namespace",
    ],
)
def test_pressure_missingness_and_tampering_never_become_healthy(change):
    run, s = fixture()
    if change == "dirty":
        s["receipt"]["fault_lease_state"] = "dirty"
    elif change == "generation":
        s["receipt"]["generation"]["peer"] = "foreign"
    elif change == "missing_phase":
        s["receipt"]["samples"].pop()
    elif change == "missing_window":
        s["rows"] = [
            r for r in s["rows"] if not 9_000_000_000 <= r["read_start_ns"] <= 12_000_000_000
        ]
    elif change == "cpu_reset":
        s["rows"][-1]["value"]["worker_cpu_ns"] = 0
    elif change == "no_cpu":
        for r in s["rows"]:
            r["value"]["worker_cpu_ns"] = 0
    elif change == "witness_cpu":
        s["receipt"]["samples"][0]["worker_cpu_ns"] = 10**15
    elif change == "late":
        s["receipt"]["samples"][0]["observed_at_ns"] += 5_000_000_000
    elif change == "gap":
        s["rows"].pop(30)
        s["rows"][30:36] = []
    elif change == "false_active":
        s["rows"][30]["value"]["active_workers"] = True
    else:
        s["time_namespace"] = dict(device=2, inode=3)
    with pytest.raises((KeyError, ValueError)):
        inspect_fault_cadence(run)


@pytest.mark.parametrize(
    "change", ["expired", "foreign_setting", "no_phase_ack", "sequence", "stale", "unrestored"]
)
def test_worker_pacing_evidence_is_independently_required(change):
    run, s = fixture("stage_pacing")
    if change == "expired":
        s["rows"][50]["value"]["expired"] = True
    elif change == "foreign_setting":
        s["rows"][50]["value"]["sleep_time_us"] = 51000
    elif change == "no_phase_ack":
        s["receipt"]["samples"].pop()
    elif change == "sequence":
        s["rows"][50]["value"]["sequence"] = 1
    elif change == "stale":
        s["rows"][50]["value"]["observed_at_ns"] -= SECOND
    else:
        s["receipt"]["fault_restoration"] = "unverified"
    with pytest.raises((KeyError, ValueError)):
        inspect_fault_cadence(run)


SECOND = 1_000_000_000


def test_valid_performance_negative_is_retained_without_impairment_qualification():
    run, _ = fixture()
    run["control_windows"][1]["quality"][0]["stats"][-1]["freezes"] = 1
    result = inspect_fault_cadence(run)
    assert result["state"] == "available"
    assert result["health_screen"] == "not_met"
    assert result["impairment_qualified"] is False


def test_cli_preserves_raw_input_and_existing_output_on_missing_evidence(tmp_path):
    from latency_fingerprinting.cli import main

    run, _ = fixture()
    raw = tmp_path / "raw.json"
    out = tmp_path / "inspection.json"
    raw.write_text(json.dumps(run))
    original = raw.read_bytes()
    assert main(["inspect-fault-cadence", "--report", str(raw), "--output", str(out)]) == 0
    assert raw.read_bytes() == original
    assert json.loads(out.read_text())["coexistence"] == "verified"
    assert main(["inspect-fault-cadence", "--report", str(raw), "--output", str(raw)]) != 0
    assert raw.read_bytes() == original
    before = out.read_bytes()
    raw.write_text('{"status":"failed"}')
    assert main(["inspect-fault-cadence", "--report", str(raw), "--output", str(out)]) != 0
    assert out.read_bytes() == before


@pytest.mark.parametrize("at_ns", [6_200_000_000, 15_000_000_000, None])
def test_actual_action_result_must_be_bracketed_by_active_fault_observations(at_ns):
    run, _ = fixture()
    outcome = next(e for e in run["events"] if e["kind"] == "action_cost_result")
    if at_ns is None:
        del outcome["at_ns"]
    else:
        outcome["at_ns"] = at_ns
    with pytest.raises((ValueError, KeyError)):
        inspect_fault_cadence(run)


@pytest.mark.parametrize("duplicate", [False, True])
def test_missing_or_duplicated_action_edge_is_a_fixed_invalid_input(duplicate):
    run, _ = fixture()
    schedule = next(e for e in run["events"] if e["kind"] == "action_cost_schedule")
    boundary = next(e for e in schedule["edges"] if e["label"] == "boundary")
    if duplicate:
        schedule["edges"].append(dict(boundary))
    else:
        schedule["edges"].remove(boundary)
    with pytest.raises(ValueError):
        inspect_fault_cadence(run)


def test_two_peer_evidence_cannot_reuse_one_generation():
    run, _ = fixture()
    receipts = decode_traces(run["events"], method=METHOD, kind="n11_fault_cadence_stage_chunk")
    generation = receipts["first"]["generation"]
    receipts["second"]["generation"] = deepcopy(generation)
    for event in run["events"]:
        if event["kind"] == "control_native":
            for sample in event["samples"]:
                sample["workers"]["second"]["native_generation"] = deepcopy(generation)
    run["events"] = [
        e
        for e in run["events"]
        if not (e["kind"] == "n11_fault_cadence_stage_chunk" and e["peer"] == "second")
    ]
    raw = json.dumps(receipts["second"]).encode()
    parts = [raw[i : i + 12000] for i in range(0, len(raw), 12000)]
    run["events"].extend(
        dict(
            kind="n11_fault_cadence_stage_chunk",
            method=METHOD,
            peer="second",
            index=i,
            count=len(parts),
            sha256=hashlib.sha256(raw).hexdigest(),
            payload=base64.b64encode(part).decode(),
            live_authority=False,
        )
        for i, part in enumerate(parts)
    )
    with pytest.raises(ValueError, match="fault_duplicate_peer_generation"):
        inspect_fault_cadence(run)
