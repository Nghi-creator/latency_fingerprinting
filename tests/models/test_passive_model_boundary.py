"""Current model inputs use the shared registry and disallow old probe phases."""

import subprocess
import sys

import pytest

from latency_fingerprinting.models import Observation
from tests.models.observation_cases import window_payload


@pytest.mark.parametrize("phase", ["relief", "recovery"])
def test_current_observation_rejects_historical_phase(phase):
    with pytest.raises(ValueError):
        Observation.model_validate(window_payload(phase=phase))


def test_current_model_import_does_not_load_historical_response_modules():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from latency_fingerprinting.models import Observation, MetricRegistry; "
            "assert not any(n.endswith(('analytical_response','observation_pair_v2',"
            "'.p0.models.response')) for n in sys.modules)",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
