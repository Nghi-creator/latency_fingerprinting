"""Frozen passive matching for queueing versus variable path delay."""

from statistics import median

from .passive_distance import acceptance_failures, normalized_distance, number

CAUSES = ("queue", "variable")
FEATURE_FLOORS = {
    "roundTripTimeMs": 4,
    "jitterMs": 2,
    "jitterBufferDelayMeanMs": 12,
    "availableIncomingBitrateKbps": 100,
    "decodeTimeMeanMs": 0.25,
    "fps": 3,
    "arrival_spread": 10,
}


def baseline_features(base, *, frame_timing=None):
    """Extract browser features from a passive observation."""
    features = {}
    for name in FEATURE_FLOORS:
        values = [r[name] for r in base.get("browser_samples", []) if number(r.get(name))]
        if len(values) >= 2:
            features[name] = median(values)
    rows = [
        r
        for r in (frame_timing or base.get("video_frame_timing", []))
        if number(r.get("receiveTimeMs")) and number(r.get("rtpTimestamp"))
    ]
    if len(rows) >= 8:
        origin = rows[0]
        offsets = sorted(
            r["receiveTimeMs"]
            - origin["receiveTimeMs"]
            - (((r["rtpTimestamp"] - origin["rtpTimestamp"] + 2**31) % 2**32) - 2**31) / 90
            for r in rows
        )
        features["arrival_spread"] = (
            offsets[9 * (len(rows) - 1) // 10] - offsets[(len(rows) - 1) // 10]
        )
    return features


def fit(examples):
    """Per-feature robust centers and a pooled scale from labeled calibration only."""
    model = {}
    for name, floor in FEATURE_FLOORS.items():
        by_class = {
            arm: [row[name] for label, row in examples if label == arm and number(row.get(name))]
            for arm in CAUSES
        }
        if min(map(len, by_class.values())) < 2:
            continue
        centers = {arm: median(values) for arm, values in by_class.items()}
        deviations = [abs(v - centers[arm]) for arm, values in by_class.items() for v in values]
        model[name] = {"centers": centers, "scale": max(floor, 1.4826 * median(deviations))}
    if len(model) < 4 or not {"roundTripTimeMs", "jitterMs"} <= model.keys():
        raise ValueError("not enough independent calibration captures for a passive comparator")
    return model


def passive_prediction(features, model):
    keys = [k for k in model if number(features.get(k))]
    if len(keys) < 4 or not {"roundTripTimeMs", "jitterMs"} <= set(keys):
        return {"first": None, "accepted": None, "margin": None}
    distances = {
        arm: normalized_distance(
            [features[k] for k in keys],
            [model[k]["centers"][arm] for k in keys],
            [model[k]["scale"] for k in keys],
        )
        for arm in CAUSES
    }
    best, second = sorted(CAUSES, key=distances.__getitem__)
    margin = distances[second] - distances[best]
    return {
        "first": best if margin > 1e-9 else None,
        "accepted": best if not acceptance_failures(distances[best], margin) else None,
        "margin": round(margin, 6),
        "best_distance": distances[best],
    }
