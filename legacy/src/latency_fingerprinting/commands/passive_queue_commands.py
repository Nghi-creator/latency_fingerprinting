"""Offline CLI for passive-only queue fingerprint fitting and matching."""

import json
import sys
from pathlib import Path

from ..json_io import read_bounded_text, strict_json_loads
from ..passive_queue import (
    CAUSES,
    FEATURE_FLOORS,
    baseline_features,
    fit,
    number,
    passive_prediction,
)


def _read(path):
    value = strict_json_loads(read_bounded_text(path))
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def _features(path):
    observation = _read(path)
    rows = observation.get("browser_samples")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("expected passive browser samples")
    return baseline_features(observation)


def _model(path):
    model = _read(path).get("model")
    if (
        not isinstance(model, dict)
        or len(model) < 4
        or not {"roundTripTimeMs", "jitterMs"} <= model.keys()
        or not model.keys() <= FEATURE_FLOORS.keys()
    ):
        raise ValueError("invalid passive model")
    for feature, item in model.items():
        if (
            not isinstance(item, dict)
            or not number(item.get("scale"))
            or item["scale"] < FEATURE_FLOORS[feature]
            or not isinstance(centers := item.get("centers"), dict)
            or centers.keys() != set(CAUSES)
            or not all(number(x) for x in centers.values())
        ):
            raise ValueError("invalid passive model")
    return model


def _run(args):
    try:
        if args.command == "fit-passive-queue":
            inputs = [(cause, p.resolve()) for cause in CAUSES for p in getattr(args, cause)]
            if len({path for _, path in inputs}) != len(inputs):
                raise ValueError("calibration requires distinct files")
            examples = [(cause, _features(path)) for cause, path in inputs]
            result = {"model": fit(examples)}
        else:
            result = passive_prediction(_features(args.observation), _model(args.model))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError):
        raise ValueError(f"{args.command}: invalid_input_or_model") from None
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")


def register_passive_queue_commands(subparsers):
    train = subparsers.add_parser(
        "fit-passive-queue", help="fit passive queue and variable-delay fingerprints"
    )
    for cause in CAUSES:
        train.add_argument(f"--{cause}", type=Path, action="append", required=True)
    train.set_defaults(handler=_run)
    match = subparsers.add_parser(
        "match-passive-queue", help="match browser telemetry without changing the stream"
    )
    match.add_argument("observation", type=Path)
    match.add_argument("--model", type=Path, required=True)
    match.set_defaults(handler=_run)
