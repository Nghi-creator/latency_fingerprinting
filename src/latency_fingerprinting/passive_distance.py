"""Shared passive fingerprint distance: mean of scaled absolute gaps."""

from math import isfinite


def number(value):
    """True only for a finite numeric scalar, not a boolean."""
    return type(value) in (int, float) and isfinite(value)


def normalized_distance(query, center, scales, *, cap=None):
    """The caller determines coverage, scale, and acceptance per frozen policy."""
    terms = (
        abs(value - reference) / scale
        for value, reference, scale in zip(query, center, scales, strict=True)
    )
    if cap is not None:
        terms = (min(cap, term) for term in terms)
    return sum(terms) / len(query)


MAX_BEST_DISTANCE = 0.4
MIN_RUNNER_UP_MARGIN = 0.2


def acceptance_failures(best, gap, *, max_fit=MAX_BEST_DISTANCE, min_margin=MIN_RUNNER_UP_MARGIN):
    """Shared fit and runner-up checks, after coverage and ranking."""
    reasons = []
    if gap is None:
        reasons.append("no_competing_label")
    if best > max_fit:
        reasons.append("distance_exceeded")
    if gap is not None and (gap == 0 or gap < min_margin):
        reasons.append("ambiguous_labels")
    return reasons
