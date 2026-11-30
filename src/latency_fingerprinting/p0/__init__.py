"""Compatibility namespace for the P0 implementation retained under legacy/src.

Source/editable checkouts extend this namespace to the canonical legacy files.
Built wheels place those same modules directly in this namespace.
"""

from pathlib import Path

_legacy_package = Path(__file__).resolve().parents[3] / "legacy/src/latency_fingerprinting/p0"
if _legacy_package.is_dir():
    __path__.append(str(_legacy_package))
