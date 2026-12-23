"""Latency-fingerprinting research package."""

from pathlib import Path

__version__ = "0.1.0"

# In source and editable installs, the canonical P0 package lives under legacy.
# Wheels already contain P0 alongside the current package.
_package_dir = Path(__file__).resolve().parent
if _package_dir.parent.name == "src" and not (_package_dir / "p0").is_dir():
    _legacy_dir = _package_dir.parent.parent / "legacy" / "src" / _package_dir.name
    if (_legacy_dir / "p0" / "__init__.py").is_file():
        __path__.append(str(_legacy_dir))

# Preserve historical analyzer and live-probe imports in source and editable installs.
if _package_dir.parent.name == "src":
    _probe_archive = _package_dir.parent.parent / "legacy" / "src" / _package_dir.name / "probe"
    if (_probe_archive / "analytical" / "__init__.py").is_file():
        __path__.append(str(_probe_archive))
