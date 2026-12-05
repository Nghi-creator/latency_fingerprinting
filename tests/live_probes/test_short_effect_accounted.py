"""Prospective v2 accounting meaning is distinct from the retained strict v1 method."""

import pytest

from latency_fingerprinting.live_probes.short_effect import (
    compare_effects,
    inspect_short_case,
)

from .test_short_effect import fixture

V2 = "n11-owned-short-effect-witness-2.0.0"


def test_v2_reports_cross_clock_discrepancy_without_clamping_or_physical_claim():
    run, side = fixture("host_contention", fps=25, method=V2)
    for row in side["rows"]:
        if row[4][0] == "active":
            row[4][2] *= 2
    case = inspect_short_case(run)
    assert case["method"] == V2 and case["mechanism_predicate_met"] is True
    assert case["cpu_percent"]["lower"] > 100
    assert case["cpu_percent"]["scale"] == "process_CPU_clock_per_monotonic_elapsed"
    assert case["cpu_clock_audit"]["state"] == "discrepancy_observed"
    assert case["physical_utilization_qualified"] is False
    assert case["scientific_acceptance"] is False


@pytest.mark.parametrize("cpu_per_tick,met", [(49_000_000, False), (50_001_000, True), (0, False)])
def test_v2_keeps_accounted_fifty_percent_floor(cpu_per_tick, met):
    run, side = fixture("host_contention", method=V2)
    i = 0
    for row in side["rows"]:
        if row[4][0] == "active":
            row[4][2] = i * cpu_per_tick
            i += 1
    assert inspect_short_case(run)["mechanism_predicate_met"] is met


@pytest.mark.parametrize(
    "mutation", ["reset", "missing", "role", "contract", "missing_contract", "mixed_sidecar"]
)
def test_v2_rejects_invalid_provenance_missingness_and_mixed_contracts(mutation):
    run, side = fixture("host_contention", method=V2)
    if mutation == "reset":
        side["rows"][70][4][2] = 0
    if mutation == "missing":
        side["rows"][70][4][2] = None
    if mutation == "role":
        side["rows"][70][4][1] = 2
    if mutation == "contract":
        run["short_effect"]["cpu_contract"] = "physical"
    if mutation == "missing_contract":
        side.pop("cpu_contract")
    if mutation == "mixed_sidecar":
        side["method"] = "n11-owned-short-effect-witness-1.0.0"
    with pytest.raises((ValueError, KeyError)):
        inspect_short_case(run)


def test_method_comparison_rejects_mixing_v1_and_v2():
    cases = [
        inspect_short_case(fixture(c, method=V2)[0])
        for c in ["control", "host_contention", "stage_pacing", "control"]
    ]
    result = compare_effects(cases)
    assert result["method"] == V2 and result["physical_utilization_qualified"] is False
    cases[0] = inspect_short_case(fixture()[0])
    with pytest.raises(ValueError):
        compare_effects(cases)


def test_v1_still_rejects_cross_clock_excess():
    run, side = fixture("host_contention")
    side["rows"][70][4][2] += 500_000_000
    with pytest.raises(ValueError, match="short_impossible_cpu_clock"):
        inspect_short_case(run)


def test_v2_study_recomputes_raw_and_rejects_v1_case_even_with_updated_hash(tmp_path):
    import hashlib
    import json

    from latency_fingerprinting.live_probes.short_effect import inspect_short_study

    from .test_short_effect import study

    study(tmp_path, method=V2)
    result = inspect_short_study(tmp_path)
    assert result["method"] == V2 and result["state"] == "completed"
    assert result["comparison"]["method"] == V2
    old, _ = fixture("control", tag="1")
    plan = json.loads((tmp_path / "plan.json").read_text())
    review = json.loads((tmp_path / "review.json").read_text())
    old["context"]["image"] = plan["image"]
    old["context"]["software_hash"] = review["software_sha256"]
    raw = json.dumps(old).encode()
    (tmp_path / "slot-1.json").write_bytes(raw)
    index = json.loads((tmp_path / "index.json").read_text())
    index["slots"][0]["raw_sha256"] = hashlib.sha256(raw).hexdigest()
    (tmp_path / "index.json").write_text(json.dumps(index))
    with pytest.raises(ValueError, match="short_case_source"):
        inspect_short_study(tmp_path)


def test_v2_dose_exact_boundary_and_missing_cpu_still_distinct():
    run, side = fixture("host_contention", method=V2)
    for row in side["rows"]:
        row[1] = row[0]
        row[4][3] = row[0]
        if row[4][0] == "active":
            row[4][2] = (row[0] - 7_000_000_000) // 2
    case = inspect_short_case(run)
    assert case["cpu_percent"]["exact_lower"] == dict(numerator="50", denominator="1")
    assert case["mechanism_predicate_met"] is True


def test_unknown_method_cannot_opt_into_accounted_semantics():
    run, _ = fixture(method="n11-owned-short-effect-witness-3.0.0")
    with pytest.raises(ValueError, match="short_effect_scope"):
        inspect_short_case(run)
