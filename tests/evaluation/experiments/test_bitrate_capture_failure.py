import json
import shutil
import stat
import subprocess

import pytest

from experiments.n11.experiment_scenarios.queue_vs_variable_delay_bitrate import CAPTURE

NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="the staged capture harness requires Node")
@pytest.mark.parametrize("multiline", [True, False])
def test_capture_retains_bounded_private_native_diagnostics(tmp_path, multiline):
    capture_dir = tmp_path / "case"
    capture_dir.mkdir()
    script = tmp_path / "n11" / "bitrateCapture.mjs"
    script.parent.mkdir()
    script.write_text(CAPTURE)
    driver = tmp_path / "n10" / "browser" / "nativeBrowserAcceptance.mjs"
    driver.parent.mkdir(parents=True)
    message = "acceptance phase deadline"
    suffix = "\n" + "x" * 40000 + "\ncamera: worker exited before camera_ready"
    driver.write_text(
        "export async function runNativeBrowserAcceptance() {"
        f" const e = new Error({json.dumps(message + (suffix if multiline else ''))});"
        " e.acquisition = { status: 'failed', events: [] }; throw e; }"
    )
    run = subprocess.run(  # noqa: S603
        [NODE, str(script), str(capture_dir), "unused-test-image"],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
    )
    assert run.returncode == 1
    assert run.stderr.strip() == message
    assert json.loads((capture_dir / "failed-capture.json").read_text())["status"] == "failed"
    detail = capture_dir / "failure-detail.log"
    if multiline:
        assert detail.stat().st_size == 32768
        assert stat.S_IMODE(detail.stat().st_mode) == 0o600
        assert detail.read_text().endswith("camera: worker exited before camera_ready")
    else:
        assert not detail.exists()
