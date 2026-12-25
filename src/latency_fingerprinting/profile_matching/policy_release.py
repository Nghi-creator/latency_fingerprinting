"""Load the shared matching policy, deriving all information from the profile policy."""

from copy import deepcopy

from ..config import read_config
from ..json_io import payload_hash
from ..profiles.policy_release import FEATURE_NAMES, passive_run_policy_payload

_APPROVED = read_config("passive_match_policy.json")
SCORING_FEATURES = tuple(_APPROVED["scoring_feature_names"])
if (
    len(SCORING_FEATURES) != 12
    or len(set(SCORING_FEATURES)) != len(SCORING_FEATURES)
    or not set(SCORING_FEATURES) <= set(FEATURE_NAMES)
):
    raise ValueError("invalid scoring feature subset")
DIAGNOSTIC_FEATURES = tuple(name for name in FEATURE_NAMES if name not in SCORING_FEATURES)


def current_policy_payload():
    value = deepcopy(_APPROVED)
    profile = passive_run_policy_payload()
    value.update(
        feature_names=list(FEATURE_NAMES),
        diagnostic_feature_names=list(DIAGNOSTIC_FEATURES),
        profile_policy_hash=profile["content_hash"],
        profile_method_release=profile["method_release"],
        calibration_method_release=profile["calibration_method_release"],
        registry=profile["registry"],
    )
    digest = payload_hash(value)
    value.update(content_hash=digest, policy_id="profile-match-policy-" + digest[7:])
    return value


POLICY_HASH = current_policy_payload()["content_hash"]
