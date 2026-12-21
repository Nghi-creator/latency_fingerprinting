"""Allowed frame events, clocks and accounting rules for historical stage traces."""

from typing import Annotated, ClassVar, Literal

from pydantic import BeforeValidator, Field, model_validator

from ..contracts import (
    ALIAS_MAX as ALIAS_MAX,
)
from ..contracts import (
    MAX_EVENTS as MAX_EVENTS,
)
from ..contracts import (
    MAX_FRAMES as MAX_FRAMES,
)
from ..contracts import (
    SAFE_MAX as SAFE_MAX,
)
from ..contracts import (
    ArtifactModel as TraceModel,
)
from ..contracts import (
    ClockID,
    Count,
    EpochID,
    Positive,
    StreamID,
)
from ..contracts import (
    Commit as Commit,
)
from ..contracts import (
    Float as Float,
)
from ..contracts import (
    FrameID as FrameID,
)
from ..contracts import (
    Hash as Hash,
)
from ..contracts import (
    NonnegativeFloat as NonnegativeFloat,
)
from ..contracts import (
    Provenance as Provenance,
)
from ..contracts import (
    RunID as RunID,
)
from ..contracts import (
    SessionID as SessionID,
)
from ..contracts import (
    TraceID as TraceID,
)
from ..contracts import (
    alias_number as alias_number,
)
from ..contracts import (
    ordered as ordered,
)

BOUNDARIES = (
    "render_ready",
    "capture_begin",
    "capture_output",
    "pre_encode_queue_enter",
    "pre_encode_queue_exit",
    "encode_input",
    "encode_output",
    "wire_send",
    "receive",
    "decode_ready",
    "presentation_proxy",
)
ENGINE_EVENTS = BOUNDARIES[2:7]
BROWSER_EVENTS = ("presentation_proxy", "presentation_callback")
METHODS = (
    "pre-encode-queue-sojourn",
    "encode-boundary-elapsed",
    "capture-output-age-at-encode-output",
    "presentation-callback-lag",
)
PAIRS = (
    (BOUNDARIES[3], BOUNDARIES[4]),
    (BOUNDARIES[5], BOUNDARIES[6]),
    (BOUNDARIES[2], BOUNDARIES[6]),
    BROWSER_EVENTS,
)
Producer = Literal["pixelated_engine", "pixelated_browser"]
Release = Literal["n4-stage-local-v1"]
Boundary = Literal[*BOUNDARIES]
EventBoundary = Literal[*ENGINE_EVENTS, *BROWSER_EVENTS]
Method = Literal[*METHODS]


def strict_version(value):
    if type(value) is not int:
        raise ValueError("method version must be a strict integer")
    return value


Version = Annotated[Literal[1], BeforeValidator(strict_version)]


def check_scopes(streams):
    ordered(streams, lambda s: alias_number(s.stream_id))
    for field in ("epoch_id", "clock_id"):
        values = [getattr(s, field) for s in streams]
        if len(set(values)) != len(values):
            raise ValueError("lifetimes cannot share epoch or clock aliases")


def allowed(producer, browser_events=BROWSER_EVENTS):
    return ENGINE_EVENTS if producer == "pixelated_engine" else browser_events


def capability_boundary(boundary):
    return "presentation_proxy" if boundary == "presentation_callback" else boundary


def check_support(stream, producer, browser_events=BROWSER_EVENTS):
    expected = "python_monotonic_ns" if producer == "pixelated_engine" else "browser_performance"
    if stream.clock.source != expected:
        raise ValueError("clock source does not match producer")
    for cap in stream.capabilities:
        if cap.boundary not in allowed(producer, browser_events) and (
            cap.state != "unavailable" or cap.reason not in ("unsupported_source", "disabled")
        ):
            raise ValueError("unsupported producer boundary")
    if producer == "pixelated_engine" and stream.loss.browser_missed_presentations:
        raise ValueError("engine cannot report missed browser presentations")


class Clock(TraceModel):
    source: Literal["python_monotonic_ns", "browser_performance"]
    unit: Literal["ns"]
    origin: Literal["stream_start"]
    resolution_ns: Positive | None
    synchronization: Literal["none"]


class Sampling(TraceModel):
    every_nth_frame: Annotated[int, Field(strict=True, ge=1, le=1000)]


class Capability(TraceModel):
    boundary: Boundary
    state: Literal["supported", "unavailable"]
    reason: (
        Literal[
            "not_instrumented",
            "unsupported_source",
            "api_unavailable",
            "disabled",
            "source_unavailable",
        ]
        | None
    )

    @model_validator(mode="after")
    def consistency(self):
        if (self.state == "supported") != (self.reason is None):
            raise ValueError("capability state/reason disagree")
        return self


Capabilities = Annotated[tuple[Capability, ...], Field(min_length=11, max_length=11)]


class Loss(TraceModel):
    offered_frames: Count
    sampled_frames: Count
    unsampled_frames: Count
    frame_capacity_dropped: Count
    attempted_events: Count
    retained_events: Count
    event_capacity_dropped: Count
    event_invalid_timestamp_dropped: Count
    event_contention_dropped: Count
    event_shutdown_dropped: Count
    event_correlation_dropped: Count
    browser_missed_presentations: Count

    @model_validator(mode="after")
    def accounting(self):
        if (
            self.offered_frames
            != self.sampled_frames + self.unsampled_frames + self.frame_capacity_dropped
        ):
            raise ValueError("frame loss does not conserve counts")
        drops = sum(getattr(self, f) for f in type(self).model_fields if f.startswith("event_"))
        if self.attempted_events != self.retained_events + drops:
            raise ValueError("event loss does not conserve counts")
        return self


class StreamScope(TraceModel):
    boundaries: ClassVar[tuple[str, ...]] = BOUNDARIES

    stream_id: StreamID
    epoch_id: EpochID
    clock_id: ClockID
    clock: Clock
    capabilities: Capabilities
    sampling: Sampling
    loss: Loss

    @model_validator(mode="after")
    def declarations(self):
        if tuple(c.boundary for c in self.capabilities) != self.boundaries:
            raise ValueError("capabilities must follow complete boundary order")
        n = self.sampling.every_nth_frame
        eligible = (self.loss.offered_frames + n - 1) // n
        if self.loss.sampled_frames + self.loss.frame_capacity_dropped != eligible:
            raise ValueError("sampling accounting is inconsistent")
        return self
