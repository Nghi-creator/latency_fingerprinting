"""Load the single shared passive profile policy and derive its content identity."""

from ..config import PROFILE_GATES as PROFILE_GATES
from ..config import REGISTRY_CONTENT_HASH, REGISTRY_VERSION, profile_policy_config
from ..config import SCORING_FEATURES as SCORING_FEATURES
from ..json_io import payload_hash

_APPROVED = profile_policy_config()
FEATURE_NAMES = tuple(_APPROVED["feature_names"])
FEATURE_COUNT = len(FEATURE_NAMES)
if not 1 <= FEATURE_COUNT <= 256 or len(set(FEATURE_NAMES)) != FEATURE_COUNT:
    raise ValueError("invalid passive feature inventory")


def passive_run_policy_payload():
    payload = profile_policy_config()
    payload["required_scoring_features"] = list(SCORING_FEATURES)
    payload["registry"] = dict(
        registry_version=REGISTRY_VERSION, content_hash=REGISTRY_CONTENT_HASH
    )
    digest = payload_hash(payload)
    payload.update(content_hash=digest, policy_id="profile-policy-" + digest[7:])
    return payload


POLICY_HASH = passive_run_policy_payload()["content_hash"]
