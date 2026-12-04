"""Detached fault/action coexistence evidence; never an impairment or N6 label."""

from .cadence_compatibility import (
    FAULT_METHOD as METHOD,
)
from .cadence_compatibility import (
    PHASES,
    _inspect_binding,
    decode_traces,
    integer,
    one,
)
from .integrated_game_measurements import require


def inspect_fault_cadence(run):
    common = _inspect_binding(run, fault=True)
    events, metadata = run["events"], run["fault_cadence"]
    sidecar = one(events, "n11_fault_cadence_result")
    context = one(events, "n11_fault_cadence_context")
    schedule = one(events, "action_cost_schedule")
    condition = metadata["fault_condition"]
    require(
        sidecar["method"] == METHOD
        and sidecar["fault_condition"] == condition
        and sidecar["live_authority"] is False
        and sidecar["native_origin_ns"] == context["native_origin_ns"]
        and sidecar["time_namespace"] == context["time_namespace"],
        "fault_sidecar_context",
    )
    receipt = sidecar["receipt"]
    require(
        common["bindings"]["first"] != common["bindings"]["second"],
        "fault_duplicate_peer_generation",
    )
    target = common["bindings"]["first"]
    require(
        receipt["method"] == METHOD
        and receipt["condition"] == condition
        and receipt["generation"] == target
        and receipt["operation_failed"] is False
        and receipt["fault_restoration"] == "verified"
        and receipt["live_authority"] is False
        and receipt["scientific_acceptance"] is False,
        "fault_receipt",
    )
    if condition == "host_contention":
        require(
            receipt["started"] is True
            and type(receipt["active_workers_requested"]) is int
            and receipt["active_workers_requested"] == 1
            and type(receipt["child_failsafe_ns"]) is int
            and receipt["child_failsafe_ns"] == 40_000_000_000
            and receipt["fault_lease_state"] == "clean",
            "pressure_cleanup",
        )
    else:
        traces = decode_traces(events, method=METHOD, kind="n11_fault_cadence_stage_chunk")
        require(
            traces["first"]["samples"] == receipt["samples"]
            and traces["first"]["fault_restoration"] == "verified"
            and traces["first"]["pacing_failed"] is False
            and traces["first"]["pacing_expired"] is False
            and traces["second"]["samples"] == []
            and traces["second"]["fault_restoration"] == "verified",
            "pacing_worker_acknowledgement",
        )
    samples = receipt["samples"]
    require(
        isinstance(samples, list) and [s["phase"] for s in samples] == list(PHASES),
        "fault_phase_inventory",
    )
    rows = sidecar["rows"]
    require(isinstance(rows, list) and 12 <= len(rows) <= 192, "fault_sample_inventory")
    previous = None
    unique = {}
    for row in rows:
        start, end = integer(row["read_start_ns"]), integer(row["read_end_ns"])
        value = row["value"]
        observed = integer(value["observed_at_ns"])
        require(
            start <= end
            and 0 <= end - observed <= 300_000_000
            and (previous is None or start >= previous["read_end_ns"]),
            "fault_read_brackets",
        )
        if previous is not None:
            require(end - previous["read_end_ns"] <= 500_000_000, "fault_sample_gap")
        if condition == "host_contention":
            require(
                type(value["active_workers"]) is int
                and value["active_workers"] == 1
                and start <= observed <= end,
                "pressure_active",
            )
            cpu = integer(value["worker_cpu_ns"])
            if previous is not None:
                require(cpu >= previous["value"]["worker_cpu_ns"], "pressure_cpu_reset")
        else:
            require(
                type(value["sleep_time_us"]) is int
                and value["sleep_time_us"] == 50000
                and value["started"] is True
                and value["failed"] is False
                and value["expired"] is False,
                "pacing_active",
            )
            sequence = integer(value["sequence"])
            require(
                sequence > 0 and (previous is None or sequence >= previous["value"]["sequence"]),
                "pacing_sequence",
            )
            require(
                sequence not in unique or unique[sequence] == value, "pacing_cached_state_changed"
            )
            unique[sequence] = value
        previous = row
    origin = integer(context["native_origin_ns"])
    if common["condition"] == "action":
        outcome = one(events, "action_cost_result")
        result_at = origin + integer(outcome["at_ns"])

        def edge_at(label):
            matched = [e for e in schedule["edges"] if e["label"] == label]
            require(len(matched) == 1, "fault_action_edge_inventory")
            return origin + integer(matched[0]["at_ns"])

        boundary_at = edge_at("boundary")
        during_end = edge_at("during_end")
        restored_start = edge_at("restored_start")
        require(
            result_at >= boundary_at + 5_000_000_000
            and during_end <= result_at <= restored_start
            and rows[0]["value"]["observed_at_ns"] <= boundary_at
            and rows[-1]["value"]["observed_at_ns"] >= result_at - 300_000_000,
            "fault_actual_action_coverage",
        )
    phases = []
    for phase, witness in zip(PHASES, samples, strict=True):
        edges = [e for e in schedule["edges"] if e["label"] in (phase + "_start", phase + "_end")]
        lower, upper = [origin + integer(e["at_ns"]) for e in edges]
        at = integer(witness["observed_at_ns"])
        require(lower - 250_000_000 <= at <= upper, "fault_witness_phase")
        support = [r for r in rows if lower <= r["value"]["observed_at_ns"] <= upper]
        require(
            len({r["value"]["observed_at_ns"] for r in support}) >= 4
            and rows[0]["value"]["observed_at_ns"] <= lower
            and rows[-1]["value"]["observed_at_ns"] >= upper - 300_000_000,
            "fault_window_coverage",
        )
        if condition == "host_contention":
            before = [
                r["value"]["worker_cpu_ns"] for r in rows if r["value"]["observed_at_ns"] <= at
            ]
            after = [
                r["value"]["worker_cpu_ns"] for r in rows if r["value"]["observed_at_ns"] >= at
            ]
            require(
                bool(before)
                and bool(after)
                and before[-1] <= integer(witness["worker_cpu_ns"]) <= after[0],
                "pressure_witness_cpu_brackets",
            )
            require(
                witness["active_workers"] == 1
                and type(witness["active_workers"]) is int
                and integer(witness["worker_cpu_ns"]) >= 0
                and support[-1]["value"]["worker_cpu_ns"] > support[0]["value"]["worker_cpu_ns"],
                "pressure_window_cpu_progress",
            )
        else:
            require(
                type(witness["sleep_time_us"]) is int and witness["sleep_time_us"] == 50000,
                "pacing_window_setting",
            )
        phases.append(dict(phase=phase, mechanism_samples=len(support)))
    stage_supported = all(
        v["stage"]["exact_same_frame_pairs"] >= 30
        for p in common["phases"]
        for v in p["peers"].values()
    )
    return dict(
        method=METHOD,
        state="available",
        coexistence="verified" if stage_supported else "insufficient_stage_support",
        fault_condition=condition,
        cadence_condition=common["condition"],
        health_screen=common["state"],
        phases=common["phases"],
        mechanism_windows=phases,
        continuity=common["continuity"],
        bindings=common["bindings"],
        impairment_qualified=False,
        scientific_acceptance=False,
        live_authority=False,
        claim="owned mechanism/action coexistence only; no fault-effect or diagnostic acceptance",
    )
