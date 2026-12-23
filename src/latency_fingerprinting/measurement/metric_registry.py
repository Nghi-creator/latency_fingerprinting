"""Canonical metric definitions and deterministic offline registry export/check."""

from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType

from ..config import read_config
from ..models.measurement import MetricDefinition, MetricRegistry

_REGISTRY_CONFIG = read_config("metric_registry.json")
DEFAULT_METRIC_REGISTRY_PATH = (
    Path(__file__).resolve().parents[3] / "schemas/measurement/metric-registry-v1.json"
)


def build_metric_registry() -> MetricRegistry:
    """Construct the registered metric definitions from the shared JSON configuration."""
    return MetricRegistry.model_validate(_REGISTRY_CONFIG)


CANONICAL_METRIC_REGISTRY = build_metric_registry()
METRIC_REGISTRY_VERSION = CANONICAL_METRIC_REGISTRY.registry_version
METRIC_REGISTRY_CREATED_AT = CANONICAL_METRIC_REGISTRY.created_at
METRIC_SEMANTIC_VERSION = CANONICAL_METRIC_REGISTRY.definitions[0].semantic_version
_DEFINITIONS_BY_NAME = MappingProxyType(
    {definition.name: definition for definition in CANONICAL_METRIC_REGISTRY.definitions}
)


def get_metric_definition(name: str) -> MetricDefinition:
    """Resolve only registered names; a P0 delta name cannot silently become a rate."""

    if not isinstance(name, str):
        raise ValueError("registered metric name must be a string")
    try:
        return _DEFINITIONS_BY_NAME[name]
    except KeyError as error:
        raise ValueError(f"unknown registered metric: {name!r}") from error


def render_metric_registry() -> str:
    """Return stable, newline-terminated JSON with contract aliases."""

    payload = CANONICAL_METRIC_REGISTRY.model_dump(mode="json", by_alias=True)
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def export_metric_registry(path: Path = DEFAULT_METRIC_REGISTRY_PATH) -> Path:
    """Atomically replace one artifact using the existing schema writer."""

    path.parent.mkdir(parents=True, exist_ok=True)
    from ..schemas import _atomic_write_text

    _atomic_write_text(path, render_metric_registry())
    return path


def metric_registry_drift(path: Path = DEFAULT_METRIC_REGISTRY_PATH) -> bool:
    """Check exact bytes with bounded reads; never write or create directories."""

    expected = render_metric_registry().encode("utf-8")
    if not path.is_file() or path.stat().st_size != len(expected):
        return True
    with path.open("rb") as source:
        return source.read(len(expected) + 1) != expected


__all__ = [
    "CANONICAL_METRIC_REGISTRY",
    "DEFAULT_METRIC_REGISTRY_PATH",
    "METRIC_REGISTRY_CREATED_AT",
    "METRIC_REGISTRY_VERSION",
    "METRIC_SEMANTIC_VERSION",
    "build_metric_registry",
    "export_metric_registry",
    "get_metric_definition",
    "metric_registry_drift",
    "render_metric_registry",
]
