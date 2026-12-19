"""Pinned approved N8 policy, independent of ambient files."""

from copy import deepcopy

from ..analytical.policy_release import payload_hash
from ..passive_distance import MAX_BEST_DISTANCE, MIN_RUNNER_UP_MARGIN

POLICY_HASH = "sha256:b296df5c172d19e9470f64b3546fcb7af54c6623dd5951bc0c652a94e87b95db"
_APPROVED = {
    "calibration_method_release": "n6-calibration-evidence-v1",
    "content_hash": "sha256:b296df5c172d19e9470f64b3546fcb7af54c6623dd5951bc0c652a94e87b95db",
    "evaluation": {
        "accuracy": "correct_groups_over_all_known_truth_groups",
        "automatic_tuning": False,
        "fold_candidate_inventory": "original_training_keys",
        "group_prediction": "unanimous_nonduplicate_response_decisions",
        "modes": ["validation", "final_test", "leave_training_group_out"],
        "refit": "remove_whole_component_then_n7_statistics",
        "trust_promotion": False,
        "truth_coverage": "known_truth_groups_over_all_response_groups",
        "truth_invalid_reasons": ["label_unverified", "effect_unverified", "binding_unverified"],
        "unknown_rate": "unknown_groups_over_all_response_groups",
        "voting_unit": "one_n6_source_group",
    },
    "feature_names": [
        "client.available_incoming_bitrate_kbps",
        "client.decode_time_mean_ms",
        "client.frames_decoded_rate_fps",
        "client.frames_dropped_rate_fps",
        "client.freeze_count_rate_per_min",
        "client.freeze_duration_rate_ms_per_s",
        "client.jitter_buffer_delay_mean_ms",
        "client.received_bitrate_kbps",
        "client.received_fps",
        "encoder.frames_dropped_rate_fps",
        "encoder.frames_in_rate_fps",
        "encoder.frames_out_rate_fps",
        "encoder.queue_level_buffers",
        "host.camera_cpu_percent",
        "host.camera_rss_mib",
        "host.game_cpu_percent",
        "host.game_rss_mib",
        "host.node_cpu_percent",
        "host.node_rss_mib",
        "transport.jitter_ms",
        "transport.packets_lost_rate_per_s",
        "transport.round_trip_time_ms",
    ],
    "gates": {
        "maximum_best_distance": 3.0,
        "minimum_absolute_margin": 0.25,
        "minimum_common_coverage": {"denominator": 4, "numerator": 3},
        "minimum_common_features": 17,
        "minimum_scored_labels": 2,
    },
    "limits": {
        "maximum_candidates": 256,
        "maximum_entries": 256,
        "maximum_features": 22,
        "maximum_json_bytes": 10485760,
        "maximum_json_depth": 32,
        "maximum_refits": 64,
        "maximum_total_candidate_rows": 4096,
        "maximum_total_feature_rows": 5632,
        "maximum_total_refit_candidates": 256,
        "maximum_total_refit_entry_references": 32768,
        "maximum_total_refit_group_values": 32768,
    },
    "method_release": "n8-profile-matching-v1",
    "operating_mode": "offline_provisional",
    "parameter_provenance": "software_provisional",
    "policy_id": (
        "profile-match-policy-b296df5c172d19e9470f64b3546fcb7af54c6623dd5951bc0c652a94e87b95db"
    ),
    "policy_version": "1.0.0",
    "profile_method_release": "n7-profile-statistics-v1",
    "profile_policy_hash": (
        "sha256:8e805ffb205e7808559c0eac30d286f3395f006c358b100aef1e95fc705ec641"
    ),
    "registry": {
        "content_hash": "sha256:50329d193303c271194b28e9164ae8627dd257d7620174c5ab136ba209864884",
        "registry_version": "latency-metrics-v2.0.0",
    },
    "response_policy_hash": (
        "sha256:96457b318cc714f3d9d0d63a35b12548f6e030b10057b2c8e5a3a77e352fe1af"
    ),
    "schema_version": "profile-match-policy-v1",
    "scoring": {
        "absolute_deviation": "exact_binary64_difference_round_once",
        "computed_zero": "positive_zero",
        "distance": "positive_weight_mean_absolute_standardized_deviation",
        "finite_arithmetic": "reject_unrepresentable",
        "imputation": None,
        "label_aggregation": "one_candidate_per_exact_partition_label",
        "margin": "rounded_score_difference_round_once",
        "nonzero_to_zero": "reject",
        "rank_order": ["distance", "label", "profile_id"],
        "scale": "n7_raw_mad",
        "scale_floor": None,
        "shared_features": "intersection_across_all_prequalified_labels",
        "standardized_deviation": "exact_binary64_ratio_round_once",
        "weighted_mean": "exact_binary64_weighted_sum_and_division_round_once",
    },
    "source": {
        "compatibility": "n6_exact_partition_v1",
        "exclude_duplicates": True,
        "label_use": "evaluation_truth_only",
        "overlap": "whole_n6_connected_component_and_receipts",
        "query_roles": ["validation", "final_test"],
        "require_n6_eligible": True,
        "scope": "one_fresh_n6_dataset",
        "snapshot_selection": "one_explicit_revision",
        "snapshot_state": "provisional",
    },
}


def approved_policy_payload():
    value = deepcopy(_APPROVED)
    digest = payload_hash(
        {k: v for k, v in value.items() if k not in ("policy_id", "content_hash")}
    )
    if (
        digest != POLICY_HASH
        or value["content_hash"] != digest
        or value["policy_id"] != "profile-match-policy-" + digest[7:]
    ):
        raise ValueError("unreviewed profile match policy change")
    return value


def passive_policy_payload():
    """A separately identified policy; never reinterpret the frozen v1 release."""
    value = approved_policy_payload()
    value["policy_version"] = "1.1.0"
    value["gates"]["maximum_best_distance"] = MAX_BEST_DISTANCE
    value["gates"]["minimum_absolute_margin"] = MIN_RUNNER_UP_MARGIN
    digest = payload_hash(
        {k: v for k, v in value.items() if k not in ("policy_id", "content_hash")}
    )
    value.update(content_hash=digest, policy_id="profile-match-policy-" + digest[7:])
    return value


def full_registry_passive_policy_payload():
    """Frozen 1.2.0 full-registry replay policy."""
    value = passive_policy_payload()
    value["policy_version"] = "1.2.0"
    value["gates"]["minimum_common_features"] = 0
    value["gates"]["minimum_common_coverage"] = {"denominator": 1, "numerator": 0}
    digest = payload_hash(
        {k: v for k, v in value.items() if k not in ("policy_id", "content_hash")}
    )
    value.update(content_hash=digest, policy_id="profile-match-policy-" + digest[7:])
    return value


# A fixed policy-wide list, not a per-label mask. Registry order is deliberate.
SCORING_FEATURES = (
    "client.decode_time_mean_ms",
    "client.frames_dropped_rate_fps",
    "client.jitter_buffer_delay_mean_ms",
    "client.received_bitrate_kbps",
    "encoder.frames_dropped_rate_fps",
    "encoder.queue_level_buffers",
    "host.camera_cpu_percent",
    "host.game_cpu_percent",
    "host.node_cpu_percent",
    "transport.jitter_ms",
    "transport.packets_lost_rate_per_s",
    "transport.round_trip_time_ms",
)
DIAGNOSTIC_FEATURES = tuple(
    name for name in _APPROVED["feature_names"] if name not in SCORING_FEATURES
)


def current_policy_payload():
    """Score only the selected metrics; retain the rest for diagnostics."""
    value = full_registry_passive_policy_payload()
    value["policy_version"] = "1.3.0"
    value["scoring_feature_names"] = list(SCORING_FEATURES)
    value["diagnostic_feature_names"] = list(DIAGNOSTIC_FEATURES)
    digest = payload_hash(
        {k: v for k, v in value.items() if k not in ("policy_id", "content_hash")}
    )
    value.update(content_hash=digest, policy_id="profile-match-policy-" + digest[7:])
    return value
