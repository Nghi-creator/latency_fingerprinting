"""Short-effect witness predicates, unavailable controls and immutable input custody."""

import base64
import hashlib
import json
from copy import deepcopy
from fractions import Fraction

import pytest

from latency_fingerprinting.live_probes.cadence_compatibility import (
    decode_traces,
    inspect_cadence_compatibility,
)
from latency_fingerprinting.live_probes.short_effect import (
    METHOD,
    ORDER,
    compare_effects,
    inspect_short_case,
    inspect_short_study,
)
from latency_fingerprinting.live_probes.stage_observer_contrast import interval

from .test_cadence_compatibility import complete


def fixture(condition="control", fps=None, tag="", method=METHOD):
    run = complete("unchanged")
    traces = decode_traces(run["events"])
    metadata = run.pop("cadence_compatibility")
    metadata.update(
        method=method, effect_condition=condition, fault_activations=int(condition != "control")
    )
    if method.endswith("-2.0.0"):
        metadata["cpu_contract"] = "process-cpu-clock-per-monotonic-elapsed-v1"
    run["short_effect"] = metadata
    next(e for e in run["events"] if e["kind"] == "camera_ready")["fixture_randomness"] = dict(
        method="fixed_perl_srand_v1", seed=1
    )
    context = next(e for e in run["events"] if e["kind"] == "n11_cadence_binding_context")
    context.update(
        kind="n11_short_effect_context",
        method=method,
        fault_activations=int(condition != "control"),
    )
    schedule = next(e for e in run["events"] if e["kind"] == "action_cost_schedule")
    schedule["edges"].insert(2, dict(label="boundary", at_ns=6_000_000_000))
    native = [e for e in run["events"] if e["kind"] == "control_native"]
    for peer, receipt in traces.items():
        receipt["generation"]["pipeline"] += tag
        receipt.update(
            method=method,
            fault_condition=condition,
            producer_revision="a" * 40,
            worker_fault_applied=condition == "stage_pacing" and peer == "first",
            fault_activations=int(condition == "stage_pacing" and peer == "first"),
            fault_restoration="verified",
            pacing_failed=False,
            pacing_expired=False,
            operation_failed=False,
            samples=[],
        )
        for event in native:
            for i, sample in enumerate(event["samples"]):
                w = sample["workers"][peer]
                w["native_generation"] = deepcopy(receipt["generation"])
                if event["phase"] == "during" and peer == "first":
                    rate = fps if fps is not None else 19 if condition == "stage_pacing" else 30
                    count = 500 + int(i * rate / 4)
                    w["encoded_buffers"] = count
                    w["native_observation"]["body"]["encoded_buffers"] = count
                    w["native_observation"]["body"]["encoded_counter_read"]["value"] = count
        if condition == "stage_pacing" and peer == "first":
            for stream in receipt["trace"]["streams"]:
                for e in stream["events"]:
                    if (
                        9_000_000_000 <= e["timestamp_ns"] <= 11_500_000_000
                        and e["boundary"] != "capture_output"
                    ):
                        e["timestamp_ns"] += 50_000_000
                stream["events"].sort(key=lambda e: e["timestamp_ns"])
                for i, e in enumerate(stream["events"], 1):
                    e["sequence"] = i
    run["events"] = [e for e in run["events"] if e["kind"] != "n11_cadence_stage_chunk"]
    for peer, receipt in traces.items():
        raw = json.dumps(receipt).encode()
        parts = [raw[i : i + 12000] for i in range(0, len(raw), 12000)]
        run["events"].extend(
            dict(
                kind="n11_short_effect_stage_chunk",
                method=method,
                peer=peer,
                index=i,
                count=len(parts),
                sha256=hashlib.sha256(raw).hexdigest(),
                payload=base64.b64encode(p).decode(),
                live_authority=False,
            )
            for i, p in enumerate(parts)
        )
    rows = []
    for i, at in enumerate(range(3_000_000_000, 17_700_000_000, 100_000_000), 1):
        active = 7_000_000_000 <= at < 12_000_000_000
        started = at >= 7_000_000_000
        first = [
            i,
            at,
            50000 if condition == "stage_pacing" and active else 0,
            condition == "stage_pacing" and started,
            condition == "stage_pacing" and at >= 12_000_000_000,
            False,
            False,
        ]
        second = [i, at, 0, False, False, False, False]
        state = (
            "absent"
            if condition != "host_contention"
            else "idle"
            if at < 7_000_000_000
            else "active"
            if active
            else "stopped"
        )
        pressure = [
            state,
            int(condition == "host_contention" and active),
            at - 7_000_000_000 if condition == "host_contention" and active else None,
            at + 100,
        ]
        rows.append([at, at + 1000, first, second, pressure])
    pressure = None
    if condition == "host_contention":
        pressure = dict(
            method="n11-owned-fault-cadence-binding-v1",
            condition=condition,
            generation=traces["first"]["generation"],
            started=True,
            active_workers_requested=1,
            child_failsafe_ns=40_000_000_000,
            fault_restoration="verified",
            fault_lease_state="clean",
            operation_failed=False,
            samples=[],
            live_authority=False,
            scientific_acceptance=False,
        )
    sidecar = dict(
        kind="n11_short_effect_result",
        method=method,
        effect_condition=condition,
        native_origin_ns=context["native_origin_ns"],
        time_namespace=context["time_namespace"],
        layout="short-effect-packed-read-v1",
        rows=rows,
        pressure_receipt=pressure,
        transitions=[
            dict(kind="on_request", at_ns=7_000_000_000, script_age_ns=6_000_000_000),
            dict(kind="on_ack", at_ns=7_100_000_000),
            dict(kind="off_request", at_ns=12_000_000_000, script_age_ns=11_000_000_000),
            dict(kind="off_ack", at_ns=12_100_000_000),
        ],
        live_authority=False,
        scientific_acceptance=False,
    )
    if method.endswith("-2.0.0"):
        sidecar["cpu_contract"] = "process-cpu-clock-per-monotonic-elapsed-v1"
    run["events"].append(sidecar)
    return run, sidecar


@pytest.mark.parametrize("condition", sorted(set(ORDER)))
def test_all_three_explicit_states_and_recovery_have_supported_measurements(condition):
    run, _ = fixture(condition)
    a = inspect_short_case(run)
    assert a["state"] == "available" and a["effect_condition"] == condition
    assert a["baseline_adequate"] and a["recovery_adequate"] and a["mechanism_predicate_met"]
    assert a["impairment_qualified"] is False
    with pytest.raises((KeyError, ValueError)):
        inspect_cadence_compatibility(run)


def test_positive_pacing_and_valid_negative_cpu_do_not_become_canonical_labels():
    cases = [inspect_short_case(fixture(c)[0]) for c in ORDER]
    a = compare_effects(cases)
    assert a["controls_stable"] is True
    assert [e["state"] for e in a["effects"]] == ["valid_negative", "engineered_effect_supported"]
    assert a["scientific_acceptance"] is False
    cases[1] = inspect_short_case(fixture("host_contention", fps=25)[0])
    assert compare_effects(cases)["effects"][0]["state"] == "engineered_effect_supported"


def test_unstable_control_makes_effects_unavailable_without_erasing_cases():
    cases = [
        inspect_short_case(fixture(c, fps=28 if i == 0 else None)[0]) for i, c in enumerate(ORDER)
    ]
    assert [e["state"] for e in compare_effects(cases)["effects"]] == [
        "unavailable_control",
        "unavailable_control",
    ]


def test_excess_decline_uses_both_read_bound_extremes_at_exact_five_percent_threshold():
    base = dict(
        effect_condition="control",
        control_stable=True,
        decline=interval((Fraction(0), Fraction(1, 100))),
    )
    fault = dict(
        effect_condition="host_contention",
        decline=interval((Fraction(7, 100), Fraction(8, 100))),
        baseline_adequate=True,
        recovery_adequate=True,
        mechanism_predicate_met=True,
    )
    cases = [
        base,
        fault,
        dict(fault, effect_condition="stage_pacing"),
        dict(base, decline=interval((Fraction(-2, 100), Fraction(2, 100)))),
    ]
    a = compare_effects(cases)["effects"][0]
    assert a["state"] == "engineered_effect_supported"
    assert a["excess_decline"]["lower_percentage_points"] == 5
    assert a["excess_decline"]["upper_percentage_points"] == 8


@pytest.mark.parametrize(
    "change",
    [
        "missing_off",
        "missing_pressure",
        "missing_idle",
        "foreign_pacing",
        "stale",
        "counter_reset",
        "gap",
        "late_on",
        "late_off",
        "not_settled",
        "namespace",
        "reused_generation",
    ],
)
def test_incomplete_or_foreign_mechanism_evidence_is_not_filled(change):
    run, s = fixture(
        "host_contention" if change in ("missing_pressure", "counter_reset") else "stage_pacing"
    )
    if change == "missing_off":
        s["transitions"].pop()
    elif change == "missing_pressure":
        s["pressure_receipt"] = None
    elif change == "missing_idle":
        s["rows"][20][4][0] = "active"
        s["rows"][20][4][1] = 1
        s["rows"][20][4][2] = 100
    elif change == "foreign_pacing":
        s["rows"][70][2][2] = 51000
    elif change == "stale":
        s["rows"][70][2][1] -= 1_000_000_000
    elif change == "counter_reset":
        s["rows"][70][4][2] = 0
    elif change == "gap":
        del s["rows"][20:28]
    elif change == "late_on":
        s["transitions"][1]["at_ns"] += 1_000_000_000
    elif change == "late_off":
        s["transitions"][3]["at_ns"] += 1_000_000_000
    elif change == "not_settled":
        s["transitions"][2]["script_age_ns"] = 13_000_000_000
    elif change == "namespace":
        s["time_namespace"] = dict(device=1, inode=999)
    else:
        s["effect_condition"] = "control"
    with pytest.raises((ValueError, KeyError, TypeError)):
        inspect_short_case(run)


def study(tmp_path, method=METHOD):
    slots = [
        dict(effect_condition=c, mode="engineering-game-unchanged-cost-v2", source_id=str(i) * 32)
        for i, c in enumerate(ORDER, 1)
    ]
    plan = dict(
        schema_version="n11-short-effect-plan-v1",
        method=method,
        study_id="study-1",
        image="sha256:" + "a" * 64,
        producer_revision="a" * 40,
        excluded_source_ids=[
            f"{i:032x}" for i in range(100, 137 if method.endswith("-2.0.0") else 133)
        ],
        slots=slots,
    )
    raw_plan = (json.dumps(plan) + "\n").encode()
    (tmp_path / "plan.json").write_bytes(raw_plan)
    review = dict(
        method=method,
        maximum_acquisitions=4,
        plan_sha256=hashlib.sha256(raw_plan).hexdigest(),
        state="reviewed_for_execution",
        acquisition_authority=True,
        software_sha256="b" * 64,
    )
    raw_review = (json.dumps(review) + "\n").encode()
    (tmp_path / "review.json").write_bytes(raw_review)
    index = dict(
        schema_version="n11-short-effect-index-v1",
        study_id="study-1",
        plan_sha256=review["plan_sha256"],
        review_sha256=hashlib.sha256(raw_review).hexdigest(),
        state="completed",
        slots=[],
    )
    for i, slot in enumerate(slots, 1):
        run, _ = fixture(slot["effect_condition"], tag=str(i), method=method)
        run["context"]["image"] = plan["image"]
        run["context"]["software_hash"] = review["software_sha256"]
        case = inspect_short_case(run)
        raw = json.dumps(run).encode()
        name = f"slot-{i}.json"
        (tmp_path / name).write_bytes(raw)
        index["slots"].append(
            dict(
                slot,
                state="verified" if case["health_screen"] == "met" else "verified_negative",
                report=name,
                raw_sha256=hashlib.sha256(raw).hexdigest(),
            )
        )
    (tmp_path / "index.json").write_text(json.dumps(index))
    return index


def test_study_reinspects_all_raw_cases_and_protects_denominators(tmp_path):
    index = study(tmp_path)
    a = inspect_short_study(tmp_path)
    assert a["state"] == "completed" and len(a["cases"]) == 4
    assert [e["state"] for e in a["comparison"]["effects"]] == [
        "valid_negative",
        "engineered_effect_supported",
    ]
    index["state"] = "stopped"
    index["slots"][2]["state"] = "failed_or_uncertain"
    index["slots"][3]["state"] = "unstarted"
    (tmp_path / "index.json").write_text(json.dumps(index))
    a = inspect_short_study(tmp_path)
    assert a["state"] == "incomplete" and len(a["slots"]) == 4 and a["comparison"] is None


@pytest.mark.parametrize("change", ["raw", "order", "hash", "context", "reuse"])
def test_study_rejects_changed_custody(tmp_path, change):
    index = study(tmp_path)
    if change == "raw":
        (tmp_path / "slot-1.json").write_text("{}")
    elif change == "order":
        index["slots"].reverse()
    elif change == "hash":
        index["review_sha256"] = "0" * 64
    else:
        run, _ = fixture("host_contention", tag="1" if change == "reuse" else "2")
        run["context"]["image"] = "sha256:" + "a" * 64
        run["context"]["software_hash"] = "b" * 64
        if change == "context":
            run["browser"] = "changed"
        raw = json.dumps(run).encode()
        (tmp_path / "slot-2.json").write_bytes(raw)
        index["slots"][1]["raw_sha256"] = hashlib.sha256(raw).hexdigest()
    (tmp_path / "index.json").write_text(json.dumps(index))
    with pytest.raises((ValueError, KeyError)):
        inspect_short_study(tmp_path)


def test_cli_preserves_raw_and_all_study_inputs_on_failure(tmp_path):
    from latency_fingerprinting.cli import main

    study(tmp_path)
    original = (tmp_path / "slot-1.json").read_bytes()
    out = tmp_path / "report.json"
    assert (
        main(["inspect-short-effect-study", "--directory", str(tmp_path), "--output", str(out)])
        == 0
    )
    for name in ("plan.json", "review.json", "index.json", "slot-1.json"):
        before = (tmp_path / name).read_bytes()
        assert (
            main(
                [
                    "inspect-short-effect-study",
                    "--directory",
                    str(tmp_path),
                    "--output",
                    str(tmp_path / name),
                ]
            )
            != 0
        )
        assert (tmp_path / name).read_bytes() == before
    assert (
        main(
            [
                "inspect-short-effect-case",
                "--report",
                str(tmp_path / "slot-1.json"),
                "--output",
                str(tmp_path / "slot-1.json"),
            ]
        )
        != 0
    )
    assert (tmp_path / "slot-1.json").read_bytes() == original


def test_measured_zero_cpu_is_a_negative_but_absent_idle_cpu_cannot_be_filled():
    run, s = fixture("host_contention")
    for row in s["rows"]:
        if row[4][0] == "active":
            row[4][2] = 0
    result = inspect_short_case(run)
    assert result["state"] == "available" and result["mechanism_predicate_met"] is False
    assert result["cpu_percent"]["lower"] == 0
    run, s = fixture("host_contention")
    s["rows"][10][4][2] = 0
    with pytest.raises(ValueError):
        inspect_short_case(run)


def test_impossible_one_worker_cpu_advancement_is_rejected():
    run, s = fixture("host_contention")
    s["rows"][70][4][2] += 500_000_000
    with pytest.raises(ValueError):
        inspect_short_case(run)
