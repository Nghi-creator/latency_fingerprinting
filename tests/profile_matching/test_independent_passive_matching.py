"""Native matching of independent artificial held-outs; no real accuracy claim."""

import json
import subprocess
import sys

import pytest

from latency_fingerprinting.config import CONDITION_IDS, CONTROL_ID
from latency_fingerprinting.profile_matching import (
    evaluate_profile_snapshot,
    match_profile_snapshot,
)
from latency_fingerprinting.profile_matching.policy_release import current_policy_payload
from latency_fingerprinting.profiles import build_profile_snapshot
from latency_fingerprinting.profiles.policy_release import passive_run_policy_payload
from tests.calibration.test_passive_run_calibration import passive_dataset


def test_match_and_evaluate_independent_heldout_runs(tmp_path):
    path = passive_dataset(tmp_path / "dataset", heldout=True)
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    assert snapshot.lifecycle.state == "provisional"
    policy = current_policy_payload()
    assert len(policy["scoring_feature_names"]) == 12
    for i, label in enumerate((CONTROL_ID, CONDITION_IDS[1])):
        result = match_profile_snapshot(path, snapshot, policy, query_entry_id=f"run-{i}-5")
        assert result.decision.chosen_label == label
        assert result.decision.best_distance == 0
        assert result.decision.query_record_id == f"run-{i}-5"
        assert "host.game_cpu_percent" in result.decision.common_feature_names
        scored = next(c for c in result.decision.candidates if c.label == label)
        assert scored.features["host.game_rss_mib"].reason_codes == ("diagnostic_only",)
    evaluated = evaluate_profile_snapshot(path, snapshot, policy, mode="final_test")
    assert evaluated.counts.correct_groups == 2
    assert evaluated.counts.passive_run_entries == 2
    assert len(evaluated.confusion_matrix) == len(CONDITION_IDS) + 1


def test_native_commands_build_match_and_evaluate_passive_runs(tmp_path):
    path = passive_dataset(tmp_path / "dataset", heldout=True)
    profile_policy = tmp_path / "policy.json"
    export = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "latency_fingerprinting", "show-passive-profile-policy"],
        capture_output=True,
        check=True,
    )
    profile_policy.write_bytes(export.stdout)
    assert json.loads(export.stdout) == passive_run_policy_payload()
    snapshot = tmp_path / "snapshot.json"
    match = tmp_path / "match.json"
    evaluation = tmp_path / "eval.json"
    commands = (
        [
            "build-profiles",
            "--directory",
            str(path),
            "--policy",
            str(profile_policy),
            "--output",
            str(snapshot),
        ],
        [
            "match-profiles",
            "--directory",
            str(path),
            "--snapshot",
            str(snapshot),
            "--query-entry-id",
            "run-0-5",
            "--output",
            str(match),
        ],
        [
            "evaluate-profiles",
            "--directory",
            str(path),
            "--snapshot",
            str(snapshot),
            "--mode",
            "final_test",
            "--output",
            str(evaluation),
        ],
    )
    for command in commands:
        proc = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "latency_fingerprinting", *command],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
    assert json.loads(match.read_text())["decision"]["chosen_label"] == CONTROL_ID
    assert json.loads(evaluation.read_text())["counts"]["correct_groups"] == 2


def test_old_matching_policy_is_rejected():
    from latency_fingerprinting.profile_matching import ProfileMatchPolicy

    policy = current_policy_payload()
    policy["policy_version"] = "1.3.0"
    with pytest.raises(ValueError):
        ProfileMatchPolicy.model_validate(policy)
