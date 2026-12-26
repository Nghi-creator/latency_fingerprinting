"""Synthetic planning metadata only, no measurements or classifier results."""

from collections import Counter
from types import SimpleNamespace

import pytest

from experiments.plan import check_groups, slots
from latency_fingerprinting.config import (
    PASSIVE_PROTOCOL,
    PASSIVE_RECORDING_DURATION_MS,
    read_config,
)


def test_fixed_protocol_is_a_shared_immutable_snapshot():
    assert dict(PASSIVE_PROTOCOL) == read_config("passive_protocol.json")
    assert PASSIVE_RECORDING_DURATION_MS == 60_000
    with pytest.raises(TypeError):
        PASSIVE_PROTOCOL["window_count"] = 5
    editable = read_config("passive_protocol.json")
    editable["window_count"] = 5
    assert PASSIVE_PROTOCOL["window_count"] == 6


def test_schedule_has_independent_slots():
    schedule = list(slots())
    assert len({s for s, _, _ in schedule}) == 56
    assert Counter(r for _, r, _ in schedule) == {"training": 35, "final_test": 21}
    assert len({c for _, _, c in schedule}) == 7


@pytest.mark.parametrize("fault", ["duplicate", "split", "label", "role", "missing", "ineligible"])
def test_plan_rejects_mixed_or_incomplete_groups(fault):
    rows = [
        SimpleNamespace(group_id=s, role=r, label=c, eligible=True, partition_id="one")
        for s, r, c in slots()
    ]
    check_groups(rows)
    if fault == "duplicate":
        rows[-1].group_id = rows[0].group_id
    elif fault == "split":
        rows[0].partition_id = "other"
    elif fault == "label":
        rows[0].label = rows[1].label
    elif fault == "role":
        rows[-1].role = "training"
    elif fault == "missing":
        rows.pop()
    else:
        rows[0].eligible = False
    with pytest.raises(ValueError):
        check_groups(rows)
