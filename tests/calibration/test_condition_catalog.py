"""Active condition catalog comes from config and never accepts historical IDs."""

from typing import get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from latency_fingerprinting.calibration.contracts import Label
from latency_fingerprinting.config import CONDITION_IDS, CONTROL_ID, read_config
from latency_fingerprinting.profile_matching.contracts import LABELS, MAX_MATRIX_SIZE


def test_current_condition_contract_uses_catalog():
    assert get_args(Label) == LABELS == CONDITION_IDS
    assert MAX_MATRIX_SIZE == len(CONDITION_IDS) + 1
    assert CONTROL_ID in CONDITION_IDS
    assert "historical_v1" not in read_config("conditions.json")
    for condition in CONDITION_IDS:
        assert TypeAdapter(Label).validate_python(condition) == condition
    for condition in ("healthy", "host_contention", "render_capture_slowdown"):
        with pytest.raises(ValidationError):
            TypeAdapter(Label).validate_python(condition)
