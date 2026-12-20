"""Independent matched-control witness; never rewrites a legacy scenario effect."""

import hashlib
from fractions import Fraction
from pathlib import Path

from ..observability.json import decode_trace_json
from .campaign import _snapshot, inspect_campaign
from .contention_witness_models import METHOD, WitnessStudyPlan
from .contracts import PHASES, SECOND
from .inspect import inspect_experiment_bundle


def _evidence(value):
    return {
        ref.phase: model
        for ref, model in zip(value.result.artifacts, value.artifacts, strict=True)
        if ref.role == "phase_evidence"
    }


def _totals(evidence, phase):
    item = evidence[phase]
    return (
        sum(row.frames_end - row.frames_start for row in item.intervals),
        item.end_ns - item.start_ns,
    )


def evaluate_pair(control, load):
    """Arithmetic over already inspected evidence; not an empirical truth label."""
    report = dict(
        method_release=METHOD,
        state="unavailable",
        reason="incomplete_evidence",
        checks={},
        legacy_control_effect=control.result.effect.model_dump(mode="json"),
        legacy_load_effect=load.result.effect.model_dump(mode="json"),
    )
    values = (control, load)
    evidence = [_evidence(value) for value in values]
    for value, rows in zip(values, evidence, strict=True):
        if (
            value.result.status != "completed"
            or len(value.result.phases) != 6
            or any(p.state != "complete" for p in value.result.phases)
            or value.result.cleanup.state not in ("restored", "not_required")
            or value.result.cleanup.owned_workers_remaining != 0
            or set(rows) != set(PHASES)
            or any(e.state != "complete" for e in rows.values())
        ):
            return report
        for phase in ("healthy", "degraded", "probe", "recovery"):
            if (
                len(rows[phase].intervals) < 30
                or rows[phase].end_ns - rows[phase].start_ns < 30 * SECOND
            ):
                return report
    checks = {}
    declines = []
    for label, rows in zip(("control", "load"), evidence, strict=True):
        h, ht = _totals(rows, "healthy")
        d, dt = _totals(rows, "degraded")
        r, rt = _totals(rows, "recovery")
        checks[label + "_baseline"] = h * SECOND >= 27 * ht
        checks[label + "_recovery"] = h > 0 and r * ht * 100 >= h * rt * 95
        if label == "control":
            checks["control_comparison_floor"] = d * SECOND >= 27 * dt
            checks["control_recovery_floor"] = r * SECOND >= 27 * rt
        declines.append(1 - Fraction(d * ht, h * dt) if h else None)
    activity = True
    for label, rows in zip(("control", "load"), evidence, strict=True):
        for phase, item in rows.items():
            active = label == "load" and phase in ("degraded", "probe")
            activity = activity and all(
                row.active_workers == (1 if active else 0)
                and (row.worker_cpu_ns > 0 if active else row.worker_cpu_ns == 0)
                for row in item.intervals
            )
    checks["owned_activity"] = activity
    c, d = declines
    checks["control_stable"] = c is not None and c < Fraction(1, 20)
    checks["load_decline"] = d is not None and d >= Fraction(1, 20)
    checks["paired_extra_decline"] = c is not None and d is not None and d - c >= Fraction(1, 20)
    passed = all(checks.values())
    report.update(
        state="qualified" if passed else "failed",
        reason=None if passed else "predicate_failed",
        checks=checks,
        control_decline=float(c) if c is not None else None,
        load_decline=float(d) if d is not None else None,
        extra_decline=float(d - c) if c is not None and d is not None else None,
    )
    return report


def _json(path, bound=1024 * 1024):
    return decode_trace_json(_snapshot(path, bound))


def _budget(receipt):
    if not isinstance(receipt, dict):
        raise ValueError("fixture receipt required")
    start, end = receipt.get("cpu_budget_start"), receipt.get("cpu_budget_end")
    if not isinstance(start, dict) or start != end or start.get("state") != "observed":
        raise ValueError("matching observed budget required")
    if type(start.get("cpu_allocation")) is not int or start["cpu_allocation"] != 1:
        raise ValueError("one-CPU context required")
    limits = start.get("limits")
    if (
        not isinstance(limits, list)
        or not limits
        or any(not isinstance(row, dict) for row in limits)
    ):
        raise ValueError("visible budget required")
    if type(start.get("affinity_cpu_count")) is not int or start["affinity_cpu_count"] < 1:
        raise ValueError("observed affinity required")
    for row in limits:
        if (
            type(row.get("period_us")) is not int
            or row["period_us"] <= 0
            or type(row.get("ancestor_depth")) is not int
            or row["ancestor_depth"] < 0
            or (
                row.get("quota_us") is not None
                and (type(row["quota_us"]) is not int or row["quota_us"] <= 0)
            )
        ):
            raise ValueError("invalid observed budget")
    if limits[-1].get("quota_us") != 100000 or limits[-1].get("period_us") != 100000:
        raise ValueError("declared quota and period required")
    return start


def inspect_contention_witness(directory):
    root = Path(directory)
    plan_bytes = _snapshot(root / "study-plan.json", 1024 * 1024)
    plan = WitnessStudyPlan.model_validate(decode_trace_json(plan_bytes))
    review_bytes = _snapshot(root / "study-review.json", 1024 * 1024)
    review = decode_trace_json(review_bytes)
    index = _json(root / "study-index.json")
    digest = "sha256:" + hashlib.sha256(plan_bytes).hexdigest()
    if (
        not isinstance(review, dict)
        or not isinstance(index, dict)
        or review.get("plan_sha256") != digest
        or review.get("runtime_image") != plan.runtime_image
        or index.get("plan_sha256") != digest
        or index.get("review_sha256") != "sha256:" + hashlib.sha256(review_bytes).hexdigest()
    ):
        raise ValueError("study identity mismatch")
    if (
        index.get("schema_version") != "n11-contention-study-index-v1"
        or index.get("study_id") != plan.study_id
        or index.get("state") not in ("prepared", "running", "completed", "stopped")
    ):
        raise ValueError("invalid study index")
    records = index.get("slots")
    if not isinstance(records, list) or len(records) != 4:
        raise ValueError("complete planned-case ledger required")
    if review.get("method_release") != METHOD or review.get("maximum_acquisitions") != 4:
        raise ValueError("exact method review required")
    values, budgets, legacy, hashes = {}, [], [], set()
    for slot, record in zip(plan.slots, records, strict=True):
        source = slot.campaign_plan.trials[0].source_id
        if not isinstance(record, dict) or (record.get("slot_id"), record.get("source_id")) != (
            slot.slot_id,
            source,
        ):
            raise ValueError("slot identity mismatch")
        if (record.get("condition"), record.get("pair_id")) != (
            slot.condition,
            slot.pair_id,
        ) or record.get("state") not in ("unstarted", "running", "exported", "failed", "uncertain"):
            raise ValueError("slot assignment/state mismatch")
        if record.get("state") != "exported":
            if index["state"] == "completed" or (
                record["state"] == "unstarted" and (root / slot.slot_id).exists()
            ):
                raise ValueError("ledger contradicts retained outputs")
            continue
        if not isinstance(review.get("source_sha256"), dict) or not review["source_sha256"]:
            raise ValueError("reviewed source identity required")
        case = root / slot.slot_id
        result = _json(case / "result.json")
        case_review = _json(case / "review.json")
        if (
            not isinstance(result, dict)
            or not isinstance(case_review, dict)
            or result.get("state") != "exported"
            or not all(
                result.get(key) is True
                for key in ("container_removed", "private_network_removed", "volume_removed")
            )
            or case_review.get("parent_study_sha256") != digest
            or case_review.get("slot_id") != slot.slot_id
            or case_review.get("source_sha256") != review.get("source_sha256")
            or case_review.get("runtime_image") != plan.runtime_image
            or case_review.get("execution_mode") != "contention_witness_case_v1"
        ):
            raise ValueError("case execution/custody mismatch")
        submitted_bytes = _snapshot(case / "reviewed-plan.json", 65536)
        if (
            decode_trace_json(submitted_bytes) != slot.campaign_plan.model_dump(mode="json")
            or case_review.get("plan_sha256")
            != "sha256:" + hashlib.sha256(submitted_bytes).hexdigest()
        ):
            raise ValueError("submitted plan bytes changed")
        fixture = result["fixture"]
        times = [
            fixture.get(k)
            for k in ("fixture_started_ns", "scene_launch_ns", "readiness_observed_ns")
        ]
        if any(type(value) is not int or value < 0 for value in times) or times != sorted(times):
            raise ValueError("startup provenance missing")
        budgets.append(_budget(result.get("fixture", {})))
        campaign = case / "exports" / slot.campaign_plan.campaign_id
        report = inspect_campaign(campaign)
        native_plan = _json(campaign / "campaign-plan.json", 65536)
        if (
            native_plan != slot.campaign_plan.model_dump(mode="json")
            or report["state"] != "finished"
        ):
            raise ValueError("native plan drift")
        native_index = _json(campaign / "campaign-index.json", 65536)
        if len(native_index["trials"]) != 1:
            raise ValueError("single acquisition required")
        reference = native_index["trials"][0]
        archive_hash = reference["sha256"]
        if archive_hash in hashes or archive_hash in plan.excluded_bundle_sha256:
            raise ValueError("old or duplicate archive")
        hashes.add(archive_hash)
        value = inspect_experiment_bundle(campaign / reference["file_name"])
        if (
            value.manifest.provenance != "producer_capture"
            or value.manifest.runtime.kind != "linux_x11"
            or value.manifest.experiment_id
            != ("experiment-" + slot.campaign_plan.campaign_id.split("-")[1])
        ):
            raise ValueError("fresh producer acquisition required")
        values[slot.slot_id] = value
        legacy.append(
            dict(slot_id=slot.slot_id, effect=value.result.effect.model_dump(mode="json"))
        )
    if budgets and any(budget != budgets[0] for budget in budgets):
        raise ValueError("resource context differs across cases")
    if values:
        first = next(iter(values.values())).manifest
        for value in values.values():
            manifest = value.manifest
            if (
                manifest.runtime != first.runtime
                or manifest.trace_policy != first.trace_policy
                or manifest.runtime.cpu_allocation != 1
                or (
                    manifest.runtime.width,
                    manifest.runtime.height,
                    manifest.runtime.fps,
                    manifest.runtime.codec,
                )
                != (1280, 720, 30, "vp8")
            ):
                raise ValueError("capture context mismatch")
    pairs = []
    for control, load in (("slot-1", "slot-2"), ("slot-4", "slot-3")):
        pairs.append(
            evaluate_pair(values[control], values[load])
            if control in values and load in values
            else dict(state="unavailable", reason="missing_pair")
        )
    complete = (
        len(values) == 4
        and index.get("state") == "completed"
        and review.get("acquisition_authority") is True
        and review.get("state") == "reviewed_for_execution"
    )
    state = (
        "unavailable"
        if not complete or any(p["state"] == "unavailable" for p in pairs)
        else "qualified"
        if all(p["state"] == "qualified" for p in pairs)
        else "failed"
    )
    return dict(
        schema_version="n11-contention-witness-report-v1",
        method_release=METHOD,
        study_id=plan.study_id,
        state=state,
        slots=records,
        pairs=pairs,
        legacy_effects=legacy,
        empirical_independent_groups=0,
        scientific_acceptance=False,
        claim="controlled CPU-load-associated media impairment only",
    )
