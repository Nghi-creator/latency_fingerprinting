"""Private queue experiment, outside the closed producer condition grammar."""

from pathlib import Path

RELAY = Path(__file__).with_suffix(".cjs")
REFERENCE_ARMS = ("clean", "overflow")
QUERY_ARMS = ("overflow", "clean", "overflow", "clean")
