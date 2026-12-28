"""Canonical CLI for passive latency fingerprinting."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .calibration import CalibrationDataset, CalibrationReport
from .calibration.inspection import register_calibration_command
from .calibration.passive_run import PassiveRun
from .commands.measurement_commands import register_measurement_commands
from .commands.profile_commands import register_profile_commands
from .commands.profile_matching_commands import register_profile_matching_commands
from .contracts import ArtifactModel
from .json_io import canonical_json, read_bounded_text, strict_json_loads
from .measurement.metric_registry import (
    DEFAULT_METRIC_REGISTRY_PATH,
    METRIC_REGISTRY_VERSION,
    export_metric_registry,
    metric_registry_drift,
)
from .models import MetricRegistry, Observation
from .profile_matching import ProfileEvaluationResult, ProfileMatchPolicy, ProfileMatchResult
from .profiles import ProfilePolicy, ProfileSnapshot
from .schemas import DEFAULT_SCHEMA_DIRECTORY, SCHEMA_MODELS, export_schemas, schema_drift

CommandHandler = Callable[[argparse.Namespace], None]
ROOT_MODELS = {
    "calibration-dataset-v2": CalibrationDataset,
    "calibration-report-v2": CalibrationReport,
    "passive-calibration-run-v1": PassiveRun,
    "profile-policy-v2": ProfilePolicy,
    "profile-snapshot-v2": ProfileSnapshot,
    "profile-match-policy-v2": ProfileMatchPolicy,
    "profile-match-result-v2": ProfileMatchResult,
    "profile-evaluation-result-v2": ProfileEvaluationResult,
    "observation-window-v2": Observation,
    "metric-registry-v1": MetricRegistry,
}


def _write_json(payload: Any) -> None:
    sys.stdout.write(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _validate(args: argparse.Namespace) -> None:
    text = read_bounded_text(args.path)
    payload = strict_json_loads(text)
    if not isinstance(payload, dict):
        raise ValueError("JSON root must be an object")
    version = payload.get("schemaVersion", payload.get("schema_version"))
    if not isinstance(version, str) or version not in ROOT_MODELS:
        raise ValueError("unsupported current schema version")
    model = ROOT_MODELS[version]
    record = (
        model.model_validate_json(text)
        if issubclass(model, ArtifactModel)
        else model.model_validate(payload)
    )
    sys.stdout.write(canonical_json(record))


def _export_schemas(args: argparse.Namespace) -> None:
    output: Path = args.output
    if args.check:
        drift = schema_drift(output)
        if drift:
            names = ", ".join(sorted(path.name for path in drift))
            raise ValueError(f"schema drift detected: {names}")
        _write_json(
            {
                "checked": sorted(SCHEMA_MODELS),
                "status": "current",
            }
        )
        return

    paths = export_schemas(output)
    _write_json({"exported": [path.name for path in paths], "status": "written"})


def _export_metric_registry(args: argparse.Namespace) -> None:
    output: Path = args.output
    if args.check:
        if metric_registry_drift(output):
            raise ValueError(f"metric registry drift detected: {output.name}")
        _write_json(
            {
                "checked": output.name,
                "registryVersion": METRIC_REGISTRY_VERSION,
                "status": "current",
            }
        )
        return
    path = export_metric_registry(output)
    _write_json(
        {"exported": path.name, "registryVersion": METRIC_REGISTRY_VERSION, "status": "written"}
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="latency-fingerprint",
        description="Passive latency fingerprint measurement, calibration and matching.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="validate a current passive contract")
    validate.add_argument("path", type=Path)
    validate.set_defaults(handler=_validate)
    schemas = subparsers.add_parser("export-schemas", help="write or check current JSON Schemas")
    schemas.add_argument("--output", type=Path, default=DEFAULT_SCHEMA_DIRECTORY)
    schemas.add_argument("--check", action="store_true", help="report drift without writing files")
    schemas.set_defaults(handler=_export_schemas)
    registry = subparsers.add_parser(
        "export-metric-registry", help="write or check the measurement metric registry"
    )
    registry.add_argument("--output", type=Path, default=DEFAULT_METRIC_REGISTRY_PATH)
    registry.add_argument("--check", action="store_true", help="report drift without writing files")
    registry.set_defaults(handler=_export_metric_registry)
    register_measurement_commands(subparsers)
    register_calibration_command(subparsers)
    register_profile_commands(subparsers)
    register_profile_matching_commands(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one CLI command and return a process exit code."""

    parser = build_parser()
    args = parser.parse_args(argv)
    handler: CommandHandler = args.handler
    try:
        handler(args)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


__all__ = ["build_parser", "main"]
