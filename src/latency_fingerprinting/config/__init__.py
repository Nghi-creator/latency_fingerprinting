"""Shared JSON configuration for the current passive method."""

import hashlib
import json
import re
from importlib.resources import files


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


# Shared eligibility gates are loaded here to avoid a calibration/profile import cycle.
PROFILE_GATES = read_config("passive_profile_policy.json")["gates"]
FEATURE_COUNT = len(read_config("passive_profile_policy.json")["feature_names"])
_REGISTRY = read_config("metric_registry.json")
REGISTRY_CONTENT_HASH = (
    "sha256:"
    + hashlib.sha256(
        (json.dumps(_REGISTRY, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    ).hexdigest()
)
REGISTRY_VERSION = _REGISTRY["registryVersion"]
