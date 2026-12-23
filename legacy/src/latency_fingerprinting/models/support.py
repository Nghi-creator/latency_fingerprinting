"""Shared model and observation support: context, registry, timing, and telemetry availability."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    PlainSerializer,
    StrictBool,
    field_validator,
    model_validator,
)

from .measurement import ClockBasis, MetricSource, SemanticVersion, _timestamp
from .validation_types import (
    ContractModel,
    NonEmptyStr,
    NonNegativeFiniteFloat,
    NonNegativeInt,
    PositiveFiniteFloat,
    json_values_equal,
)

CAPTURE_CONTRACT_VERSION = "2.0.0"
OBSERVATION_WINDOW_SCHEMA_VERSION = "observation-window-v2"
OBSERVATION_PAIR_SCHEMA_VERSION = "observation-v2"
REGISTRY_CONTENT_HASH = "sha256:50329d193303c271194b28e9164ae8627dd257d7620174c5ab136ba209864884"
ContentHash = Annotated[str, Field(strict=True, pattern=r"^sha256:[0-9a-f]{64}$")]
ConfounderCode = Literal["composite_profile_change", "other_setting_change", "operator_declared"]


def thaw_json(value):
    """Return JSON containers without retaining caller-owned mutable objects."""
    if isinstance(value, Mapping):
        return {key: thaw_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [thaw_json(item) for item in value]
    return value


def _freeze_json(value):
    if isinstance(value, Mapping):
        for key in value:
            normalized = "".join(char for char in key.lower() if char.isalnum())
            if normalized in {
                "absolutepath",
                "enginetoken",
                "hostname",
                "username",
                "peerid",
                "rawpeerid",
                "shareurl",
                "notes",
            }:
                raise ValueError("private metadata keys are not permitted")
        return MappingProxyType({key: _freeze_json(item) for key, item in sorted(value.items())})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json(item) for item in value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            finite = math.isfinite(value)
        except OverflowError as error:
            raise ValueError("JSON number exceeds the finite numeric range") from error
        if not finite:
            raise ValueError("JSON numbers must be finite")
    return value


ImmutableJSONMap = Annotated[
    Mapping[NonEmptyStr, JsonValue],
    BeforeValidator(thaw_json),
    AfterValidator(_freeze_json),
    PlainSerializer(thaw_json, return_type=dict),
]
ImmutableStringMap = Annotated[
    Mapping[NonEmptyStr, NonEmptyStr],
    AfterValidator(_freeze_json),
    PlainSerializer(thaw_json, return_type=dict),
]


def json_equal(left, right):
    return json_values_equal(thaw_json(left), thaw_json(right))


class RecordModel(ContractModel):
    model_config = ConfigDict(frozen=True, validate_default=True, revalidate_instances="always")

    @field_validator("*", mode="before")
    @classmethod
    def reject_unordered_values(cls, value):
        if isinstance(value, (set, frozenset)):
            raise ValueError("ordered contract collections cannot be sets")
        return value


class ObservationContext(RecordModel):
    context_id: NonEmptyStr
    compatibility_group: NonEmptyStr
    edge_node_class: NonEmptyStr
    node_id: NonEmptyStr
    operating_system: NonEmptyStr
    runtime_class: NonEmptyStr
    workload_id: NonEmptyStr
    capture_implementation: NonEmptyStr
    encoder_family: NonEmptyStr
    encoder_profile: NonEmptyStr
    transport_implementation: NonEmptyStr
    connection_mode: NonEmptyStr
    client_class: NonEmptyStr
    nominal_stream_profile: ImmutableJSONMap
    network_scenario: NonEmptyStr | None
    versions: ImmutableStringMap

    @model_validator(mode="after")
    def validate_profile(self):
        if not self.nominal_stream_profile:
            raise ValueError("nominal stream profile cannot be empty")
        return self


def trusted_registry():
    # Lazy resolution avoids a model/schema/registry import cycle. Never resolve
    # a path or URL supplied by a record.
    from ..measurement.metric_registry import CANONICAL_METRIC_REGISTRY, render_metric_registry

    content_hash = "sha256:" + hashlib.sha256(render_metric_registry().encode("utf-8")).hexdigest()
    if content_hash != REGISTRY_CONTENT_HASH:
        raise ValueError("trusted registry content changed without a reviewed release")
    return CANONICAL_METRIC_REGISTRY


class RegistryReference(RecordModel):
    registry_version: Literal["latency-metrics-v2.0.0"]
    content_hash: ContentHash

    @model_validator(mode="after")
    def validate_release(self):
        trusted_registry()
        if self.content_hash != REGISTRY_CONTENT_HASH:
            raise ValueError("unknown registry version/content hash pair")
        return self


class CaptureMethodReference(RecordModel):
    method_id: Literal["pixelated_bundle_offline", "synthetic_series"]
    method_version: SemanticVersion
    producer_version: NonEmptyStr | None

    @model_validator(mode="after")
    def validate_method(self):
        versions = (
            ("1.0.0", "1.1.0", "1.2.0")
            if self.method_id == "pixelated_bundle_offline"
            else ("1.0.0",)
        )
        if self.method_version not in versions:
            raise ValueError("capture method/version is not approved")
        return self


class SourceArtifactReference(RecordModel):
    source_type: Literal["pixelated_bundle", "synthetic_series"]
    content_hash: ContentHash
    bundle_schema_version: Literal["1", "2"] | None

    @model_validator(mode="after")
    def validate_source_type(self):
        if (self.source_type == "pixelated_bundle") != (self.bundle_schema_version is not None):
            raise ValueError("artifact type and bundle schema version disagree")
        return self


SupportState = Literal["supported", "unsupported", "unavailable"]
SourceSupportBasis = Literal["source_declaration", "source_rows", "source_absent"]
MetricSupportBasis = Literal["measurement_declaration", "source_support", "source_rows"]
ValidityReason = Literal[
    "producer_invalid", "required_source_unavailable", "source_samples_unavailable"
]


class WindowClock(RecordModel):
    basis: ClockBasis
    provenance: Literal["wall_clock_derived_elapsed", "synthetic_elapsed"]
    domain_id: NonEmptyStr
    elapsed_start_ms: NonNegativeFiniteFloat
    elapsed_end_ms: NonNegativeFiniteFloat
    duration_ms: PositiveFiniteFloat
    started_at: Annotated[
        datetime | None, BeforeValidator(lambda v: None if v is None else _timestamp(v))
    ]
    ended_at: Annotated[
        datetime | None, BeforeValidator(lambda v: None if v is None else _timestamp(v))
    ]

    @model_validator(mode="after")
    def validate_clock(self):
        if self.elapsed_end_ms <= self.elapsed_start_ms or self.duration_ms != (
            self.elapsed_end_ms - self.elapsed_start_ms
        ):
            raise ValueError("clock duration must match positive elapsed bounds")
        if self.provenance == "synthetic_elapsed":
            if self.started_at is not None or self.ended_at is not None:
                raise ValueError("synthetic clocks cannot claim UTC capture bounds")
        else:
            if self.started_at is None or self.ended_at is None:
                raise ValueError("Pixelated clocks require both UTC bounds")
            if any(t.utcoffset() != timedelta(0) for t in (self.started_at, self.ended_at)):
                raise ValueError("capture bounds must use UTC")
            utc_duration = (self.ended_at - self.started_at).total_seconds()
            if utc_duration <= 0 or not math.isclose(
                self.duration_ms / 1000, utc_duration, rel_tol=1e-6, abs_tol=0.001
            ):
                raise ValueError("UTC and elapsed durations disagree")
        return self


class SourceSupport(RecordModel):
    state: SupportState
    declared_state: SupportState | None
    basis: SourceSupportBasis
    source_file: Literal["stream-telemetry.csv", "engine-telemetry.csv"] | None
    row_count: NonNegativeInt
    available_row_count: NonNegativeInt

    @model_validator(mode="after")
    def validate_support(self):
        if self.available_row_count > self.row_count:
            raise ValueError("available rows cannot exceed source rows")
        if self.declared_state is not None:
            if self.basis != "source_declaration" or self.state != self.declared_state:
                raise ValueError("source state must follow its declaration")
        else:
            expected_basis = "source_rows" if self.row_count else "source_absent"
            expected_state = "supported" if self.available_row_count else "unavailable"
            if self.basis != expected_basis or self.state != expected_state:
                raise ValueError("inferred source state/basis must follow observed rows")
        if self.state != "supported" and self.available_row_count:
            raise ValueError("unsupported/unavailable sources cannot claim available rows")
        return self


class MetricSupport(RecordModel):
    state: SupportState
    declared_state: SupportState | None
    basis: MetricSupportBasis


def resolve_metric_support(source: SourceSupport, declared_state: SupportState | None):
    """Select controlling typed evidence; metric declarations win ties."""
    for state in ("unsupported", "unavailable", "supported"):
        if declared_state == state:
            return state, "measurement_declaration"
        if source.state == state:
            basis = "source_support" if source.declared_state is not None else "source_rows"
            return state, basis
    raise ValueError("unrecognized support state")


class WindowValidity(RecordModel):
    is_valid: StrictBool
    reason_codes: tuple[ValidityReason, ...]

    @model_validator(mode="after")
    def validate_reasons(self):
        if self.is_valid != (not self.reason_codes) or len(set(self.reason_codes)) != len(
            self.reason_codes
        ):
            raise ValueError("validity must agree with unique reason codes")
        return self


class StageTiming(RecordModel):
    stage: Literal["capture", "encode", "decode", "render"]
    state: Literal["measured", "estimated", "unavailable"]
    source: MetricSource
    method_id: NonEmptyStr | None
    method_version: SemanticVersion | None
    clock_domain_id: NonEmptyStr | None
    unit: Literal["ms"]
    statistic: Literal["sample_mean"] | None
    value: NonNegativeFiniteFloat | None
    sample_count: NonNegativeInt
    reason_code: Literal["not_instrumented", "unsupported_source", "source_unavailable"] | None

    @model_validator(mode="after")
    def validate_timing(self):
        if self.state != "unavailable":
            raise ValueError(
                "no measured/estimated stage methods are approved in passive observations"
            )
        if (
            any(
                value is not None
                for value in (
                    self.method_id,
                    self.method_version,
                    self.clock_domain_id,
                    self.statistic,
                    self.value,
                )
            )
            or self.sample_count != 0
            or self.reason_code is None
        ):
            raise ValueError("unavailable timing requires null evidence, zero count and a reason")
        return self
