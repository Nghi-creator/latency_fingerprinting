"""Exact paired diagnostic arithmetic, independent of scientific acceptance."""

import base64
import hashlib
import json
from fractions import Fraction

import pytest

from latency_fingerprinting.live_probes.cadence_compatibility import (
    decode_traces,
    inspect_cadence_compatibility,
)
from latency_fingerprinting.live_probes.stage_observer_contrast import (
    METHOD,
    contrast,
    decline,
    inspect_observer_case,
    inspect_observer_study,
)

from .test_cadence_compatibility import complete


def observer_case(arm="off", late_fps=30, tag=""):
    run = complete("unchanged")
    receipts = decode_traces(run["events"])
    for peer, receipt in receipts.items():
        receipt["generation"]["pipeline"] += tag
        for e in run["events"]:
            if e["kind"] == "control_native":
                for sample in e["samples"]:
                    sample["workers"][peer]["native_generation"] = dict(receipt["generation"])
    metadata = run.pop("cadence_compatibility")
    metadata.update(method=METHOD, arm=arm)
    run["stage_observer_contrast"] = metadata
    next(e for e in run["events"] if e["kind"] == "camera_ready")["fixture_randomness"] = dict(
        method="fixed_perl_srand_v1", seed=1
    )
    run["events"] = [e for e in run["events"] if e["kind"] != "n11_cadence_stage_chunk"]
    context = next(e for e in run["events"] if e["kind"] == "n11_cadence_binding_context")
    context.update(kind="n11_stage_observer_context", method=METHOD)
    late = next(
        e for e in run["events"] if e["kind"] == "control_native" and e["phase"] == "restored"
    )
    for j, sample in enumerate(late["samples"]):
        for w in sample["workers"].values():
            count = 1000 + int(j * late_fps / 4)
            w["encoded_buffers"] = count
            w["native_observation"]["body"]["encoded_buffers"] = count
            w["native_observation"]["body"]["encoded_counter_read"]["value"] = count
    for peer, r in receipts.items():
        r.update(
            method=METHOD,
            arm=arm,
            producer_revision="a" * 40,
            installed_stage_probes=5 if arm == "on" else 0,
            preparation=["NULL", "READY"],
        )
        if arm == "off":
            r.update(trace=None, stream_origins_ns=[])
        raw = json.dumps(r).encode()
        parts = [raw[i : i + 12000] for i in range(0, len(raw), 12000)]
        run["events"].extend(
            dict(
                kind="n11_stage_observer_chunk",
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


def rate(frames, duration=2_000_000_000):
    return dict(frames=frames, duration_min_ns=duration, duration_max_ns=duration)


def test_worst_peer_contrast_uses_exact_read_bounds_and_preserves_valid_zero():
    off = decline({"first": (rate(60), rate(60)), "second": (rate(60), rate(54))})
    on = decline({"first": (rate(60), rate(45)), "second": (rate(60), rate(48))})
    assert off == (Fraction(1, 10), Fraction(1, 10))
    assert contrast(on, off) == (Fraction(3, 20), Fraction(3, 20))
    assert decline({"first": (rate(60), rate(0)), "second": (rate(60), rate(60))}) == (1, 1)


def test_missing_or_zero_baseline_does_not_select_the_other_peer():
    assert decline({"first": (rate(0), rate(10)), "second": (rate(60), rate(60))}) is None
    with pytest.raises(ValueError):
        decline({"first": (rate(60), rate(30))})


def test_measurement_bounds_are_not_collapsed_to_display_floats():
    baseline = rate(60)
    late = dict(frames=48, duration_min_ns=1_900_000_000, duration_max_ns=2_100_000_000)
    d = decline({p: (baseline, late) for p in ("first", "second")})
    assert d == (Fraction(3, 19), Fraction(5, 21))


@pytest.mark.parametrize("arm", ["off", "on"])
def test_complete_negative_case_stays_available_and_does_not_pass_compatibility(arm):
    run = observer_case(arm, late_fps=24)
    result = inspect_observer_case(run)
    assert result["state"] == "available"
    assert result["shared_health"] == "not_met"
    assert result["scientific_acceptance"] is False
    if arm == "off":
        assert result["phases"][0]["peers"]["first"]["stage"]["reason"] == "observer_disabled"
    with pytest.raises((ValueError, KeyError)):
        inspect_cadence_compatibility(run)


def test_measured_zero_late_counter_is_not_missing_or_filled():
    result = inspect_observer_case(observer_case("off", late_fps=0))
    assert result["worst_peer_decline"]["lower_percentage_points"] == 100
    assert result["shared_health"] == "not_met"


def test_missing_common_read_stops_diagnostic_even_when_health_is_negative():
    run = observer_case()
    sample = next(e for e in run["events"] if e["kind"] == "control_native")
    del sample["samples"][0]["workers"]["first"]["native_observation"]
    with pytest.raises((ValueError, KeyError)):
        inspect_observer_case(run)


def study(root, completed=4):
    plan = dict(
        schema_version="n11-stage-observer-plan-v1",
        method=METHOD,
        study_id="study-1",
        image="sha256:" + "a" * 64,
        producer_revision="a" * 40,
        excluded_source_ids=[f"{i:032x}" for i in range(100, 118)],
        slots=[
            dict(arm=arm, pair="A" if i < 2 else "B", source_id=str(i + 1) * 32)
            for i, arm in enumerate(("off", "on", "on", "off"))
        ],
    )
    raw = (json.dumps(plan) + "\n").encode()
    digest = hashlib.sha256(raw).hexdigest()
    review = dict(
        method=METHOD,
        maximum_acquisitions=4,
        plan_sha256=digest,
        software_sha256="b" * 64,
        acquisition_authority=True,
        state="reviewed_for_execution",
    )
    rb = (json.dumps(review) + "\n").encode()
    index = dict(
        schema_version="n11-stage-observer-index-v1",
        study_id="study-1",
        plan_sha256=digest,
        review_sha256=hashlib.sha256(rb).hexdigest(),
        state="completed" if completed == 4 else "stopped",
        slots=[],
    )
    for i, s in enumerate(plan["slots"], 1):
        record = dict(s, state="unstarted")
        if i <= completed:
            run = observer_case(s["arm"], 24 if s["arm"] == "on" else 30, tag=f"-{i}")
            data = json.dumps(run).encode()
            (root / f"slot-{i}.json").write_bytes(data)
            record.update(
                state="verified_negative" if s["arm"] == "on" else "verified",
                report=f"slot-{i}.json",
                raw_sha256=hashlib.sha256(data).hexdigest(),
            )
        index["slots"].append(record)
    for name, data in [
        ("plan.json", raw),
        ("review.json", rb),
        ("index.json", json.dumps(index).encode()),
    ]:
        (root / name).write_bytes(data)
    return index


def test_full_study_recomputes_negatives_and_exact_paired_direction(tmp_path):
    study(tmp_path)
    report = inspect_observer_study(tmp_path)
    assert report["state"] == "completed"
    assert report["direction"] == "consistent_positive_direction"
    assert len(report["cases"]) == 4
    assert [c["shared_health"] for c in report["cases"]] == ["met", "not_met", "not_met", "met"]
    assert report["scientific_acceptance"] is False
    # The last read extends beyond the phase edge; retained counts are 67 vs54.
    assert all(
        p["effect"]["lower_percentage_points"]
        == pytest.approx(float(Fraction(13, 67) * 100), abs=1e-4)
        for p in report["pairs"]
    )


def test_partial_study_retains_unstarted_denominator_and_cli_protects_raw_inputs(tmp_path):
    from latency_fingerprinting.cli import main

    study(tmp_path, completed=1)
    report = inspect_observer_study(tmp_path)
    assert report["state"] == "incomplete" and len(report["slots"]) == 4
    assert report["direction"] == "unavailable"
    output = tmp_path / "summary.json"
    assert (
        main(
            ["inspect-stage-observer-study", "--directory", str(tmp_path), "--output", str(output)]
        )
        == 0
    )
    before = (tmp_path / "plan.json").read_bytes()
    assert (
        main(
            [
                "inspect-stage-observer-study",
                "--directory",
                str(tmp_path),
                "--output",
                str(tmp_path / "plan.json"),
            ]
        )
        != 0
    )
    assert (tmp_path / "plan.json").read_bytes() == before


@pytest.mark.parametrize("change", ["hash", "arm", "context", "generation"])
def test_study_rejects_changed_evidence_and_reused_source_context(tmp_path, change):
    index = study(tmp_path)
    if change == "hash":
        index["slots"][0]["raw_sha256"] = "0" * 64
    elif change == "arm":
        index["slots"][0]["arm"] = "on"
    else:
        path = tmp_path / "slot-4.json"
        run = json.loads(path.read_bytes())
        if change == "context":
            run["browser"] = "different"
        else:
            run = observer_case("off", 30, tag="-1")
        raw = json.dumps(run).encode()
        path.write_bytes(raw)
        index["slots"][3]["raw_sha256"] = hashlib.sha256(raw).hexdigest()
    (tmp_path / "index.json").write_text(json.dumps(index))
    with pytest.raises(ValueError):
        inspect_observer_study(tmp_path)
