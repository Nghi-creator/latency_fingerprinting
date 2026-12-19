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
