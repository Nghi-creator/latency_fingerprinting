"""Regression tests for current exported JSON Schemas."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from latency_fingerprinting.schemas import (
    SCHEMA_MODELS,
    export_schemas,
    render_schema,
    schema_drift,
)


def test_schema_generation_is_deterministic() -> None:
    for model in SCHEMA_MODELS.values():
        assert render_schema(model) == render_schema(model)


def test_checked_in_schemas_match_models() -> None:
    assert schema_drift() == {}


def test_schema_export_uses_sibling_atomic_replacements(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_replace = Path.replace
    replacements: list[tuple[Path, Path]] = []

    def recording_replace(source: Path, target: Path) -> Path:
        destination = Path(target)
        replacements.append((source, destination))
        return original_replace(source, destination)

    monkeypatch.setattr(Path, "replace", recording_replace)

    paths = export_schemas(tmp_path)

    assert len(replacements) == len(SCHEMA_MODELS)
    assert all(source.parent == destination.parent for source, destination in replacements)
    assert all(source != destination for source, destination in replacements)
    assert set(paths) == {destination for _, destination in replacements}
    assert list(tmp_path.rglob(".*.tmp")) == []


def test_schema_export_cleans_temporary_file_when_replacement_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "profiles" / "profile-policy-v2.schema.json"
    target.parent.mkdir()
    target.write_text("existing\n", encoding="utf-8")

    original_replace = Path.replace

    def failing_replace(source: Path, destination: Path) -> Path:
        if destination == target:
            raise OSError("replacement failed")
        return original_replace(source, destination)

    monkeypatch.setattr(Path, "replace", failing_replace)

    with pytest.raises(OSError, match="replacement failed"):
        export_schemas(tmp_path)

    assert target.read_text(encoding="utf-8") == "existing\n"
    assert list(tmp_path.rglob(".*.tmp")) == []


def test_current_export_schema_versions_and_inventory():
    from latency_fingerprinting.cli import ROOT_MODELS

    for name, model in SCHEMA_MODELS.items():
        schema = json.loads(render_schema(model))
        props = schema["properties"]
        version = props.get("schema_version", props.get("schemaVersion"))["const"]
        assert ROOT_MODELS[version] is model
        assert version in name
        assert schema["additionalProperties"] is False
    assert set(SCHEMA_MODELS.values()) == set(ROOT_MODELS.values())


def test_schema_check_rejects_retired_extra_schema(tmp_path: Path) -> None:
    export_schemas(tmp_path)
    stale = tmp_path / "obsolete.schema.json"
    stale.write_text("{}\n", encoding="utf-8")
    assert schema_drift(tmp_path) == {stale: None}
