"""Exact approved policy models; self-rehashing altered policy is not approval."""

from typing import Annotated, Literal

from pydantic import Field, StrictBool, model_validator

from ..calibration.contracts import Count, Hash, check_json_size
from ..config import FEATURE_COUNT
from .contracts import FeatureName, Finite, PolicyID, ProfileModel
from .policy_release import SCORING_FEATURES, passive_run_policy_payload


class Registry(ProfileModel):
    registry_version: Literal["latency-metrics-v2.1.0"]
    content_hash: Hash


class Threshold(ProfileModel):
    numerator: Count
    denominator: Count


class SelectionPolicy(ProfileModel):
    input_kind: Literal["passive_run"]
    role: Literal["training"]
    require_n6_eligible: StrictBool
    exclude_duplicates: StrictBool
    mixed_group_labels: Literal["exclude_partition_group"]
    partition_method: Literal["passive_context_v2"]


class StatisticsPolicy(ProfileModel):
    within_group: Literal["median"]
    center: Literal["median"]
    dispersion: Literal["raw_mad"]
    even_median: Literal["exact_binary64_midpoint_round_once"]
    absolute_deviation: Literal["exact_binary64_difference_round_once"]
    empty_feature: Literal["unavailable"]
    zero_dispersion: Literal["retain"]
    dispersion_floor: None
    nonzero_to_zero: Literal["reject"]
    finite_arithmetic: Literal["reject_unrepresentable"]
    computed_zero: Literal["positive_zero"]


class Gates(ProfileModel):
    minimum_training_groups: Count
    minimum_feature_groups: Count
    minimum_feature_availability: Threshold


class Weights(ProfileModel):
    supported: Finite
    excluded: Finite


class ProfilePolicy(ProfileModel):
    schema_version: Literal["profile-policy-v2"]
    method_release: Literal["passive-profile-statistics-v2"]
    policy_id: PolicyID
    content_hash: Hash
    policy_version: Literal["2.3.0"]
    parameter_provenance: Literal["software_provisional"]
    calibration_method_release: Literal["passive-calibration-evidence-v2"]
    registry: Registry
    feature_names: Annotated[
        tuple[FeatureName, ...], Field(min_length=FEATURE_COUNT, max_length=FEATURE_COUNT)
    ]
    required_scoring_features: Annotated[
        tuple[FeatureName, ...],
        Field(min_length=len(SCORING_FEATURES), max_length=len(SCORING_FEATURES)),
    ]
    selection: SelectionPolicy
    statistics: StatisticsPolicy
    gates: Gates
    weights: Weights

    @model_validator(mode="after")
    def approved(self):
        if self.model_dump(mode="json") != passive_run_policy_payload():
            raise ValueError("profile policy is not an approved release")
        check_json_size(self)
        return self
