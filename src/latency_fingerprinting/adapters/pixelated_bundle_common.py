"""Shared strict parsing helpers for Pixelated bundle adapters."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any


class PixelatedBundleError(ValueError):
    """Raised when a bundle cannot safely produce a contract window."""


def measurement_support_key(source: str, raw_field: str) -> str:
    """Map one registry field to its producer manifest support declaration."""
    head, *tail = raw_field.split("_")
    return f"{source}.{head}{''.join(word.capitalize() for word in tail)}"


def required_string(payload: Mapping[str, Any], key: str, source: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise PixelatedBundleError(f"{source} requires a non-empty string {key!r}")
    return value.strip()


def finite_number(value: str, *, source: str) -> float:
    try:
        number = float(value)
    except (OverflowError, ValueError) as error:
        raise PixelatedBundleError(f"{source} must be numeric, received {value!r}") from error
    if not math.isfinite(number):
        raise PixelatedBundleError(f"{source} must be finite")
    return number


def finite_json_number(value: Any, *, source: str) -> float:
    """Validate a decoded JSON number without leaking integer conversion overflow."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PixelatedBundleError(f"{source} must be numeric")
    try:
        number = float(value)
    except OverflowError as error:
        raise PixelatedBundleError(f"{source} must be finite") from error
    if not math.isfinite(number):
        raise PixelatedBundleError(f"{source} must be finite")
    return number


def utc_datetime(value: str, *, source: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise PixelatedBundleError(f"{source} must be an ISO 8601 timestamp") from error
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise PixelatedBundleError(f"{source} must use a UTC offset")
    return parsed


def interval_clocks_agree(
    wall_interval: timedelta,
    elapsed_start_ms: str,
    elapsed_end_ms: str,
    *,
    relative_tolerance: str = "0",
) -> bool:
    """Compare exact CSV milliseconds with integer wall-clock microseconds."""
    wall_us = (
        wall_interval.days * 86400 + wall_interval.seconds
    ) * 1_000_000 + wall_interval.microseconds
    elapsed_us = (Decimal(elapsed_end_ms) - Decimal(elapsed_start_ms)) * 1000
    relative_us = max(abs(wall_us), abs(elapsed_us)) * Decimal(relative_tolerance)
    return abs(wall_us - elapsed_us) <= max(Decimal(1000), relative_us)


__all__ = [
    "PixelatedBundleError",
    "finite_json_number",
    "finite_number",
    "interval_clocks_agree",
    "required_string",
    "utc_datetime",
]
