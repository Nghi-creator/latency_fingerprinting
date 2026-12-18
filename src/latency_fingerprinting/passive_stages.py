"""Offline matching for a controlled host-versus-capture comparison."""

import json
import sys
from pathlib import Path

from .json_io import read_bounded_text, strict_json_loads
from .passive_distance import (
    MAX_BEST_DISTANCE,
    MIN_RUNNER_UP_MARGIN,
    acceptance_failures,
    normalized_distance,
    number,
)

STAGES = (
    "SDL first draw to publication elapsed, median ms",
    "captured buffer to encoder input elapsed, median ms",
)
CLASSES = ("normal", "game", "capture")


def _vector(value):
    return (
        isinstance(value, (list, tuple))
        and len(value) == len(STAGES)
        and all(number(item) and item >= 0 for item in value)
    )


def match_stages(vector, model):
    """Accept a close, unambiguous profile only when both timings are present."""
    centers = model.get("profiles")
    scales = model.get("scale")
    fit = model.get("max_fit_distance")
    margin = model.get("min_runner_up_gap")
    if (
        model.get("features") != list(STAGES)
        or not isinstance(centers, dict)
        or centers.keys() != set(CLASSES)
        or not all(_vector(center) for center in centers.values())
        or not _vector(scales)
        or not all(scale > 0 for scale in scales)
        or not number(fit)
        or fit != MAX_BEST_DISTANCE
        or not number(margin)
        or margin != MIN_RUNNER_UP_MARGIN
    ):
        raise ValueError("invalid passive stage profiles")
    if not _vector(vector):
        return {"accepted": None, "reason": "insufficient_coverage"}
    distances = {name: normalized_distance(vector, centers[name], scales) for name in CLASSES}
    best, second, _ = sorted(CLASSES, key=distances.__getitem__)
    best_fit = distances[best]
    gap = distances[second] - best_fit
    failures = acceptance_failures(best_fit, gap)
    reason = (
        "poor_fit" if "distance_exceeded" in failures else "ambiguous" if failures else "accepted"
    )
    return {
        "accepted": best if reason == "accepted" else None,
        "reason": reason,
        "best_distance": best_fit,
        "margin": gap,
    }


def _read(path):
    obj = strict_json_loads(read_bounded_text(path))
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    return obj


def _run(args):
    try:
        observation = _read(args.observation)
        if set(observation) != {"passive_vector"}:
            raise ValueError("expected only the passive vector")
        result = match_stages(observation["passive_vector"], _read(args.model))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError):
        raise ValueError("match-passive-stages: invalid_input_or_model") from None
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")


def register_passive_stage_commands(subparsers):
    match = subparsers.add_parser(
        "match-passive-stages", help="match two passive sender-stage timings offline"
    )
    match.add_argument("observation", type=Path)
    match.add_argument("--model", type=Path, required=True)
    match.set_defaults(handler=_run)
