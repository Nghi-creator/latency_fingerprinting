"""Legacy isolation preserves the supported import and schema-export contracts."""

from pathlib import Path

from latency_fingerprinting import models
from latency_fingerprinting.p0 import pipeline
from latency_fingerprinting.p0.synthetic import DEFAULT_FIXTURE_DIRECTORY
from latency_fingerprinting.schemas import SCHEMA_MODELS, export_schemas, schema_drift

ROOT = Path(__file__).resolve().parents[2]


def test_p0_implementation_lives_in_legacy_with_public_identity_unchanged():
    assert Path(pipeline.__file__).is_relative_to(ROOT / "legacy/src")
    assert models.ObservationRecord.__module__ == "latency_fingerprinting.p0.models.response"
    assert DEFAULT_FIXTURE_DIRECTORY == ROOT / "legacy/fixtures/p0"


def test_canonical_schemas_are_split_without_losing_portable_exports(tmp_path):
    assert not (ROOT / "schemas/p0").exists()
    assert len(list((ROOT / "legacy/schemas/p0").glob("*.schema.json"))) == 3
    assert schema_drift() == {}
    paths = export_schemas(tmp_path)
    assert {p.relative_to(tmp_path).as_posix() for p in paths} == set(SCHEMA_MODELS)
    assert len(paths) == 42
    assert schema_drift(tmp_path) == {}


def test_probe_analyzer_is_archived_without_changing_legacy_imports():
    from latency_fingerprinting.analytical import matching, policy_release
    from latency_fingerprinting.models import analytical_policy_release

    assert not (ROOT / "src/latency_fingerprinting/analytical").exists()
    assert Path(matching.__file__).is_relative_to(
        ROOT / "legacy/src/latency_fingerprinting/probe/analytical"
    )
    archived_release = policy_release.approved_policy_payload
    assert archived_release is analytical_policy_release.approved_policy_payload


def test_live_probes_are_archived_without_changing_evidence_model_identity():
    from latency_fingerprinting.live_probes import LiveProbeEvidence, inspection

    assert not (ROOT / "src/latency_fingerprinting/live_probes").exists()
    assert Path(inspection.__file__).is_relative_to(
        ROOT / "legacy/src/latency_fingerprinting/probe/live_probes"
    )
    assert SCHEMA_MODELS["live_probes/live-probe-evidence-v1.schema.json"] is LiveProbeEvidence


def test_passive_gating_is_archived_with_its_study_and_schema_imports_available():
    from latency_fingerprinting.evaluation.study import runner
    from latency_fingerprinting.passive_gating import PassiveGateResult, replay, replay_passive_gate

    assert not (ROOT / "src/latency_fingerprinting/passive_gating").exists()
    assert Path(replay.__file__).is_relative_to(ROOT / "legacy/src/latency_fingerprinting")
    assert runner.replay_passive_gate is replay_passive_gate
    assert SCHEMA_MODELS["passive_gating/passive-gate-result-v1.schema.json"] is PassiveGateResult


def test_analytical_response_keeps_the_published_format_after_the_python_rename():
    from latency_fingerprinting.models import AnalyticalResponse

    assert AnalyticalResponse.__name__ == "AnalyticalResponse"
    assert SCHEMA_MODELS["analytical/analytical-response-v2.schema.json"] is AnalyticalResponse


def test_fingerprint_v2_is_archived_without_changing_the_schema_model():
    from latency_fingerprinting.models import fingerprint_v2

    assert not (ROOT / "src/latency_fingerprinting/models/fingerprint_v2.py").exists()
    assert Path(fingerprint_v2.__file__).is_relative_to(ROOT / "legacy/src")
    assert SCHEMA_MODELS["analytical/fingerprint-v2.schema.json"] is fingerprint_v2.FingerprintV2

def test_match_v2_is_archived_without_changing_the_schema_model():
    from latency_fingerprinting.models import match_v2

    assert not (ROOT / "src/latency_fingerprinting/models/match_v2.py").exists()
    assert Path(match_v2.__file__).is_relative_to(ROOT / "legacy/src")
    assert SCHEMA_MODELS["analytical/match-result-v2.schema.json"] is match_v2.MatchResultV2

def test_observation_pair_is_archived_but_single_windows_stay_active():
    from latency_fingerprinting.models import observation, observation_pair_v2

    assert not (ROOT / "src/latency_fingerprinting/models/observation_pair_v2.py").exists()
    assert Path(observation_pair_v2.__file__).is_relative_to(ROOT / "legacy/src")
    assert Path(observation.__file__).is_relative_to(ROOT / "src")
    assert observation.Observation.__name__ == "Observation"
    schema = SCHEMA_MODELS["measurement/observation-v2.schema.json"]
    assert schema is observation_pair_v2.ObservationRecordV2


def test_feature_config_is_archived_but_measurement_keeps_the_number_checker():
    from latency_fingerprinting import measurement
    from latency_fingerprinting.measurement import aggregation, feature_config

    assert not (ROOT / "src/latency_fingerprinting/measurement/feature_config.py").exists()
    assert Path(feature_config.__file__).is_relative_to(ROOT / "legacy/src")
    assert measurement.FeatureNormalizationConfig is feature_config.FeatureNormalizationConfig
    assert measurement.normalize_feature_value is feature_config.normalize_feature_value
    assert aggregation._finite_number is feature_config._finite_number


def test_standalone_trace_tools_are_archived_but_still_registered():
    from latency_fingerprinting import trace_tools
    from latency_fingerprinting.trace_tools import bundle, cli_trace, input, reconstruct

    archive = ROOT / "legacy/src/latency_fingerprinting/trace_tools"
    for module in (bundle, cli_trace, input, reconstruct):
        assert Path(module.__file__).is_relative_to(archive)
    assert trace_tools.reconstruct_trace is reconstruct.reconstruct_trace
    assert not (ROOT / "src/latency_fingerprinting/observability").exists()
    assert not (ROOT / "src/latency_fingerprinting/commands/cli_trace.py").exists()
