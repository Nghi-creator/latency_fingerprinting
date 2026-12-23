"""Build and exercise the current wheel without importing the checkout."""

import importlib.util
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def check_wheel():
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        if importlib.util.find_spec("hatchling") is not None:
            command = [sys.executable, "-m", "hatchling", "build", "-t", "wheel", "-d", directory]
        else:
            command = [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--wheel-dir",
                directory,
                ".",
            ]
        subprocess.run(command, cwd=PROJECT, check=True)  # noqa: S603
        (wheel,) = temp.glob("*.whl")
        with zipfile.ZipFile(wheel) as archive:
            names = set(archive.namelist())
            config = PROJECT / "src" / "latency_fingerprinting" / "config"
            assert all(
                "latency_fingerprinting/config/" + p.name in names for p in config.glob("*.json")
            )
            assert not any(
                n.startswith(
                    (
                        "legacy/",
                        "tests/",
                        "latency_fingerprinting/scenarios/",
                        "latency_fingerprinting/evaluation/",
                        "latency_fingerprinting/p0/",
                    )
                )
                for n in names
            )
        script = """
import sys
import importlib.util
sys.path.insert(0, sys.argv[1])
import latency_fingerprinting
from latency_fingerprinting.cli import ROOT_MODELS, build_parser
from latency_fingerprinting.config import CONDITION_IDS
from latency_fingerprinting.profiles.policy_release import passive_run_policy_payload
from latency_fingerprinting.profiles import ProfilePolicy
from latency_fingerprinting.profile_matching import ProfileMatchPolicy
from latency_fingerprinting.profile_matching.policy_release import current_policy_payload
assert latency_fingerprinting.__file__.startswith(sys.argv[1])
assert len(ROOT_MODELS) == 10
assert len(CONDITION_IDS) == len(set(CONDITION_IDS))
assert ProfilePolicy.model_validate(passive_run_policy_payload())
assert ProfileMatchPolicy.model_validate(current_policy_payload())
assert build_parser().parse_args(["match-profiles", "--directory", "d", "--snapshot", "s",
                                  "--query-entry-id", "e", "--output", "o"])
assert importlib.util.find_spec("latency_fingerprinting.scenarios") is None
"""
        subprocess.run([sys.executable, "-I", "-c", script, str(wheel)], cwd=temp, check=True)  # noqa: S603


if __name__ == "__main__":
    check_wheel()
