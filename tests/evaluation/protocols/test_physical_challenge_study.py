"""Fixed prospective allocation and no implicit collection authority."""

from collections import Counter
from copy import deepcopy

import pytest

from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.protocols.physical_challenge_study import (
    create_physical_study,
    inspect_physical_study,
)


def protocol():
    return create_physical_study(
        study_id="mxs1",
        session_id="one-session",
        source_manifest_hash="sha256:" + "a" * 64,
        image_sha256="sha256:" + "b" * 64,
        excluded_case_ids=sorted(f"n11-raw-old-{i:04d}" for i in range(984)),
    )


def test_fixed_complete_training_and_query_roles():
    p = protocol()
    r = inspect_physical_study(p)
    assert not r["acquisition_authority"]
    assert len(p["cases"]) == 30 and len({c["acquisition_id"] for c in p["cases"]}) == 30
    assert all(c["role"] == "training" for c in p["cases"][:18])
    assert Counter(c["recipe"] for c in p["cases"][18:]) == {
        "control_no_injected_fault": 1,
        "control_owned_identity_delay": 1,
        "control_owned_cpu_pressure": 1,
        "mixed_delay_pressure": 3,
        "delay_to_pressure": 3,
        "pressure_to_delay": 3,
    }
    assert all("condition" not in c for c in p["cases"][18:])


@pytest.mark.parametrize("damage", ["count", "order", "method", "tune", "authority", "exclusion"])
def test_rehashed_scope_changes_are_still_rejected(damage):
    p = deepcopy(protocol())
    if damage == "count":
        p["maximum_acquisitions"] = 31
    elif damage == "order":
        p["cases"].reverse()
    elif damage == "method":
        p["method_content_hash"] = "sha256:" + "f" * 64
    elif damage == "tune":
        p["threshold_tuning_on_queries"] = True
    elif damage == "authority":
        p["acquisition_authority"] = True
    else:
        p["excluded_case_ids"].append(p["cases"][0]["acquisition_id"])
    p["content_hash"] = payload_hash({k: v for k, v in p.items() if k != "content_hash"})
    with pytest.raises(ValueError):
        inspect_physical_study(p)
