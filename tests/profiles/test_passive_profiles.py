"""Current profile release and independent-group invariants."""

import pytest

from latency_fingerprinting.config import CONTROL_ID
from latency_fingerprinting.json_io import payload_hash
from latency_fingerprinting.profiles import ProfilePolicy, build_profile_snapshot
from latency_fingerprinting.profiles.policy_release import passive_run_policy_payload
from tests.calibration.test_passive_run_calibration import passive_dataset


def test_self_rehashed_policy_is_not_approved():
    raw = passive_run_policy_payload()
    raw["gates"]["minimum_training_groups"] += 1
    digest = payload_hash({k: v for k, v in raw.items() if k not in ("content_hash", "policy_id")})
    raw.update(content_hash=digest, policy_id="profile-policy-" + digest[7:])
    with pytest.raises(ValueError, match="approved release"):
        ProfilePolicy.model_validate(raw)


def test_extreme_heldout_values_do_not_change_training_centers(tmp_path):
    path = passive_dataset(tmp_path / "dataset", heldout=True, heldout_offsets={0: 500, 1: 700})
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    profile = next(p for p in snapshot.profiles if p.label == CONTROL_ID)
    assert len(profile.training_group_ids) == 5
    assert profile.features["host.game_cpu_percent"].center == 82.5
    assert profile.features["host.game_cpu_percent"].dispersion == 10


def test_diagnostic_spread_does_not_gate_scoring_support(tmp_path):
    from latency_fingerprinting.profile_matching.policy_release import (
        DIAGNOSTIC_FEATURES,
        SCORING_FEATURES,
    )
    from latency_fingerprinting.profiles.evidence import Candidate
    from latency_fingerprinting.profiles.reconstruction import fit_profiles

    path = passive_dataset(tmp_path / "dataset")
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    report = snapshot.source_report
    vectors = {item.entry_id: dict(item.feature_values) for item in snapshot.inputs}

    def refit():
        return [
            Candidate.model_validate(row)
            for row in fit_profiles(report, report.entries, vectors, snapshot.policy.content_hash)
        ]

    for row in vectors.values():
        for name in DIAGNOSTIC_FEATURES:
            row[name] = 0.0
    profiles = refit()
    for profile in profiles:
        assert profile.state == "provisional"
        assert all(profile.features[name].dispersion == 0 for name in DIAGNOSTIC_FEATURES)
        assert all(profile.features[name].dispersion > 0 for name in SCORING_FEATURES)
    first = report.entries[0]
    vectors[first.entry_id][SCORING_FEATURES[0]] = None
    failed = next(p for p in refit() if p.label == first.label)
    assert failed.active_feature_count == 21
    assert failed.reason_codes == ("insufficient_scoring_support",)
