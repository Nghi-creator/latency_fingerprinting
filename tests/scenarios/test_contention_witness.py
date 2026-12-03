"""Prospective matched controls; legacy effects remain immutable."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from latency_fingerprinting.scenarios.evidence import ExperimentPhaseEvidence
from latency_fingerprinting.scenarios.inspect import InspectedExperiment
from latency_fingerprinting.scenarios.manifest import ExperimentManifest
from latency_fingerprinting.scenarios.result import ExperimentResult

from . import cases


def inspected(*, load, cpu=400_000_000, degraded=26, baseline=30, recovery=30):
    manifest = cases.manifest("host_contention" if load else "healthy")
    manifest["runtime"]["cpu_allocation"] = 1
    result = cases.result()
    result["effect"].update(
        state="failed" if load else "verified",
        reason="pressure_not_observed" if load else None,
        healthy_fps=baseline,
        degraded_fps=degraded,
        recovery_fps=recovery,
        pressure_cpu_percent=cpu / 10_000_000 if load else None,
    )
    if not load:
        result["actions"] = []
        result["cleanup"].update(state="not_required", started_ns=None, ended_ns=None)
    evidence = []
    for phase in cases.PHASES:
        value = cases.evidence(phase)
        rate = baseline if phase == "healthy" else recovery if phase == "recovery" else degraded
        for i, row in enumerate(value["intervals"]):
            row.update(
                frames_start=i * rate,
                frames_end=(i + 1) * rate,
                active_workers=1 if load and phase in ("degraded", "probe") else 0,
                worker_cpu_ns=cpu if load and phase in ("degraded", "probe") else 0,
            )
        evidence.append(ExperimentPhaseEvidence.model_validate(value))
    return InspectedExperiment(
        ExperimentManifest.model_validate(manifest),
        ExperimentResult.model_validate(result),
        SimpleNamespace(),
        tuple(evidence) + (None,) * 4,
    )


def test_below_legacy_floor_can_pass_new_paired_method_without_relabeling():
    from latency_fingerprinting.scenarios.contention_witness import evaluate_pair

    control, load = inspected(load=False, degraded=30), inspected(load=True)
    before = load.result.model_dump()
    report = evaluate_pair(control, load)
    assert report["state"] == "qualified"
    assert load.result.model_dump() == before
    assert report["legacy_load_effect"]["state"] == "failed"
    assert report["legacy_load_effect"]["reason"] == "pressure_not_observed"


@pytest.mark.parametrize(
    "control_rate,load_rate,expected",
    [(30, 29, "failed"), (29, 27, "qualified"), (28, 26, "failed"), (30, 24, "qualified")],
)
def test_control_and_paired_extra_decline(control_rate, load_rate, expected):
    from latency_fingerprinting.scenarios.contention_witness import evaluate_pair

    assert (
        evaluate_pair(
            inspected(load=False, degraded=control_rate), inspected(load=True, degraded=load_rate)
        )["state"]
        == expected
    )


def test_exact_five_percentage_point_contrast_is_inclusive():
    from latency_fingerprinting.scenarios.contention_witness import evaluate_pair

    # 40 fps baseline: control loses 2.5%, load loses 7.5%, exactly 5 pp extra.
    report = evaluate_pair(
        inspected(load=False, baseline=40, degraded=39, recovery=40),
        inspected(load=True, baseline=40, degraded=37, recovery=40),
    )
    assert report["state"] == "qualified"
    assert report["checks"]["paired_extra_decline"]


def test_one_zero_cpu_interval_fails_activity_even_with_enough_total_cpu():
    from latency_fingerprinting.scenarios.contention_witness import evaluate_pair

    load = inspected(load=True, cpu=600_000_000)
    models = list(load.artifacts)
    raw = models[2].model_dump()
    raw["intervals"][0]["worker_cpu_ns"] = 0
    models[2] = ExperimentPhaseEvidence.model_validate(raw)
    changed = InspectedExperiment(load.manifest, load.result, load.effect, tuple(models))
    assert not evaluate_pair(inspected(load=False, degraded=30), changed)["checks"][
        "owned_activity"
    ]


def test_incomplete_and_zero_baseline_are_not_qualified():
    from latency_fingerprinting.scenarios.contention_witness import evaluate_pair

    control, load = inspected(load=False, degraded=30), inspected(load=True)
    assert evaluate_pair(control, inspected(load=True, baseline=0))["state"] == "failed"
    changed = replace(
        load, result=load.result.model_copy(update={"phases": load.result.phases[:2]})
    )
    assert evaluate_pair(control, changed)["state"] == "unavailable"


def test_matched_control_preserves_all_existing_healthy_fps_floors():
    from latency_fingerprinting.scenarios.contention_witness import evaluate_pair

    report = evaluate_pair(
        inspected(load=False, baseline=27, degraded=26, recovery=26),
        inspected(load=True, baseline=27, degraded=24, recovery=27),
    )
    assert report["state"] == "failed"
    assert not report["checks"]["control_comparison_floor"]
    assert not report["checks"]["control_recovery_floor"]
