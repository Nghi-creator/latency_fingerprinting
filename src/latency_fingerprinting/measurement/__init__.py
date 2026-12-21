"""Canonical metric semantics, aggregation and explicit stage-timing support."""

from pkgutil import extend_path as _extend_path
from typing import TYPE_CHECKING

__path__ = _extend_path(__path__, __name__)

if TYPE_CHECKING:
    from .feature_config import FeatureNormalizationConfig, normalize_feature_value

__all__ = ["FeatureNormalizationConfig", "normalize_feature_value"]


def __getattr__(name: str):
    """Keep historical normalization imports without loading them for measurement."""

    if name in __all__:
        from . import feature_config

        return getattr(feature_config, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
