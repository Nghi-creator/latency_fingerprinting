"""Deterministic JSON Schemas for current versioned data contracts."""

from __future__ import annotations

import json
import os
import stat
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import TypeAlias

from pydantic import BaseModel

from .calibration import CalibrationDataset, CalibrationReport
from .calibration.passive_run import PassiveRun
from .models import MetricRegistry, Observation
from .profile_matching import ProfileEvaluationResult, ProfileMatchPolicy, ProfileMatchResult
from .profiles import ProfilePolicy, ProfileSnapshot

SchemaModel: TypeAlias = type[BaseModel]
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_DIRECTORY = PROJECT_ROOT / "schemas"

SCHEMA_MODELS: Mapping[str, SchemaModel] = {
    "profile_matching/profile-match-policy-v2.schema.json": ProfileMatchPolicy,
    "profile_matching/profile-match-result-v2.schema.json": ProfileMatchResult,
    "profile_matching/profile-evaluation-result-v2.schema.json": ProfileEvaluationResult,
    "profiles/profile-policy-v2.schema.json": ProfilePolicy,
    "profiles/profile-snapshot-v2.schema.json": ProfileSnapshot,
    "calibration/calibration-dataset-v2.schema.json": CalibrationDataset,
    "calibration/calibration-report-v2.schema.json": CalibrationReport,
    "calibration/passive-calibration-run-v1.schema.json": PassiveRun,
    "measurement/metric-registry-v1.schema.json": MetricRegistry,
    "measurement/observation-window-v2.schema.json": Observation,
}


# Published titles and definition names outlive Python class renames.
_PUBLISHED_SCHEMA_NAMES = {
    "Observation": "ObservationWindowV2",
    "ObservationContext": "V2ContextSnapshot",
    "SourceArtifactReference": "SourceArtifactV2",
    "WindowValidity": "WindowValidityV2",
}


def _published_schema(value):
    if isinstance(value, list):
        return [_published_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "$defs":
            item = {
                _PUBLISHED_SCHEMA_NAMES.get(name, name): _published_schema(definition)
                for name, definition in item.items()
            }
        elif key == "title":
            item = _PUBLISHED_SCHEMA_NAMES.get(item, item)
        elif key == "$ref" and item.startswith("#/$defs/"):
            name = item.removeprefix("#/$defs/")
            item = "#/$defs/" + _PUBLISHED_SCHEMA_NAMES.get(name, name)
        else:
            item = _published_schema(item)
        result[key] = item
    return result


def render_schema(model: SchemaModel) -> str:
    """Return one canonical, newline-terminated JSON Schema document."""

    schema = _published_schema(model.model_json_schema(by_alias=True))
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def rendered_schemas() -> dict[str, str]:
    """Return every public schema keyed by its path relative to the schema directory."""

    return {filename: render_schema(model) for filename, model in SCHEMA_MODELS.items()}


def schema_file_path(output_directory: Path, filename: str) -> Path:
    """Resolve the current logical schema path inside an export directory."""
    return output_directory / filename


def _atomic_write_text(path: Path, text: str) -> None:
    """Durably write text to a sibling temporary file before atomic replacement."""

    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temporary_path = Path(temporary_name)
    try:
        destination_mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as temporary_file:
            temporary_file.write(text)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.chmod(temporary_path, destination_mode)
        temporary_path.replace(path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def export_schemas(output_directory: Path = DEFAULT_SCHEMA_DIRECTORY) -> tuple[Path, ...]:
    """Write all generated schemas and return their paths in stable order."""

    output_directory.mkdir(parents=True, exist_ok=True)
    schemas = rendered_schemas()
    paths = tuple(schema_file_path(output_directory, filename) for filename in sorted(schemas))
    for filename, path in zip(sorted(schemas), paths, strict=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(path, schemas[filename])
    return paths


def schema_drift(output_directory: Path = DEFAULT_SCHEMA_DIRECTORY) -> dict[Path, str | None]:
    """Return missing or mismatching schemas, and stale extra schemas as None."""

    drift: dict[Path, str | None] = {}
    schemas = rendered_schemas()
    for filename, expected in schemas.items():
        path = schema_file_path(output_directory, filename)
        if not path.is_file() or path.read_text(encoding="utf-8") != expected:
            drift[path] = expected
    for path in output_directory.rglob("*.schema.json"):
        if path.relative_to(output_directory).as_posix() not in schemas:
            drift[path] = None
    return drift
