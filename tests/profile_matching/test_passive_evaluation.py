"""Evaluation must classify unseen independent acquisitions without training leakage."""

from latency_fingerprinting.config import CONTROL_ID
from latency_fingerprinting.profile_matching import (
    evaluate_profile_snapshot,
    match_profile_snapshot,
)
from latency_fingerprinting.profile_matching.policy_release import current_policy_payload
from latency_fingerprinting.profiles import build_profile_snapshot
from latency_fingerprinting.profiles.policy_release import passive_run_policy_payload
from tests.calibration.test_passive_run_calibration import passive_dataset


def test_wrong_condition_is_not_counted_as_correct(tmp_path):
    path = passive_dataset(tmp_path / "dataset", heldout=True, heldout_offsets={0: 120})
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    result = evaluate_profile_snapshot(path, snapshot, current_policy_payload(), mode="final_test")
    assert result.counts.correct_groups == 1
    assert result.counts.incorrect_groups == 1


def test_leave_training_group_out_never_uses_all_five_groups(tmp_path):
    path = passive_dataset(tmp_path / "dataset", heldout=True)
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    result = evaluate_profile_snapshot(
        path, snapshot, current_policy_payload(), mode="leave_training_group_out"
    )
    assert result.counts.correct_groups < 10


def test_training_query_is_not_a_heldout_prediction(tmp_path):
    path = passive_dataset(tmp_path / "dataset", heldout=True)
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    result = match_profile_snapshot(
        path, snapshot, current_policy_payload(), query_entry_id="run-0-0"
    )
    assert result.decision.chosen_label != CONTROL_ID
