"""Detached engineering screen; no N5/N6 labels, policy changes or live authority."""

import base64
import hashlib
from statistics import median_low

from ..observability.json import decode_trace_json
from ..observability.trace import StageTraceRecord
from .integrated_game_measurements import browser_window, digest, frame_trace, require

METHOD = "n11-cadence-stage-compatibility-v1"
CONTRAST_METHOD = "n11-stage-observer-contrast-1.0.0"
FAULT_METHOD = "n11-owned-fault-cadence-binding-v1"
SHORT_METHOD = "n11-owned-short-effect-witness-1.0.0"
ACCOUNTED_SHORT_METHOD = "n11-owned-short-effect-witness-2.0.0"
SHORT_METHODS = (SHORT_METHOD, ACCOUNTED_SHORT_METHOD)
PHASES = ("baseline", "during", "restored")
MODES = {
    "engineering-game-unchanged-cost-v2": "unchanged",
    "engineering-game-action-cost-v2": "action",
}
SCHEDULE = dict(
    baseline=3_000_000_000, boundary=6_000_000_000, during=8_000_000_000, restored=14_000_000_000
)


def integer(value):
    require(type(value) is int and 0 <= value <= 2**63 - 1, "invalid_integer")
    return value


def one(events, kind):
    rows = [e for e in events if e.get("kind") == kind]
    require(len(rows) == 1, "event_count")
    return rows[0]


def decode_traces(events, *, method=METHOD, kind="n11_cadence_stage_chunk"):
    result = {}
    for peer in ("first", "second"):
        chunks = [e for e in events if e.get("kind") == kind and e.get("peer") == peer]
        require(0 < len(chunks) <= 175, "trace_chunks_missing")
        first = chunks[0]
        require(type(first["count"]) is int and first["count"] == len(chunks), "trace_chunk_count")
        require(
            all(
                type(c["index"]) is int
                and c["index"] == i
                and c["count"] == len(chunks)
                and c["sha256"] == first["sha256"]
                and c["method"] == method
                and c["live_authority"] is False
                for i, c in enumerate(chunks)
            ),
            "trace_chunk_identity",
        )
        try:
            parts = [base64.b64decode(c["payload"], validate=True) for c in chunks]
        except (ValueError, TypeError) as exc:
            raise ValueError("invalid_trace_chunk") from exc
        require(all(0 < len(p) <= 12000 for p in parts), "trace_chunk_size")
        raw = b"".join(parts)
        require(
            len(raw) <= 2 * 1024 * 1024 and hashlib.sha256(raw).hexdigest() == first["sha256"],
            "trace_hash",
        )
        result[peer] = decode_trace_json(raw)
    require(
        not any(e.get("peer") not in result for e in events if e.get("kind") == kind),
        "trace_peer",
    )
    return result


def native_span(rows, origin, lower, upper, *, allow_zero=False):
    """Use native encoded reads, never host loop timestamps as frame endpoints."""
    seen, selected = {}, []
    previous = None
    for row in rows:
        seq = integer(row["sequence"])
        require(seq > 0, "native_sequence")
        if seq in seen:
            require(seen[seq] == row, "changed_native_observation")
            continue
        require(previous is None or seq > previous, "native_sequence_reversed")
        previous, seen[seq] = seq, row
        body = row["body"]
        read = body["encoded_counter_read"]
        start, end = (integer(read[k]) for k in ("read_start_ns", "read_end_ns"))
        require(
            integer(body["read_start_ns"]) <= start <= end <= integer(body["read_end_ns"])
            and read["method"] == "native-encoded-counter-read-brackets-v1"
            and integer(read["value"]) == integer(body["encoded_buffers"])
            and integer(row["received_ns"]) >= origin + integer(body["read_end_ns"]),
            "native_read_binding",
        )
        if lower <= origin + start <= origin + end <= upper:
            selected.append((origin + start, origin + end, read["value"]))
    require(len(selected) >= 4, "native_span_missing")
    require(
        all(b[0] > a[1] and b[2] >= a[2] for a, b in zip(selected, selected[1:], strict=False)),
        "native_span_reversed",
    )
    first, last = selected[0], selected[-1]
    minimum, maximum = last[0] - first[1], last[1] - first[0]
    require(
        minimum >= 1_500_000_000 and (last[2] >= first[2] if allow_zero else last[2] > first[2]),
        "native_span_short_or_stalled",
    )
    result = dict(
        start_ns=first[1],
        end_ns=last[0],
        frames=last[2] - first[2],
        fps_lower=(last[2] - first[2]) * 1e9 / maximum,
        fps_upper=(last[2] - first[2]) * 1e9 / minimum,
    )
    if allow_zero:
        result.update(duration_min_ns=minimum, duration_max_ns=maximum)
    return result


def stage_intervals(trace, origins, lower, upper):
    require(len(origins) == len(trace.streams), "stream_origin_count")
    durations = []
    for stream, origin in zip(trace.streams, origins, strict=True):
        origin = integer(origin)
        require(
            stream.stop_reason == "completed" and stream.sampling.every_nth_frame == 1,
            "stage_trace_incomplete",
        )
        loss = stream.loss.model_dump()
        require(all(v == 0 for k, v in loss.items() if "dropped" in k), "stage_trace_loss")
        frames = {f.frame_id: f for f in stream.frames}
        pairs = {}
        for e in stream.events:
            if e.boundary in ("capture_output", "pre_encode_queue_enter"):
                pairs.setdefault(e.frame_id, {})[e.boundary] = origin + e.timestamp_ns
        for frame, values in pairs.items():
            if len(values) != 2 or frames[frame].correlation != "exact":
                continue
            a, b = values["capture_output"], values["pre_encode_queue_enter"]
            require(b >= a, "stage_clock_reversed")
            if lower <= a <= b <= upper:
                durations.append(b - a)
    return durations


def stage_pairs(trace, origins, lower, upper):
    durations = stage_intervals(trace, origins, lower, upper)
    require(len(durations) >= 30, "stage_pairs_missing")
    return dict(exact_same_frame_pairs=len(durations), median_stage_delay_ns=median_low(durations))


def _inspect_binding(run, *, diagnostic=False, fault=False, short_effect=False):
    require(sum((diagnostic, fault, short_effect)) <= 1, "exclusive_inspection_scope")
    require(isinstance(run, dict) and run.get("status") == "passed", "incomplete_acquisition")
    condition = MODES.get(run.get("mode"))
    require(
        condition is not None
        and run.get("condition") == condition
        and run.get("live_authority") is False
        and run.get("method") == "n10-contained-game-action-cost-acquisition-v2"
        and run.get("role") == "contained_game_action_cost_not_qualification",
        "compatibility_scope",
    )
    method = (
        run["short_effect"]["method"]
        if short_effect
        else FAULT_METHOD
        if fault
        else CONTRAST_METHOD
        if diagnostic
        else METHOD
    )
    metadata = run[
        "short_effect"
        if short_effect
        else "fault_cadence"
        if fault
        else "stage_observer_contrast"
        if diagnostic
        else "cadence_compatibility"
    ]
    if short_effect:
        require(
            method in SHORT_METHODS
            and condition == "unchanged"
            and metadata["effect_condition"] in ("control", "host_contention", "stage_pacing"),
            "short_effect_scope",
        )
    mechanism = metadata["effect_condition"] if short_effect else metadata.get("fault_condition")
    activations = int(mechanism != "control") if short_effect else (1 if fault else 0)
    if fault:
        require(
            metadata["fault_condition"] in ("host_contention", "stage_pacing"), "fault_condition"
        )
    arm = metadata.get("arm") if diagnostic else "on"
    require(arm in ("off", "on") and (not diagnostic or condition == "unchanged"), "observer_arm")
    digest(run["context"]["image"], prefixed=True)
    digest(run["context"]["software_hash"])
    require(
        type(metadata["container_exit_code"]) is int
        and metadata["container_exit_code"] == 0
        and metadata["cleanup"]["container_removed"] is True
        and metadata["cleanup"]["browser_and_assets_released"] is True,
        "host_cleanup",
    )
    require(
        metadata["method"] == method
        and type(metadata["fault_activations"]) is int
        and metadata["fault_activations"] == activations,
        "compatibility_metadata",
    )
    events = run["events"]
    require(
        isinstance(events, list)
        and len(events) <= 1024
        and not any(e.get("kind") == "failed" for e in events),
        "event_inventory",
    )
    complete, context, schedule, boundary = [
        one(events, k)
        for k in (
            "complete",
            "n11_short_effect_context"
            if short_effect
            else "n11_fault_cadence_context"
            if fault
            else "n11_stage_observer_context"
            if diagnostic
            else "n11_cadence_binding_context",
            "action_cost_schedule",
            "action_cost_boundary",
        )
    ]
    ready = one(events, "camera_ready")
    require(
        ready["source"] == "isolated_game"
        and ready["mode"] == run["mode"]
        and complete["worker_cleanup"] is True
        and complete["game_alive"] is True
        and complete["live_authority"] is False,
        "owned_source_cleanup",
    )
    require(
        context["method"] == method
        and context["live_authority"] is False
        and type(context["fault_activations"]) is int
        and context["fault_activations"] == activations,
        "binding_context",
    )
    origin = integer(context["native_origin_ns"])
    ns = context["time_namespace"]
    require(
        set(ns) == {"device", "inode"} and all(integer(v) >= 0 for v in ns.values()),
        "time_namespace",
    )
    require(
        schedule["schedule"] == SCHEDULE
        and all(type(v) is int for v in schedule["schedule"].values())
        and schedule["condition"] == boundary["condition"] == condition
        and schedule["live_authority"] is boundary["live_authority"] is False,
        "fixed_schedule",
    )
    require(
        type(schedule["actions"]) is int and type(schedule["reserved_ns"]) is int, "integer_budget"
    )
    outcomes = [e for e in events if e.get("kind") == "action_cost_result"]
    if condition == "unchanged":
        require(
            not outcomes
            and boundary["request"] is None
            and schedule["journal_state"] == "absent"
            and schedule["actions"] == schedule["reserved_ns"] == 0,
            "unchanged_has_action",
        )
    else:
        require(len(outcomes) == 1, "action_result_count")
        result = outcomes[0]
        request = boundary["request"]
        require(
            request["target_fps"] == 24
            and request["duration_ns"] == 5_000_000_000
            and result["result"]
            == dict(
                request_id=request["request_id"],
                outcome="completed",
                restoration="verified_by_port",
                reason="duration_elapsed",
                live_authority=False,
            )
            and result["ledger_state"] == schedule["journal_state"] == "clean"
            and result["actions"] == schedule["actions"] == 1
            and result["reserved_ns"] == schedule["reserved_ns"] == 7_000_000_000,
            "action_restoration_budget",
        )
    receipts = decode_traces(
        events,
        method=method,
        kind="n11_short_effect_stage_chunk"
        if short_effect
        else "n11_fault_cadence_stage_chunk"
        if fault
        else "n11_stage_observer_chunk"
        if diagnostic
        else "n11_cadence_stage_chunk",
    )
    traces = {}
    for peer, receipt in receipts.items():
        require(
            receipt["method"] == method
            and receipt["closed"] is True
            and receipt["live_authority"] is False
            and type(receipt["fault_activations"]) is int
            and receipt["fault_activations"]
            == (
                int(mechanism == "stage_pacing" and peer == "first") if fault or short_effect else 0
            )
            and receipt["time_namespace"] == ns,
            "trace_binding",
        )
        if fault or short_effect:
            require(
                receipt["fault_condition"] == mechanism
                and receipt["producer_revision"] == metadata["producer_revision"]
                and receipt["worker_fault_applied"]
                is (mechanism == "stage_pacing" and peer == "first"),
                "actual_fault_worker_binding",
            )
        if diagnostic:
            require(
                receipt["arm"] == arm
                and receipt["producer_revision"] == metadata["producer_revision"]
                and type(receipt["installed_stage_probes"]) is int
                and receipt["installed_stage_probes"] == (5 if arm == "on" else 0)
                and receipt["preparation"] == ["NULL", "READY"],
                "actual_observer_binding",
            )
        if arm == "off":
            require(
                receipt["trace"] is None and receipt["stream_origins_ns"] == [],
                "off_has_stage_trace",
            )
            continue
        trace = StageTraceRecord.model_validate(receipt["trace"])
        require(
            trace.producer_version == metadata["producer_revision"]
            and trace.provenance == "producer_capture",
            "trace_source",
        )
        traces[peer] = trace
    phases, identities, prior_endpoints = [], None, {}
    native = [e for e in events if e.get("kind") == "control_native"]
    require([n["phase"] for n in native] == list(PHASES), "native_phase_order")
    require([w["phase"] for w in run["control_windows"]] == list(PHASES), "browser_phase_order")
    for phase, sample, browser in zip(PHASES, native, run["control_windows"], strict=True):
        edges = [e for e in schedule["edges"] if e["label"] in (phase + "_start", phase + "_end")]
        require([e["label"] for e in edges] == [phase + "_start", phase + "_end"], "phase_edges")
        lower, upper = [origin + integer(e["at_ns"]) for e in edges]
        require(2_500_000_000 <= upper - lower <= 3_000_000_000, "phase_duration")
        require(identities is None or identities == sample["worker_identities"], "worker_replaced")
        identities = sample["worker_identities"]
        require(
            set(identities) == {"first", "second"} and identities["first"] != identities["second"],
            "worker_inventory",
        )
        peers = {}
        for index, peer in enumerate(("first", "second")):
            target = 24 if phase == "during" and condition == "action" and peer == "first" else 30
            workers = [row["workers"][peer] for row in sample["samples"]]
            require(10 <= len(workers) <= 14, "native_sample_bounds")
            receipt = receipts[peer]
            for w in workers:
                expected = dict(
                    configured_fps=target,
                    negotiated_fps=target,
                    width=640,
                    height=480,
                    target_bitrate=1500000,
                    cpu_used=6,
                    max_quantizer=48,
                )
                body = w["native_observation"]["body"]
                require(
                    w["native_generation"] == receipt["generation"]
                    and w["settings"] == expected
                    and all(
                        type(w["settings"][k]) is int and body[k] == v for k, v in expected.items()
                    )
                    and body["state"] == "playing"
                    and body["connection_state"] == "connected",
                    "native_context",
                )
            span = native_span(
                [w["native_observation"] for w in workers],
                integer(receipt["worker_origin_ns"]),
                lower,
                upper,
                allow_zero=diagnostic or fault or short_effect,
            )
            first_body = workers[0]["native_observation"]["body"]
            last_body = workers[-1]["native_observation"]["body"]
            if peer in prior_endpoints:
                prev = prior_endpoints[peer]
                require(
                    first_body["read_start_ns"] > prev["read_end_ns"]
                    and first_body["encoded_buffers"] >= prev["encoded_buffers"],
                    "native_cross_phase_reset",
                )
            prior_endpoints[peer] = last_body
            if arm == "off":
                stage = dict(state="unavailable", reason="observer_disabled")
            elif diagnostic or fault or short_effect:
                intervals = stage_intervals(
                    traces[peer], receipt["stream_origins_ns"], span["start_ns"], span["end_ns"]
                )
                require(bool(intervals) or span["frames"] == 0, "missing_on_window_stage_evidence")
                stage = dict(
                    exact_same_frame_pairs=len(intervals),
                    median_stage_delay_ns=median_low(intervals) if intervals else None,
                    support="at_least_30_pairs" if len(intervals) >= 30 else "insufficient_pairs",
                )
            else:
                stage = stage_pairs(
                    traces[peer], receipt["stream_origins_ns"], span["start_ns"], span["end_ns"]
                )
            view = browser_window(browser["quality"][index], target)
            peers[peer] = dict(
                native=span,
                stage=stage,
                browser=view,
                met=view["met"]
                and span["fps_lower"] >= 0.9 * target
                and span["fps_upper"] <= 1.1 * target,
            )
        phases.append(dict(phase=phase, peers=peers))
    require(len(run["continuity"]) == 2, "continuity_inventory")
    continuity = [frame_trace(t, continuous=True) for t in run["continuity"]]
    met = all(v["met"] for p in phases for v in p["peers"].values()) and all(
        c["met"] for c in continuity
    )
    result = dict(
        method=method,
        state="met" if met else "not_met",
        condition=condition,
        phases=phases,
        continuity=continuity,
        live_authority=False,
        scientific_acceptance=False,
        claim="short healthy binding compatibility only; no fault or diagnostic qualification",
    )
    if diagnostic or fault or short_effect:
        result["bindings"] = {peer: r["generation"] for peer, r in receipts.items()}
    return result


def inspect_cadence_compatibility(run):
    return _inspect_binding(run)
