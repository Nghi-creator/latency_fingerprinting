"""Shared numeric validation for current and historical measurements."""

from __future__ import annotations

import math


def _finite_number(value: object, *, name: str) -> float:
    """Return one strict finite real without accepting booleans as numbers."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a real number")
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{name} must be finite") from error
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number
