"""Current public CLI roots, deterministic failures, and schema exports."""

import importlib.util

import pytest

from latency_fingerprinting.cli import build_parser, main
from latency_fingerprinting.json_io import MAX_JSON_NESTING_DEPTH
from latency_fingerprinting.models import Observation
from tests.models.observation_cases import window_payload


def test_current_validate_roundtrip_and_schema_version(tmp_path, capsys):
    observation = Observation.model_validate(window_payload())
    path = tmp_path / "observation.json"
    path.write_text(observation.model_dump_json(by_alias=True))
    assert main(["validate", str(path)]) == 0
    assert Observation.model_validate_json(capsys.readouterr().out) == observation


@pytest.mark.parametrize(
    "raw",
    [
        '{"schemaVersion":"not-a-current-contract"}',
        '{"schemaVersion":"observation-v2"}',
        '{"schemaVersion":"observation-window-v2","schemaVersion":"different"}',
        "[" * (MAX_JSON_NESTING_DEPTH + 1) + "0" + "]" * (MAX_JSON_NESTING_DEPTH + 1),
    ],
)
def test_invalid_validation_inputs_fail_cleanly(tmp_path, capsys, raw):
    p = tmp_path / "input.json"
    p.write_text(raw)
    assert main(["validate", str(p)]) == 1
    out, err = capsys.readouterr()
    assert not out and err.startswith("error:") and "Traceback" not in err


def test_current_schema_export_and_drift(tmp_path, capsys):
    assert main(["export-schemas", "--output", str(tmp_path)]) == 0
    capsys.readouterr()
    assert main(["export-schemas", "--output", str(tmp_path), "--check"]) == 0
    capsys.readouterr()
    p = tmp_path / "calibration/calibration-dataset-v2.schema.json"
    p.write_text("{}")
    assert main(["export-schemas", "--output", str(tmp_path), "--check"]) == 1
    assert p.read_text() == "{}"
    assert "schema drift" in capsys.readouterr().err


@pytest.mark.parametrize(
    "command",
    [
        "build-response",
        "match",
        "match-v2",
        "evaluate-study",
        "inspect-campaign",
        "fit-passive-queue",
        "inspect-measurements",
    ],
)
def test_retired_command_is_not_registered(command):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args([command])
    assert exc.value.code == 2


def test_no_historical_modules_on_current_import_path():
    for name in (
        "p0",
        "evaluation",
        "scenarios",
        "live_probes",
        "analytical",
        "trace_tools",
        "passive_gating",
    ):
        assert importlib.util.find_spec("latency_fingerprinting." + name) is None


def test_exported_training_and_matching_policies_are_distinct(tmp_path, capsys):
    from latency_fingerprinting.profile_matching.policy import ProfileMatchPolicy
    from latency_fingerprinting.profiles.policy import ProfilePolicy

    assert main(["show-passive-profile-policy"]) == 0
    raw = capsys.readouterr().out
    training = ProfilePolicy.model_validate_json(raw)
    policy = tmp_path / "profile.json"
    policy.write_text(raw)
    assert (
        main(
            [
                "create-profile-snapshot",
                "--policy",
                str(policy),
                "--output",
                str(tmp_path / "draft.json"),
            ]
        )
        == 0
    )
    assert main(["show-passive-match-policy"]) == 0
    matching = ProfileMatchPolicy.model_validate_json(capsys.readouterr().out)
    assert matching.profile_policy_hash == training.content_hash
    assert len(matching.scoring_feature_names) == 13
    assert len(matching.diagnostic_feature_names) == 9


def test_strict_scoring_guard_refuses_partial_or_empty_distances():
    from types import SimpleNamespace

    from latency_fingerprinting.commands.profile_matching_commands import _require_full_scoring
    from latency_fingerprinting.profile_matching.policy_release import SCORING_FEATURES

    def decision(names):
        return SimpleNamespace(common_feature_names=names, reason_codes=())

    _require_full_scoring([decision(SCORING_FEATURES)])
    for names in ((), SCORING_FEATURES[:-1], SCORING_FEATURES[:-1] + ("host.camera_rss_mib",)):
        with pytest.raises(ValueError, match="scoring"):
            _require_full_scoring([decision(SCORING_FEATURES), decision(names)])
    with pytest.raises(ValueError, match="scoring"):
        _require_full_scoring([])


def test_validate_and_file_loader_enforce_passive_artifact_depth_limit(tmp_path, capsys):
    import json

    from latency_fingerprinting.calibration.passive_run import PassiveRun
    from latency_fingerprinting.json_io import load_model_file
    from tests.calibration.test_passive_run_calibration import run_payload

    payload = run_payload("run-depth-test").model_dump(mode="json")
    nested = 0
    for _ in range(35):
        nested = {"nested": nested}
    for window in payload["windows"]:
        window["effective_settings"]["extra"] = nested
    path = tmp_path / "run.json"
    raw = json.dumps(payload)
    path.write_text(raw, encoding="utf-8")
    # The strict artifact decoder used by the calibration inspector rejects it.
    with pytest.raises(ValueError, match="depth 32"):
        PassiveRun.model_validate_json(raw)

    assert main(["validate", str(path)]) == 1
    out, err = capsys.readouterr()
    assert not out and "depth 32" in err and "Traceback" not in err
    with pytest.raises(ValueError, match="depth 32"):
        load_model_file(path, PassiveRun)
