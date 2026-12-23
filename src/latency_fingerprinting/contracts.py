"""Shared validation for bounded calibration, profile, trace and experiment artifacts."""

from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from .json_io import decode_bounded_json

SAFE_MAX = 2**53 - 1
ALIAS_MAX = 2**31 - 1
MAX_FRAMES = 2000
MAX_EVENTS = 10000

Provenance = Literal["producer_capture", "synthetic"]
Count = Annotated[int, Field(strict=True, ge=0, le=SAFE_MAX)]
Positive = Annotated[int, Field(strict=True, ge=1, le=SAFE_MAX)]
Float = Annotated[float, Field(strict=True, allow_inf_nan=False)]
NonnegativeFloat = Annotated[Float, Field(ge=0)]
Commit = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{40}$")]
Hash = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")]


def alias_number(value):
    return int(value.rsplit("-", 1)[1])


def bounded_alias(value):
    if alias_number(value) > ALIAS_MAX:
        raise ValueError("alias suffix exceeds its bound")
    return value


def alias(prefix):
    return Annotated[
        str,
        Field(strict=True, pattern=rf"^{prefix}-[1-9][0-9]{{0,9}}$"),
        AfterValidator(bounded_alias),
    ]


TraceID, SessionID, RunID = alias("trace"), alias("session"), alias("run")
StreamID, EpochID, ClockID, FrameID = (
    alias("stream"),
    alias("epoch"),
    alias("clock"),
    alias("frame"),
)


class ArtifactModel(BaseModel):
    collection_limits: ClassVar[dict[str, int]] = {"results": 4, "capabilities": 11}

    model_config = ConfigDict(
        extra="forbid", frozen=True, revalidate_instances="always", validate_default=True
    )

    @classmethod
    def model_validate_json(cls, json_data, **kwargs):
        return cls.model_validate(decode_bounded_json(json_data), **kwargs)

    @field_validator("*", mode="after")
    @classmethod
    def normalize_zero(cls, value):
        return 0.0 if isinstance(value, float) and value == 0 else value

    @field_validator("*", mode="before")
    @classmethod
    def bound_containers(cls, value, info):
        caps = {
            "streams": 16,
            "frames": MAX_FRAMES,
            "events": MAX_EVENTS,
            "samples": MAX_FRAMES,
            **cls.collection_limits,
        }
        if info.field_name in caps and not isinstance(value, (list, tuple)):
            raise ValueError("contract collections must be lists or tuples")
        if (
            info.field_name in caps
            and isinstance(value, (list, tuple))
            and len(value) > caps[info.field_name]
        ):
            raise ValueError("container exceeds trace limit")
        return value


def ordered(items, key):
    values = [key(item) for item in items]
    if any(a >= b for a, b in zip(values, values[1:], strict=False)):
        raise ValueError("identities/sequences must be strictly increasing")
