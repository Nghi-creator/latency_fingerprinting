"""Historical frame-trace models and offline inspection tools."""

from .browser import StageTraceRecordV2, StageTraceSummaryV2
from .summary import StageTraceSummary
from .trace import StageTraceRecord

__all__ = [
    "StageTraceRecord",
    "StageTraceSummary",
    "StageTraceRecordV2",
    "StageTraceSummaryV2",
    "reconstruct_trace",
]


def __getattr__(name: str):
    """Keep the original reconstruction API available for historical callers."""

    if name == "reconstruct_trace":
        from .reconstruct import reconstruct_trace

        return reconstruct_trace
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
