"""The passive reader never imports the archived scenario protocol."""

import subprocess
import sys


def test_passive_inspection_and_profile_imports_do_not_load_scenarios():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from pathlib import Path
from latency_fingerprinting.calibration import inspect_calibration_dataset
from latency_fingerprinting.profiles import build_profile_snapshot
from latency_fingerprinting.profile_matching import operations
root = Path('fixtures/calibration-v1')
assert inspect_calibration_dataset(root / 'reviewed-roles').report.entries
try:
    inspect_calibration_dataset(root / 'controlled-host')
except ValueError as error:
    assert str(error) == 'invalid_calibration_dataset'
else:
    raise AssertionError('retired experiment accepted')
assert not any('.scenarios' in name for name in sys.modules)
""",
        ],
        check=True,
    )
