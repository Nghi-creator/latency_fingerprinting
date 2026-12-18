import json

import pytest

from latency_fingerprinting.cli import main
from latency_fingerprinting.passive_stages import STAGES, match_stages

MODEL = {
    "features": list(STAGES),
    "profiles": {"normal": [0, 0], "game": [20, 0], "capture": [0, 20]},
    "scale": [20, 20],
    "max_fit_distance": 0.4,
    "min_runner_up_gap": 0.2,
}


@pytest.mark.parametrize(
    ("vector", "accepted", "reason"),
    [
        ([0, 0], "normal", "accepted"),
        ([20, 1], "game", "accepted"),
        ([1, 20], "capture", "accepted"),
        ([20, 20], None, "poor_fit"),
        ([10, 0], None, "ambiguous"),
        ([1, None], None, "insufficient_coverage"),
        ([False, 1], None, "insufficient_coverage"),
    ],
)
def test_frozen_stage_policy(vector, accepted, reason):
    result = match_stages(vector, MODEL)
    assert (result["accepted"], result["reason"]) == (accepted, reason)


def test_rejects_mismatched_model_contract():
    with pytest.raises(ValueError, match="invalid passive stage profiles"):
        match_stages([0, 0], {**MODEL, "features": list(reversed(STAGES))})


def test_distance_boundary():
    result = match_stages([36, 0], MODEL)
    assert result["accepted"] == "game"
    assert result["best_distance"] == 0.4


def test_repo_cli_accepts_label_free_vector(tmp_path, capsys):
    model, query = tmp_path / "profiles.json", tmp_path / "query.json"
    model.write_text(json.dumps(MODEL))
    query.write_text('{"passive_vector":[0,20]}')
    args = ["match-passive-stages", str(query), "--model", str(model)]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["accepted"] == "capture"
    query.write_text('{"passive_vector":[0,20],"case":"capture"}')
    assert main(args) == 1


def test_current_profile_policy_shares_limits_and_archives_coverage():
    from latency_fingerprinting.profile_matching.policy import ProfileMatchPolicy
    from latency_fingerprinting.profile_matching.policy_release import (
        approved_policy_payload,
        current_policy_payload,
        passive_policy_payload,
    )

    old = ProfileMatchPolicy.model_validate(approved_policy_payload())
    previous = ProfileMatchPolicy.model_validate(passive_policy_payload())
    current = ProfileMatchPolicy.model_validate(current_policy_payload())
    assert current.content_hash != old.content_hash
    assert current.gates.maximum_best_distance == MODEL["max_fit_distance"]
    assert current.gates.minimum_absolute_margin == MODEL["min_runner_up_gap"]
    assert old.gates.minimum_common_features == previous.gates.minimum_common_features == 17
    assert current.gates.minimum_common_features == 0
    assert current.gates.minimum_common_coverage.numerator == 0
