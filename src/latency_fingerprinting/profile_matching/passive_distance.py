"""Passive profile fit and runner-up acceptance checks."""


def acceptance_failures(best, gap, *, max_fit, min_margin):
    """Shared fit and runner-up checks, after coverage and ranking."""
    reasons = []
    if gap is None:
        reasons.append("no_competing_label")
    if best > max_fit:
        reasons.append("distance_exceeded")
    if gap is not None and (gap == 0 or gap < min_margin):
        reasons.append("ambiguous_labels")
    return reasons
