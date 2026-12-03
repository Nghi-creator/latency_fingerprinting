"""Separately versioned, read-only stage-observer diagnostic; no healthy acceptance."""

import hashlib
import re
from fractions import Fraction
from pathlib import Path

from ..observability.json import decode_trace_json
from ..scenarios.campaign import _snapshot
from .cadence_compatibility import CONTRAST_METHOD as METHOD
from .cadence_compatibility import PHASES, _inspect_binding, integer
from .integrated_game_measurements import require


def _rates(value):
    frames = integer(value["frames"])
    minimum, maximum = integer(value["duration_min_ns"]), integer(value["duration_max_ns"])
    require(0 < minimum <= maximum, "rate_duration")
    return Fraction(frames * 1_000_000_000, maximum), Fraction(frames * 1_000_000_000, minimum)


def decline(peers):
    require(set(peers) == {"first", "second"}, "both_peers_required")
    values = []
    for baseline, late in peers.values():
        blo, bhi = _rates(baseline)
        llo, lhi = _rates(late)
        if blo == 0:
            return None
        values.append((1 - lhi / blo, 1 - llo / bhi))
    return max(v[0] for v in values), max(v[1] for v in values)


def contrast(on, off):
    return None if on is None or off is None else (on[0] - off[1], on[1] - off[0])


def interval(value):
    if value is None:
        return None
    return dict(
        lower=dict(numerator=str(value[0].numerator), denominator=str(value[0].denominator)),
        upper=dict(numerator=str(value[1].numerator), denominator=str(value[1].denominator)),
        lower_percentage_points=float(value[0] * 100),
        upper_percentage_points=float(value[1] * 100),
        uncertainty="native-read brackets, not statistical confidence",
    )


def inspect_observer_case(run):
    common = _inspect_binding(run, diagnostic=True)
    ready = next(e for e in run["events"] if e["kind"] == "camera_ready")
    require(
        ready["fixture_randomness"] == dict(method="fixed_perl_srand_v1", seed=1)
        and type(ready["fixture_randomness"]["seed"]) is int,
        "fixed_scene_seed",
    )
    phases = {p["phase"]: p["peers"] for p in common["phases"]}
    d = decline(
        {
            peer: (phases[PHASES[0]][peer]["native"], phases[PHASES[-1]][peer]["native"])
            for peer in ("first", "second")
        }
    )
    return dict(
        method=METHOD,
        state="available",
        arm=run["stage_observer_contrast"]["arm"],
        shared_health=common["state"],
        phases=common["phases"],
        continuity=common["continuity"],
        bindings=common["bindings"],
        worst_peer_decline=interval(d),
        primary_unavailable_reason="zero_baseline" if d is None else None,
        live_authority=False,
        scientific_acceptance=False,
        claim=(
            "stage-observer diagnostic only; no cadence action, fault label "
            "or compatibility acceptance"
        ),
    )


def validate_plan(plan):
    require(
        plan["schema_version"] == "n11-stage-observer-plan-v1" and plan["method"] == METHOD,
        "observer_plan_method",
    )
    require(
        type(plan["study_id"]) is str
        and re.fullmatch(r"study-[1-9][0-9]{0,8}", plan["study_id"]) is not None,
        "observer_study_id",
    )
    require(
        type(plan["image"]) is str
        and re.fullmatch(r"sha256:[a-f0-9]{64}", plan["image"]) is not None,
        "observer_image",
    )
    require(
        type(plan["producer_revision"]) is str
        and re.fullmatch(r"[a-f0-9]{40}", plan["producer_revision"]) is not None,
        "observer_revision",
    )
    slots = plan["slots"]
    excluded = plan["excluded_source_ids"]
    require(
        type(slots) is list
        and len(slots) == 4
        and type(excluded) is list
        and 18 <= len(excluded) <= 512,
        "observer_slot_count",
    )
    require(
        all(type(s) is str and re.fullmatch(r"[a-f0-9]{32}", s) is not None for s in excluded),
        "observer_exclusions",
    )
    sources = []
    for i, (slot, arm) in enumerate(zip(slots, ("off", "on", "on", "off"), strict=True)):
        source = slot["source_id"]
        require(
            slot["arm"] == arm
            and slot["pair"] == ("A" if i < 2 else "B")
            and type(source) is str
            and re.fullmatch(r"[a-f0-9]{32}", source) is not None
            and source not in excluded,
            "observer_order_or_source",
        )
        sources.append(source)
    require(len(set(sources)) == 4, "observer_source_reuse")
    return plan


def _unpack(value):
    if value is None:
        return None
    return tuple(
        Fraction(int(value[k]["numerator"]), int(value[k]["denominator"]))
        for k in ("lower", "upper")
    )


def inspect_observer_study(directory):
    root = Path(directory)
    plan_raw = _snapshot(root / "plan.json", 65536)
    plan = validate_plan(decode_trace_json(plan_raw))
    review_raw = _snapshot(root / "review.json", 1024 * 1024)
    review = decode_trace_json(review_raw)
    index = decode_trace_json(_snapshot(root / "index.json", 1024 * 1024))
    digest = hashlib.sha256(plan_raw).hexdigest()
    require(
        review["method"] == METHOD
        and type(review["maximum_acquisitions"]) is int
        and review["maximum_acquisitions"] == 4
        and review["plan_sha256"] == digest
        and index["plan_sha256"] == digest
        and index["review_sha256"] == hashlib.sha256(review_raw).hexdigest()
        and index["schema_version"] == "n11-stage-observer-index-v1"
        and index["study_id"] == plan["study_id"],
        "observer_review_identity",
    )
    records = index["slots"]
    require(
        type(records) is list
        and len(records) == 4
        and index["state"] in ("prepared", "running", "completed", "stopped"),
        "observer_ledger",
    )
    cases = {}
    context = None
    generations = set()
    for i, (slot, record) in enumerate(zip(plan["slots"], records, strict=True), 1):
        require(
            all(record[k] == slot[k] for k in ("arm", "pair", "source_id"))
            and record["state"]
            in ("unstarted", "running", "verified", "verified_negative", "failed_or_uncertain"),
            "observer_slot_identity",
        )
        report_path = root / f"slot-{i}.json"
        if record["state"] not in ("verified", "verified_negative"):
            require(
                index["state"] != "completed"
                and not (record["state"] == "unstarted" and report_path.exists()),
                "observer_ledger_conflict",
            )
            continue
        require(record["report"] == f"slot-{i}.json", "observer_report_name")
        raw = _snapshot(report_path, 16 * 1024 * 1024)
        require(record["raw_sha256"] == hashlib.sha256(raw).hexdigest(), "observer_report_hash")
        run = decode_trace_json(raw)
        case = inspect_observer_case(run)
        require(
            case["arm"] == slot["arm"]
            and (record["state"] == "verified") == (case["shared_health"] == "met")
            and run["context"]["image"] == plan["image"]
            and run["context"]["software_hash"] == review["software_sha256"]
            and run["stage_observer_contrast"]["producer_revision"] == plan["producer_revision"],
            "observer_case_binding",
        )
        current = (run["context"], run["browser"])
        require(context is None or current == context, "observer_context_drift")
        context = current
        for g in case["bindings"].values():
            token = (g["owner"], g["pipeline"], g["peer"])
            require(token not in generations, "observer_generation_reuse")
            generations.add(token)
        cases[i] = case
    pairs = []
    effects = []
    for name, off, on in (("A", 1, 2), ("B", 4, 3)):
        value = (
            contrast(
                _unpack(cases[on]["worst_peer_decline"]), _unpack(cases[off]["worst_peer_decline"])
            )
            if off in cases and on in cases
            else None
        )
        effects.append(value)
        pairs.append(
            dict(
                pair=name,
                state="available" if value is not None else "unavailable",
                effect=interval(value),
            )
        )
    complete = (
        len(cases) == 4
        and index["state"] == "completed"
        and review.get("acquisition_authority") is True
        and review.get("state") == "reviewed_for_execution"
    )
    direction = (
        "unavailable"
        if not complete or any(e is None for e in effects)
        else "consistent_positive_direction"
        if all(e[0] > 0 for e in effects)
        else "consistent_negative_direction"
        if all(e[1] < 0 for e in effects)
        else "unresolved_at_read_precision"
        if any(e[0] <= 0 <= e[1] for e in effects)
        else "discordant"
    )
    return dict(
        method=METHOD,
        study_id=plan["study_id"],
        state="completed" if complete else "incomplete",
        slots=records,
        cases=[dict(slot=i, **c) for i, c in sorted(cases.items())],
        pairs=pairs,
        direction=direction,
        independent_groups=0,
        live_authority=False,
        scientific_acceptance=False,
        claim=(
            "marginal stage-observer association in correlated engineering cases; "
            "no causal or diagnostic acceptance"
        ),
    )
