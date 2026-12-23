"""Preserve N3 reference eligibility and conservative match decisions."""

from latency_fingerprinting.analytical.fingerprints import create_fingerprint_v2
from latency_fingerprinting.analytical.matching import match_response_v2
from latency_fingerprinting.analytical.repository import FingerprintRepositoryV2

from .telemetry import save


def reference(case, response, arm):
    ref = create_fingerprint_v2(response, bottleneck_label=arm)
    save(case / "fingerprint.json", ref.model_dump(mode="json", by_alias=True))
    return ref


def score(case, response, refs, policy):
    match = match_response_v2(response, policy, FingerprintRepositoryV2(tuple(refs)))
    save(case / "match.json", match.model_dump(mode="json", by_alias=True))
    pick = match.accepted_label
    return dict(
        prediction=pick,
        top_rank=match.ranked_candidates[0].bottleneck_label if match.ranked_candidates else None,
        reason=match.unknown_reason,
    )
