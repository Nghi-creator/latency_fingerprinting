"""Fit a frozen passive comparator, then score independent local gameplay trials."""

import argparse
import json
import math
import re
from pathlib import Path
from statistics import median

from experiments.n11.queue_only.telemetry import save

CAUSES = ("queue", "variable")
MIN_DOSE = 10
QUEUE_RESPONSE_MS = 75
VARIABLE_RESPONSE_MS = 20
MIN_MARGIN = 0.35
FEATURE_FLOORS = {
    "roundTripTimeMs": 4,
    "jitterMs": 2,
    "jitterBufferDelayMeanMs": 12,
    "availableIncomingBitrateKbps": 100,
    "decodeTimeMeanMs": 0.25,
    "fps": 3,
    "arrival_spread": 10,
}


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def pre_probe_features(raw):
    """Use only baseline browser measurements, with no relay measurement or labels."""
    phases = raw.get("bitrate_phases", {})
    base = phases.get("degraded", {})
    features = {}
    for name in FEATURE_FLOORS:
        values = [r[name] for r in base.get("browser_samples", []) if number(r.get(name))]
        if len(values) >= 2:
            features[name] = median(values)
    rows = [
        r
        for r in phases.get("relief", {}).get("pre_marker_frame_timing")
        or base.get("video_frame_timing", [])
        if number(r.get("receiveTimeMs")) and number(r.get("rtpTimestamp"))
    ]
    if len(rows) >= 8:
        origin = rows[0]
        offsets = sorted(
            r["receiveTimeMs"]
            - origin["receiveTimeMs"]
            - (((r["rtpTimestamp"] - origin["rtpTimestamp"] + 2**31) % 2**32) - 2**31) / 90
            for r in rows
        )
        features["arrival_spread"] = (
            offsets[9 * (len(rows) - 1) // 10] - offsets[(len(rows) - 1) // 10]
        )
    return features


def fit(examples):
    """Per-feature robust centers and a pooled scale from labeled calibration only."""
    model = {}
    for name, floor in FEATURE_FLOORS.items():
        by_class = {
            arm: [row[name] for label, row in examples if label == arm and number(row.get(name))]
            for arm in CAUSES
        }
        if min(map(len, by_class.values())) < 2:
            continue
        centers = {arm: median(values) for arm, values in by_class.items()}
        deviations = [abs(v - centers[arm]) for arm, values in by_class.items() for v in values]
        model[name] = {"centers": centers, "scale": max(floor, 1.4826 * median(deviations))}
    if len(model) < 4 or not {"roundTripTimeMs", "jitterMs"} <= model.keys():
        raise ValueError("not enough independent calibration captures for a passive comparator")
    return model


def passive_prediction(features, model):
    keys = [k for k in model if number(features.get(k))]
    if len(keys) < 4 or not {"roundTripTimeMs", "jitterMs"} <= set(keys):
        return {"first": None, "accepted": None, "margin": None}
    distances = {
        arm: sum(
            min(6, abs(features[k] - model[k]["centers"][arm]) / model[k]["scale"]) for k in keys
        )
        / len(keys)
        for arm in CAUSES
    }
    best, second = sorted(CAUSES, key=distances.__getitem__)
    margin = distances[second] - distances[best]
    return {
        "first": best if margin > 1e-9 else None,
        "accepted": best if margin >= MIN_MARGIN else None,
        "margin": round(margin, 6),
    }


def probe_prediction(passive, arrival_reduction, dose, acknowledged, restored):
    """Use the same passive result unless the independently frozen response gate fires."""
    if not (
        acknowledged
        and restored
        and number(dose)
        and dose >= MIN_DOSE
        and number(arrival_reduction)
    ):
        return {**passive, "probe_used": False}
    if arrival_reduction >= QUEUE_RESPONSE_MS:
        label = "queue"
    elif abs(arrival_reduction) <= VARIABLE_RESPONSE_MS:
        label = "variable"
    else:
        return {**passive, "probe_used": False}
    return {"first": label, "accepted": label, "margin": None, "probe_used": True}


def probe_fallback_prediction(passive, assisted):
    if passive["accepted"] is not None:
        return {**passive, "probe_used": False}
    return assisted


def load_result(root, row):
    case = root / f"{row['slot']}-{row['arm']}-{row['role']}"
    data = json.loads((case / "capture.json").read_text())
    if data.get("status") != "passed":
        raise ValueError("incomplete capture")
    return data["raw_observation"]


def read_root(root):
    root = root.resolve(strict=True)
    evidence = Path("local/evidence").resolve(strict=True)
    if root.parent != evidence:
        raise ValueError("use a private local/evidence capture directory")
    plan = json.loads((root / "plan.json").read_text())
    source = plan.get("video_source", "game")
    if source == "game-replay":
        digest = plan.get("replay_sha256") or ""
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("missing gameplay clip identity")
        source += ":" + digest
    elif source != "game":
        raise ValueError("use gameplay captures, not the synthetic pilot")
    return root, json.loads((root / "report.json").read_text()), source


def calibrate(roots):
    examples = []
    counts = dict.fromkeys(CAUSES, 0)
    used = []
    sources = set()
    for root in sorted({p.resolve() for p in roots}):
        root, report, source = read_root(root)
        sources.add(source)
        used.append(root.name)
        for row in report["results"]:
            if "error" in row or row["role"] != "pulse" or row["arm"] not in CAUSES:
                continue
            features = pre_probe_features(load_result(root, row))
            if features:
                examples.append((row["arm"], features))
                counts[row["arm"]] += 1
    if len(sources) != 1:
        raise ValueError("calibration requires one consistent gameplay source")
    return {
        "video_source": sources.pop(),
        "calibration_runs": used,
        "calibration_counts": counts,
        "model": fit(examples),
        "protocol": {
            "minimum_dose_percent": MIN_DOSE,
            "passive_acceptance_margin": MIN_MARGIN,
            "queue_response_min_ms": QUEUE_RESPONSE_MS,
            "variable_response_abs_max_ms": VARIABLE_RESPONSE_MS,
            "feature_floors": FEATURE_FLOORS,
        },
    }


def counts(predictions, method):
    out = {
        "right_first": 0,
        "wrong_first": 0,
        "tied_or_unavailable": 0,
        "correct": 0,
        "incorrect": 0,
        "unknown": 0,
    }
    for row in predictions:
        p = row[method]
        if p["first"] is None:
            out["tied_or_unavailable"] += 1
        else:
            out["right_first" if p["first"] == row["truth"] else "wrong_first"] += 1
        if p["accepted"] is None:
            out["unknown"] += 1
        else:
            out["correct" if p["accepted"] == row["truth"] else "incorrect"] += 1
    return out


def evaluate(frozen, roots, *, cross_replay=False):
    predictions, sets = [], []
    for root in sorted({p.resolve() for p in roots}):
        root, report, source = read_root(root)
        reference_source = frozen.get("video_source", "game")
        if cross_replay:
            if not (
                source.startswith("game-replay:")
                and reference_source.startswith("game-replay:")
                and source != reference_source
            ):
                raise ValueError("cross-replay scoring requires a distinct recorded gameplay clip")
        elif source != reference_source:
            raise ValueError("gameplay source differs from frozen calibration")
        if root.name in frozen["calibration_runs"]:
            raise ValueError("calibration and evaluation captures must be disjoint")
        by_slot = {r["slot"]: r for r in report["results"]}
        for item in report["control_sets"]:
            rows = [by_slot[i] for i in item["slots"]]
            sets.append(
                {
                    "capture": root.name,
                    **item,
                    "failed_slots": [r["slot"] for r in rows if "error" in r],
                }
            )
            if not item["eligible"]:
                continue
            for row in rows:
                if row["role"] != "pulse":
                    continue
                passive = passive_prediction(
                    pre_probe_features(load_result(root, row)), frozen["model"]
                )
                arrival = item["frame_arrival_reduction_ms"][f"{row['arm']}_pulse"]
                active = probe_prediction(
                    passive,
                    arrival,
                    row.get("video_reduction_percent"),
                    row.get("probe_cut_confirmed"),
                    row.get("probe_restore_confirmed"),
                )
                predictions.append(
                    {
                        "capture": root.name,
                        "slot": row["slot"],
                        "truth": row["arm"],
                        "arrival_reduction_ms": arrival,
                        "passive": passive,
                        "probe_assisted": active,
                        "probe_fallback": probe_fallback_prediction(passive, active),
                    }
                )
    before, after = [counts(predictions, mode) for mode in ("passive", "probe_assisted")]
    return {
        "comparison_scope": "cross-replay" if cross_replay else "same-source",
        "attempted_sets": len(sets),
        "qualified_sets": sum(x["eligible"] for x in sets),
        "scored_cases": len(predictions),
        "passive": before,
        "probe_assisted": after,
        "probe_fallback": counts(predictions, "probe_fallback"),
        "change": {k: after[k] - before[k] for k in before},
        "sets": sets,
        "predictions": predictions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["calibrate", "score"])
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--cross-replay", action="store_true",
        help="score an unchanged model on a distinct recorded gameplay clip",
    )
    parser.add_argument("roots", nargs="+", type=Path)
    args = parser.parse_args()
    if args.stage == "calibrate":
        if args.cross_replay:
            parser.error("--cross-replay is only for scoring")
        result = calibrate(args.roots)
        with args.model.open("x") as f:
            json.dump(result, f, indent=2)
    else:
        if args.out is None:
            parser.error("--out is required to score")
        result = evaluate(
            json.loads(args.model.read_text()), args.roots, cross_replay=args.cross_replay
        )
        save(args.out, result)
    print(json.dumps({k: v for k, v in result.items() if k not in {"sets", "predictions"}}))


if __name__ == "__main__":
    main()
