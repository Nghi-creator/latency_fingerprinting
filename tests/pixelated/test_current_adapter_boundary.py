"""Current adapters support the producer's instrumented v2 bundles only."""

import pytest

from latency_fingerprinting.adapters import ingest_pixelated_v2
from latency_fingerprinting.json_io import load_model_file
from latency_fingerprinting.models import ContextKey
from tests.pixelated.support import FIXTURE_ROOT, VALID_BUNDLE, VALID_V2_BUNDLE


def test_current_adapter_rejects_retired_browser_only_v1():
    context = load_model_file(FIXTURE_ROOT / "context.json", ContextKey)
    with pytest.raises(ValueError):
        ingest_pixelated_v2(
            VALID_BUNDLE,
            context=context,
            phase="degraded",
            comparison_case_id="controlled-case-001",
        )


def test_current_adapter_ingests_v2():
    context = load_model_file(FIXTURE_ROOT / "context-v2.json", ContextKey)
    observation = ingest_pixelated_v2(
        VALID_V2_BUNDLE, context=context, phase="degraded", comparison_case_id="controlled-case-001"
    )
    assert observation.source_artifact.bundle_schema_version == "2"
    assert len(observation.measurements) == 31
