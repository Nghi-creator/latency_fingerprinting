"""Native matching of independent artificial held-outs; no real accuracy claim."""

import json
import math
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


@pytest.mark.parametrize(
    ("best", "gap", "expected"),
    [
        (4.0, 0.15, []),
        (math.nextafter(4.0, math.inf), 0.15, ["distance_exceeded"]),
        (4.0, math.nextafter(0.15, 0.0), ["ambiguous_labels"]),
        (1.0, 0.16, []),
        (0.0, 0.0, ["ambiguous_labels"]),
        (0.0, None, ["no_competing_label"]),
    ],
)
def test_approved_acceptance_boundaries(best, gap, expected):
    from latency_fingerprinting.profile_matching.passive_distance import acceptance_failures

    gates = current_policy_payload()["gates"]
    assert (
        acceptance_failures(
            best,
            gap,
            max_fit=gates["maximum_best_distance"],
            min_margin=gates["minimum_absolute_margin"],
        )
        == expected
    )


@pytest.mark.parametrize("version", ["1.3.0", "2.2.0"])
def test_old_matching_policy_is_rejected(version):
    from latency_fingerprinting.profile_matching import ProfileMatchPolicy

    policy = current_policy_payload()
    policy["policy_version"] = version
    with pytest.raises(ValueError):
        ProfileMatchPolicy.model_validate(policy)


def test_measured_constants_build_but_cannot_be_standardized(tmp_path, monkeypatch):
    from tests.calibration import test_passive_run_calibration as cases

    original = cases.run_payload

    def constant(name, offset, phase):
        return original(name, 0, phase)

    monkeypatch.setattr(cases, "run_payload", constant)
    path = passive_dataset(tmp_path / "constant", heldout=True)
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    assert snapshot.lifecycle.state == "provisional"
    for profile in snapshot.profiles:
        assert len(profile.features) == 22
        assert all(f.state == "supported" and f.dispersion == 0 for f in profile.features.values())
    policy = current_policy_payload()
    result = match_profile_snapshot(path, snapshot, policy, query_entry_id="run-0-5")
    assert "zero_scoring_dispersion" in result.decision.reason_codes
    assert result.decision.chosen_label is None
    assert not result.decision.ranked_profile_ids
    assert all(c.distance is None for c in result.decision.candidates)
    evaluation = evaluate_profile_snapshot(path, snapshot, policy, mode="final_test")
    assert all("zero_scoring_dispersion" in d.reason_codes for d in evaluation.decisions)
    snapshot_file = tmp_path / "snapshot.json"
    snapshot_file.write_text(snapshot.model_dump_json())
    output = tmp_path / "result.json"
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "latency_fingerprinting",
            "match-profiles",
            "--directory",
            str(path),
            "--snapshot",
            str(snapshot_file),
            "--query-entry-id",
            "run-0-5",
            "--require-all-scoring",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "zero scoring dispersion" in proc.stderr
    assert not output.exists()
