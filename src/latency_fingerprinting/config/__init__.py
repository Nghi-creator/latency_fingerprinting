"""Shared JSON configuration for the current passive method."""

import hashlib
import json
import re
from copy import deepcopy
from importlib.resources import files
from types import MappingProxyType


def read_config(filename):
    """Read a packaged config; never use a path supplied by an input artifact."""
    return json.loads(files(__package__).joinpath(filename).read_text(encoding="utf-8"))


def _load():
    obj = read_config("conditions.json")
    if obj.get("schema_version") != "condition-catalog-v1":
        raise ValueError("invalid condition catalog version")
    rows = obj["conditions"]
    if not isinstance(rows, list) or not 2 <= len(rows) <= 64:
        raise ValueError("invalid condition catalog size")
    ids = tuple(row["id"] for row in rows)
    controls = tuple(row["id"] for row in rows if row["role"] == "control")
    if (
        len(set(ids)) != len(ids)
        or len(controls) != 1
        or any(not re.fullmatch(r"[a-z][a-z0-9_]*", value) or len(value) > 64 for value in ids)
        or any(value in ("unknown", "unverified_truth") for value in ids)
        or any(row["role"] not in ("control", "fault") for row in rows)
    ):
        raise ValueError("invalid condition catalog")
    return ids, controls[0]


CONDITION_IDS, CONTROL_ID = _load()


# One immutable protocol snapshot for every consumer in this process. A method release
# must use the same declared capture boundaries in adoption, validation and planning.
def _load_passive_protocol():
    protocol = read_config("passive_protocol.json")
    required = {
        "heldout_runs_per_condition",
        "warmup_ms",
        "window_count",
        "window_duration_ms",
        "min_samples_per_window",
        "max_samples_per_window",
        "min_samples_per_run",
        "max_sample_gap_ms",
        "max_finalize_delay_ms",
    }
    if (
        set(protocol) != required
        or any(type(value) is not int or value <= 0 for value in protocol.values())
        or not 1 <= protocol["window_count"] <= 256
        or protocol["min_samples_per_window"] > protocol["max_samples_per_window"]
        or protocol["min_samples_per_run"]
        > protocol["window_count"] * protocol["max_samples_per_window"]
    ):
        raise ValueError("invalid passive measurement protocol")
    return MappingProxyType(protocol)


PASSIVE_PROTOCOL = _load_passive_protocol()
FIXED_CAPTURE_METHOD_VERSION = "1.3.0"
FIXED_TEMPORAL_CONTRACT = "recording_event_fixed_windows_v1"
PASSIVE_RECORDING_DURATION_MS = (
    PASSIVE_PROTOCOL["window_count"] * PASSIVE_PROTOCOL["window_duration_ms"]
)


# Share the named scoring inventory without importing the profile or matcher models.
_PROFILE = read_config("passive_profile_policy.json")
# Prevent consumers from mutating the approved arithmetic gates, including the
# nested ratio, while still returning detached JSON payloads for serialization.
PROFILE_GATES = MappingProxyType(
    {
        name: MappingProxyType(deepcopy(value)) if isinstance(value, dict) else value
        for name, value in _PROFILE["gates"].items()
    }
)


def profile_policy_config():
    return deepcopy(_PROFILE)


_FEATURE_NAMES = tuple(_PROFILE["feature_names"])
FEATURE_COUNT = len(_FEATURE_NAMES)
SCORING_FEATURES = tuple(read_config("passive_match_policy.json")["scoring_feature_names"])
if (
    len(SCORING_FEATURES) != 13
    or len(set(SCORING_FEATURES)) != len(SCORING_FEATURES)
    or not set(SCORING_FEATURES) <= set(_FEATURE_NAMES)
):
    raise ValueError("invalid scoring feature subset")
_REGISTRY = read_config("metric_registry.json")
REGISTRY_CONTENT_HASH = (
    "sha256:"
    + hashlib.sha256(
        (json.dumps(_REGISTRY, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    ).hexdigest()
)
REGISTRY_VERSION = _REGISTRY["registryVersion"]
