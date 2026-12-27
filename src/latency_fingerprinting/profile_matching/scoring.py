"""Pure label-blind scoring and exact reconstruction from retained declared values."""

from ..config import FEATURE_COUNT
from ..profiles.arithmetic import median, ratio
from ..profiles.contracts import calibration_excluded
from ..profiles.policy_release import FEATURE_NAMES
from .arithmetic import deviation, margin, mean, standardize
from .passive_distance import acceptance_failures


def pooled_scale(spreads):
    """Share the median of the positive training-profile MADs for one metric."""
    positive = [spread for spread in spreads if spread > 0]
    return median(positive) if positive else 0.0


def contribution(query_value, center, scale):
    absolute = deviation(query_value, center)
    standardized = standardize(absolute, scale) if scale else float(absolute != 0)
    return absolute, standardized


def nearest_training_group(profile, values, common, scales):
    """Choose one whole independent training group, never a mix of its metrics."""
    group_centers = {
        name: {row.group_id: row.median for row in profile.features[name].group_values}
        for name in common
    }
    candidates = []
    for group_id in profile.training_group_ids:
        if any(group_id not in group_centers[name] for name in common):
            raise ValueError("eligible training group lacks required scoring measurements")
        distance = mean(
            [
                contribution(values[name], group_centers[name][group_id], scales[name])[1]
                for name in common
            ]
        )
        candidates.append((distance, group_id))
    return min(candidates)


def query_reasons(entry, mode):
    if entry.input_kind == "missing":
        return ["missing_measurements"]
    reasons = []
    if entry.role not in (
        ("training",) if mode == "leave_training_group_out" else ("validation", "final_test")
    ):
        reasons.append("not_held_out")
    if not entry.eligible:
        reasons.append(calibration_excluded)
    if entry.representative_entry_id != entry.entry_id:
        reasons.append("duplicate_evidence")
    return reasons


def reconstruct_decision(
    evidence,
    query,
    profiles=None,
    *,
    mode="held_out",
    excluded_group_id=None,
    refit_id=None,
    maximum_feature_rows=5632,
    policy=None,
):
    if policy is None:
        from .policy import ProfileMatchPolicy
        from .policy_release import current_policy_payload

        policy = ProfileMatchPolicy.model_validate(current_policy_payload())
    declaration, entry = evidence.entry(query.query_entry_id)
    if mode == "leave_training_group_out" and (
        entry.role != "training" or excluded_group_id != entry.group_id
    ):
        raise ValueError("invalid fold query binding")
    if query.query_artifact_id != declaration.artifact_id:
        raise ValueError("query artifact mismatch")
    identifier = query.query_record_id
    if entry.input_kind == "missing":
        if identifier is not None:
            raise ValueError("missing query cannot invent record")
    elif identifier is None:
        raise ValueError("measured query requires record ID")
    elif identifier != declaration.source_bindings[0].run_id:
        raise ValueError("query run ID mismatch")
    reasons = [] if evidence.snapshot.lifecycle.state == "provisional" else ["snapshot_unavailable"]
    unavailable = query_reasons(entry, mode)
    reasons += unavailable
    values = query.query_feature_values
    if reasons:
        if values is not None:
            raise ValueError("unavailable query exported values")
    elif (
        values is None
        or sum(v is not None for v in values.values()) != entry.eligible_feature_count
    ):
        raise ValueError("query feature count mismatch")
    elif any(values[name] is None for name in policy.scoring_feature_names):
        raise ValueError("eligible query lacks required scoring measurements")
    if mode == "leave_training_group_out" and refit_id is None and not reasons:
        raise ValueError("available fold query requires computed refit")
    profiles = evidence.snapshot.profiles if profiles is None else profiles
    rows, prequalified = [], []
    query_sources, query_receipts = (
        evidence.footprint({entry.group_id}) if entry.group_id is not None else (set(), set())
    )
    for profile in profiles:
        codes = []
        if evidence.snapshot.lifecycle.state != "provisional":
            codes.append("snapshot_unavailable")
        if unavailable:
            codes.append("query_unavailable")
        if profile.partition_id != entry.partition_id:
            codes.append("partition_mismatch")
        if profile.state != "provisional":
            codes.append("profile_rejected")
        groups = set(profile.training_group_ids)
        sources, receipts = evidence.footprint(groups)
        if entry.group_id in groups or query_sources & sources or query_receipts & receipts:
            codes.append("source_overlap")
        row = dict(
            profile_id=profile.profile_id,
            partition_id=profile.partition_id,
            label=profile.label,
            state="excluded",
            reason_codes=codes,
            features=None,
            matched_training_group_id=None,
            weight_sum=None,
            distance=None,
        )
        rows.append(row)
        if not codes:
            prequalified.append((profile, row))
    scoring_features = policy.scoring_feature_names
    common = []
    if not reasons and prequalified:
        common = [
            name
            for name in scoring_features
            if values[name] is not None
            and all(
                p.features[name].state == "supported"
                and p.features[name].weight == 1.0
                and p.features[name].dispersion is not None
                for p, _ in prequalified
            )
        ]
    scales = {
        name: pooled_scale([p.features[name].dispersion for p, _ in prequalified])
        for name in common
    }
    coverage = ratio(len(common), len(scoring_features))
    if not reasons:
        if not prequalified:
            reasons = ["no_compatible_profiles"]
        else:
            gates = policy.gates
            minimum_count = gates.minimum_common_features
            fraction = gates.minimum_common_coverage
            numerator, denominator = fraction.numerator, fraction.denominator
            # All scoring features must remain present, including measured constants.
            if len(common) < max(1, minimum_count):
                reasons.append("insufficient_common_features")
            if len(common) * denominator < len(scoring_features) * numerator:
                reasons.append("insufficient_common_coverage")
            if not reasons and len(prequalified) * FEATURE_COUNT > maximum_feature_rows:
                raise ValueError("profile matching actual feature work exceeds global budget")
            for profile, row in prequalified:
                if reasons:
                    row["reason_codes"] = list(reasons)
                    continue
                distance, group_id = nearest_training_group(profile, values, common, scales)
                features = {}
                for name in FEATURE_NAMES:
                    feature = profile.features[name]
                    codes = []
                    if name not in scoring_features:
                        codes.append("diagnostic_only")
                    else:
                        if values[name] is None:
                            codes.append("query_feature_missing")
                        if feature.state != "supported":
                            codes.append("profile_feature_excluded")
                        if not codes and name not in common:
                            codes.append("not_common_feature")
                    center = next(
                        (g.median for g in feature.group_values if g.group_id == group_id), None
                    )
                    absolute = standardized = None
                    if not codes:
                        absolute, standardized = contribution(values[name], center, scales[name])
                    features[name] = dict(
                        state="excluded" if codes else "included",
                        reason_codes=codes,
                        query_value=values[name],
                        center=center,
                        dispersion=scales[name] if not codes else feature.dispersion,
                        profile_weight=feature.weight,
                        applied_weight=0.0 if codes else 1.0,
                        absolute_deviation=absolute,
                        standardized_deviation=standardized,
                        weighted_contribution=standardized,
                    )
                row.update(
                    state="scored",
                    features=features,
                    matched_training_group_id=group_id,
                    weight_sum=float(len(common)),
                    distance=distance,
                )
    ranked = sorted(
        (r for r in rows if r["state"] == "scored"),
        key=lambda r: (r["distance"], r["label"], r["profile_id"]),
    )
    best = ranked[0] if ranked else None
    runner = ranked[1] if len(ranked) > 1 else None
    gap = margin(runner["distance"], best["distance"]) if runner else None
    if ranked:
        reasons.extend(
            acceptance_failures(
                best["distance"],
                gap,
                max_fit=policy.gates.maximum_best_distance,
                min_margin=policy.gates.minimum_absolute_margin,
            )
        )
    return dict(
        query_entry_id=entry.entry_id,
        query_artifact_id=declaration.artifact_id,
        query_record_id=identifier,
        query_mode=mode,
        excluded_group_id=excluded_group_id,
        refit_id=refit_id,
        query_feature_values=dict(values) if values is not None else None,
        candidates=rows,
        common_feature_names=common,
        common_coverage=coverage,
        ranked_profile_ids=[r["profile_id"] for r in ranked],
        best_label=best["label"] if best else None,
        runner_up_label=runner["label"] if runner else None,
        best_distance=best["distance"] if best else None,
        runner_up_distance=runner["distance"] if runner else None,
        margin=gap,
        state="unknown" if reasons else "provisional_match",
        chosen_label=None if reasons else best["label"],
        reason_codes=reasons,
    )
