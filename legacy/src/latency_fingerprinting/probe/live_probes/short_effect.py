"""Separately versioned short engineering effect witness; never N5/N6 qualification."""

import hashlib
import re
from fractions import Fraction
from pathlib import Path

from ..observability.json import decode_trace_json
from ..scenarios.campaign import _snapshot
from .cadence_compatibility import (
    ACCOUNTED_SHORT_METHOD,
    PHASES,
    SHORT_METHODS,
    _inspect_binding,
    decode_traces,
    integer,
    one,
)
from .cadence_compatibility import (
    SHORT_METHOD as METHOD,
)
from .cpu_clock_audit import audit_cpu_clock
from .integrated_game_measurements import require
from .stage_observer_contrast import _rates, interval

ORDER = ("control", "host_contention", "stage_pacing", "control")
MODE = "engineering-game-unchanged-cost-v2"
CPU_CONTRACT = "process-cpu-clock-per-monotonic-elapsed-v1"


def ratios(baseline, during, restored):
    blo, bhi = _rates(baseline)
    dlo, dhi = _rates(during)
    rlo, rhi = _rates(restored)
    return (None, None) if blo == 0 else ((1 - dhi / blo, 1 - dlo / bhi), (rlo / bhi, rhi / blo))


def inspect_short_case(run):
    common = _inspect_binding(run, short_effect=True)
    require(
        common["bindings"]["first"] != common["bindings"]["second"], "short_duplicate_generation"
    )
    ready = one(run["events"], "camera_ready")
    require(
        ready["fixture_randomness"] == dict(method="fixed_perl_srand_v1", seed=1)
        and type(ready["fixture_randomness"]["seed"]) is int,
        "short_fixed_seed",
    )
    metadata = run["short_effect"]
    method = metadata["method"]
    accounted = method == ACCOUNTED_SHORT_METHOD
    condition = metadata["effect_condition"]
    sidecar = one(run["events"], "n11_short_effect_result")
    context = one(run["events"], "n11_short_effect_context")
    require(
        sidecar["method"] == method
        and sidecar["effect_condition"] == condition
        and sidecar["native_origin_ns"] == context["native_origin_ns"]
        and sidecar["time_namespace"] == context["time_namespace"]
        and sidecar["live_authority"] is False
        and sidecar["scientific_acceptance"] is False
        and sidecar["layout"] == "short-effect-packed-read-v1",
        "short_sidecar_context",
    )
    if accounted:
        require(
            metadata.get("cpu_contract") == sidecar.get("cpu_contract") == CPU_CONTRACT,
            "short_cpu_accounting_contract",
        )
    receipts = decode_traces(run["events"], method=method, kind="n11_short_effect_stage_chunk")
    for receipt in receipts.values():
        require(
            receipt["fault_restoration"] == "verified"
            and receipt["pacing_failed"] is False
            and receipt["pacing_expired"] is False
            and receipt["operation_failed"] is False
            and receipt["samples"] == [],
            "short_stage_cleanup",
        )
    pressure = sidecar["pressure_receipt"]
    if condition == "host_contention":
        require(
            pressure["method"] == "n11-owned-fault-cadence-binding-v1"
            and pressure["condition"] == condition
            and pressure["generation"] == common["bindings"]["first"]
            and pressure["started"] is True
            and type(pressure["active_workers_requested"]) is int
            and pressure["active_workers_requested"] == 1
            and pressure["child_failsafe_ns"] == 40_000_000_000
            and type(pressure["child_failsafe_ns"]) is int
            and pressure["fault_restoration"] == "verified"
            and pressure["fault_lease_state"] == "clean"
            and pressure["operation_failed"] is False
            and pressure["samples"] == []
            and pressure["live_authority"] is False
            and pressure["scientific_acceptance"] is False,
            "short_pressure_cleanup",
        )
    else:
        require(pressure is None, "short_foreign_pressure")
    transitions = sidecar["transitions"]
    require(
        [t["kind"] for t in transitions] == ["on_request", "on_ack", "off_request", "off_ack"],
        "short_transition_inventory",
    )
    on, on_ack, off, off_ack = [integer(t["at_ns"]) for t in transitions]
    require(
        on <= on_ack < off <= off_ack
        and on_ack - on <= 500_000_000
        and off_ack - off <= 500_000_000
        and 4_850_000_000 <= off - on <= 5_150_000_000
        and 6_000_000_000 <= integer(transitions[0]["script_age_ns"]) <= 6_150_000_000
        and 11_000_000_000 <= integer(transitions[2]["script_age_ns"]) <= 11_150_000_000,
        "short_transition_timing",
    )
    rows = sidecar["rows"]
    require(isinstance(rows, list) and 12 <= len(rows) <= 192, "short_rows")
    previous = None
    seen = {p: {} for p in (2, 3)}
    previous_cpu = None
    for row in rows:
        require(isinstance(row, list) and len(row) == 5, "short_packed_row")
        start, end = integer(row[0]), integer(row[1])
        require(start <= end, "short_read_bracket")
        if previous is not None:
            require(start >= previous[1] and end - previous[1] <= 500_000_000, "short_read_gap")
        for index in (2, 3):
            value = row[index]
            require(isinstance(value, list) and len(value) == 7, "short_pacing_row")
            seq, observed, sleep = map(integer, value[:3])
            require(
                seq > 0
                and sleep in (0, 50000)
                and 0 <= end - observed <= 300_000_000
                and all(type(b) is bool for b in value[3:])
                and value[5] is False
                and value[6] is False,
                "short_pacing_read",
            )
            require(
                seq not in seen[index] or seen[index][seq] == value, "short_cached_state_changed"
            )
            if previous is not None:
                require(seq >= previous[index][0], "short_pacing_sequence")
            seen[index][seq] = value
        p = row[4]
        require(
            isinstance(p, list)
            and len(p) == 4
            and p[0] in ("absent", "idle", "active", "stopped")
            and type(p[1]) is int
            and p[1] in (0, 1)
            and start <= integer(p[3]) <= end,
            "short_pressure_read",
        )
        if p[0] == "active":
            require(condition == "host_contention" and p[1] == 1, "short_pressure_role")
            cpu = integer(p[2])
            require(previous_cpu is None or cpu >= previous_cpu, "short_pressure_reset")
            if not accounted and previous is not None and previous[4][0] == "active":
                require(cpu - previous[4][2] <= end - previous[0], "short_impossible_cpu_clock")
            previous_cpu = cpu
        else:
            require(p[1] == 0 and p[2] is None, "short_pressure_idle")
        if condition != "host_contention":
            require(p[0] == "absent", "short_unexpected_pressure")
        previous = row
    clock_audit = (
        audit_cpu_clock([[r[0], r[1], r[4][2]] for r in rows if r[4][0] == "active"])
        if accounted and condition == "host_contention"
        else None
    )
    schedule = one(run["events"], "action_cost_schedule")
    origin = integer(context["native_origin_ns"])

    def edge(label):
        matched = [e for e in schedule["edges"] if e["label"] == label]
        require(len(matched) == 1, "short_phase_edge")
        return origin + integer(matched[0]["at_ns"])

    require(
        edge("baseline_end") <= on
        and edge("boundary") <= on <= edge("boundary") + 150_000_000
        and on_ack + 500_000_000 <= edge("during_start")
        and edge("during_end") <= off
        and off_ack + 500_000_000 <= edge("restored_start"),
        "short_settled_windows",
    )
    dose = None
    for phase in PHASES:
        lower, upper = edge(phase + "_start"), edge(phase + "_end")
        selected = [r for r in rows if lower <= r[0] and r[1] <= upper]
        require(
            len(selected) >= 4 and rows[0][1] <= lower and rows[-1][1] >= upper,
            "short_phase_coverage",
        )
        for index in (2, 3):
            require(len({r[index][1] for r in selected}) >= 4, "short_unique_state_reads")
            for r in selected:
                v = r[index]
                active = condition == "stage_pacing" and phase == "during" and index == 2
                started = (
                    condition == "stage_pacing" and phase in ("during", "restored") and index == 2
                )
                require(
                    v[2] == (50000 if active else 0) and v[3] is started, "short_phase_pacing_state"
                )
                if started and not active:
                    require(v[4] is True, "short_pacing_recovery")
        for r in selected:
            expected = (
                "absent"
                if condition != "host_contention"
                else "active"
                if phase == "during"
                else "idle"
                if phase == "baseline"
                else "stopped"
            )
            require(r[4][0] == expected, "short_phase_pressure_state")
        if phase == "during" and condition == "host_contention":
            first, last = selected[0], selected[-1]
            delta = last[4][2] - first[4][2]
            dose = (
                Fraction(delta * 100, last[1] - first[0]),
                Fraction(delta * 100, last[0] - first[1]),
            )
    require(
        all(
            v["stage"]["exact_same_frame_pairs"] >= 30
            for p in common["phases"]
            for v in p["peers"].values()
        ),
        "short_stage_support",
    )
    phases = {p["phase"]: p["peers"]["first"] for p in common["phases"]}
    decline, recovery = ratios(*[phases[p]["native"] for p in PHASES])
    adequate = _rates(phases["baseline"]["native"])[0] >= 27
    recovered = recovery is not None and recovery[0] >= Fraction(95, 100)
    medians = [phases[p]["stage"]["median_stage_delay_ns"] for p in PHASES]
    mechanism = (
        (dose is not None and dose[0] >= 50)
        if condition == "host_contention"
        else (
            medians[1] >= 40_000_000
            and medians[1] - medians[0] >= 40_000_000
            and medians[2] <= medians[0] + 10_000_000
        )
        if condition == "stage_pacing"
        else True
    )
    recovery_value = interval(recovery)
    if recovery_value is not None:
        recovery_value["lower_percent"] = recovery_value.pop("lower_percentage_points")
        recovery_value["upper_percent"] = recovery_value.pop("upper_percentage_points")
    return dict(
        method=method,
        state="available",
        effect_condition=condition,
        bindings=common["bindings"],
        phases=common["phases"],
        continuity=common["continuity"],
        health_screen=common["state"],
        baseline_adequate=adequate,
        recovery_adequate=recovered,
        mechanism_predicate_met=bool(mechanism),
        decline=interval(decline),
        recovery_ratio=recovery_value,
        cpu_percent=None
        if dose is None
        else dict(
            lower=float(dose[0]),
            upper=float(dose[1]),
            scale="process_CPU_clock_per_monotonic_elapsed" if accounted else "one_core",
            **(
                dict(
                    exact_lower=dict(
                        numerator=str(dose[0].numerator), denominator=str(dose[0].denominator)
                    ),
                    exact_upper=dict(
                        numerator=str(dose[1].numerator), denominator=str(dose[1].denominator)
                    ),
                    bounds="read_brackets_only_not_clock_accuracy_or_statistical_confidence",
                )
                if accounted
                else {}
            ),
        ),
        control_stable=bool(
            adequate and recovered and decline is not None and decline[1] < Fraction(5, 100)
        )
        if condition == "control"
        else None,
        impairment_qualified=False,
        scientific_acceptance=False,
        live_authority=False,
        claim=(
            (
                "short accounted-CPU/owned-pacing effect; "
                "no calibrated physical CPU utilization; not N5/N6 qualification"
            )
            if accounted
            else (
                "short engineered effect requires both prospective controls; "
                "not N5/N6 qualification"
            )
        ),
        **(
            dict(
                cpu_contract=CPU_CONTRACT,
                cpu_clock_audit=clock_audit,
                physical_utilization_qualified=False,
            )
            if accounted
            else {}
        ),
    )


def unpack(value):
    if value is None:
        return None
    return tuple(
        Fraction(int(value[k]["numerator"]), int(value[k]["denominator"]))
        for k in ("lower", "upper")
    )


def compare_effects(cases):
    methods = {c.get("method", METHOD) for c in cases}
    require(len(methods) == 1 and methods <= set(SHORT_METHODS), "short_mixed_methods")
    method = next(iter(methods))
    require([c["effect_condition"] for c in cases] == list(ORDER), "short_effect_order")
    controls = [cases[0], cases[3]]
    valid = all(c["control_stable"] is True for c in controls)
    reference = (
        (
            max(unpack(c["decline"])[0] for c in controls),
            max(unpack(c["decline"])[1] for c in controls),
        )
        if valid
        else None
    )
    effects = []
    for c in cases[1:3]:
        own = unpack(c["decline"])
        excess = (
            None if not valid or own is None else (own[0] - reference[1], own[1] - reference[0])
        )
        supported = bool(
            valid
            and own is not None
            and own[0] >= Fraction(5, 100)
            and excess[0] >= Fraction(5, 100)
            and c["baseline_adequate"]
            and c["recovery_adequate"]
            and c["mechanism_predicate_met"]
        )
        effects.append(
            dict(
                effect_condition=c["effect_condition"],
                state="unavailable_control"
                if not valid
                else "engineered_effect_supported"
                if supported
                else "valid_negative",
                excess_decline=interval(excess),
                impairment_qualified=False,
            )
        )
    return dict(
        method=method,
        controls_stable=valid,
        **(
            dict(cpu_contract=CPU_CONTRACT, physical_utilization_qualified=False)
            if method == ACCOUNTED_SHORT_METHOD
            else {}
        ),
        effects=effects,
        scientific_acceptance=False,
        live_authority=False,
    )


def validate_plan(p):
    require(
        p["schema_version"] == "n11-short-effect-plan-v1"
        and p["method"] in SHORT_METHODS
        and re.fullmatch(r"study-[1-9][0-9]{0,8}", p["study_id"]) is not None,
        "short_plan",
    )
    slots = p["slots"]
    excluded = p["excluded_source_ids"]
    require(
        len(slots) == 4
        and [s["effect_condition"] for s in slots] == list(ORDER)
        and all(s["mode"] == MODE for s in slots)
        and len({s["source_id"] for s in slots}) == 4
        and (37 if p["method"] == ACCOUNTED_SHORT_METHOD else 33) <= len(excluded) <= 512
        and all(
            re.fullmatch(r"[a-f0-9]{32}", s) is not None
            for s in [*excluded, *[s["source_id"] for s in slots]]
        )
        and not set(excluded) & {s["source_id"] for s in slots},
        "short_fresh_slots",
    )
    require(
        re.fullmatch(r"sha256:[a-f0-9]{64}", p["image"]) is not None
        and re.fullmatch(r"[a-f0-9]{40}", p["producer_revision"]) is not None,
        "short_source",
    )


def inspect_short_study(directory):
    root = Path(directory)

    def read(name, maximum=16 * 1024 * 1024):
        return decode_trace_json(_snapshot(root / name, maximum))

    raw_plan = _snapshot(root / "plan.json", 65536)
    plan = decode_trace_json(raw_plan)
    validate_plan(plan)
    raw_review = _snapshot(root / "review.json", 131072)
    review = decode_trace_json(raw_review)
    index = read("index.json", 65536)
    require(
        review["method"] == plan["method"]
        and review["maximum_acquisitions"] == 4
        and review["plan_sha256"] == hashlib.sha256(raw_plan).hexdigest()
        and index["schema_version"] == "n11-short-effect-index-v1"
        and index["study_id"] == plan["study_id"]
        and index["plan_sha256"] == review["plan_sha256"]
        and index["review_sha256"] == hashlib.sha256(raw_review).hexdigest(),
        "short_ledger_binding",
    )
    require(len(index["slots"]) == 4, "short_ledger_slots")
    require(index["state"] in ("prepared", "running", "stopped", "completed"), "short_index_state")
    cases = []
    generations = set()
    context = None
    prefix_closed = False
    for i, (slot, record) in enumerate(zip(plan["slots"], index["slots"], strict=True), 1):
        require(all(record[k] == v for k, v in slot.items()), "short_ledger_order")
        require(
            record["state"]
            in ("unstarted", "running", "failed_or_uncertain", "verified", "verified_negative"),
            "short_ledger_state",
        )
        if record["state"] not in ("verified", "verified_negative"):
            prefix_closed = True
            continue
        require(not prefix_closed, "short_verified_after_stopped_prefix")
        name = f"slot-{i}.json"
        require(record["report"] == name, "short_report_path")
        raw = _snapshot(root / name, 16 * 1024 * 1024)
        require(hashlib.sha256(raw).hexdigest() == record["raw_sha256"], "short_raw_hash")
        run = decode_trace_json(raw)
        case = inspect_short_case(run)
        require(
            case["method"] == plan["method"]
            and case["effect_condition"] == slot["effect_condition"]
            and run["context"]["image"] == plan["image"]
            and run["context"]["software_hash"] == review["software_sha256"]
            and run["short_effect"]["producer_revision"] == plan["producer_revision"],
            "short_case_source",
        )
        current = (run["context"], run["browser"])
        require(context is None or context == current, "short_context_drift")
        context = current
        for g in case["bindings"].values():
            key = (g["owner"], g["pipeline"], g["peer"])
            require(key not in generations, "short_generation_reused")
            generations.add(key)
        require(
            (record["state"] == "verified") == (case["health_screen"] == "met"),
            "short_ledger_health",
        )
        cases.append(case)
    complete = (
        len(cases) == 4
        and index["state"] == "completed"
        and review.get("acquisition_authority") is True
        and review.get("state") == "reviewed_for_execution"
    )
    return dict(
        method=plan["method"],
        state="completed" if complete else "incomplete",
        study_id=plan["study_id"],
        slots=index["slots"],
        cases=cases,
        comparison=compare_effects(cases) if complete else None,
        independent_groups=0,
        scientific_acceptance=False,
        live_authority=False,
    )
