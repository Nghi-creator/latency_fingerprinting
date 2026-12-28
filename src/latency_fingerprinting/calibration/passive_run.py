"""One independent acquisition, with six consecutive passive measurement windows."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from ..config import FIXED_CAPTURE_METHOD_VERSION, PASSIVE_PROTOCOL, SCORING_FEATURES
from ..contracts import ArtifactModel
from ..models import MetricSource
from ..models.observation import Observation
from ..models.support import json_equal
from ..profiles.arithmetic import median
from ..profiles.policy_release import FEATURE_NAMES

WINDOW_COUNT = PASSIVE_PROTOCOL["window_count"]
WINDOW_DURATION_MS = PASSIVE_PROTOCOL["window_duration_ms"]


class PassiveRun(ArtifactModel):
    schema_version: Literal["passive-calibration-run-v1"]
    windows: Annotated[
        tuple[Observation, ...], Field(min_length=WINDOW_COUNT, max_length=WINDOW_COUNT)
    ]

    @model_validator(mode="after")
    def consistent(self):
        first = self.windows[0]
        if first.phase.value not in ("baseline", "degraded"):
            raise ValueError("passive run cannot contain relief or recovery")
        if len({w.window_id for w in self.windows}) != WINDOW_COUNT:
            raise ValueError("passive run must contain the configured number of distinct windows")
        for i, w in enumerate(self.windows):
            if (
                w.run_id != first.run_id
                or w.comparison_case_id != first.comparison_case_id
                or not json_equal(
                    w.context.model_dump(mode="json"), first.context.model_dump(mode="json")
                )
                or w.source_artifact != first.source_artifact
                or w.registry != first.registry
                or w.capture_method != first.capture_method
                or w.provenance != first.provenance
                or w.phase != first.phase
                or w.clock.domain_id != first.clock.domain_id
                or w.clock.basis != first.clock.basis
                or w.clock.provenance != first.clock.provenance
                or not json_equal(w.effective_settings, first.effective_settings)
                or w.clock.duration_ms != WINDOW_DURATION_MS
                or w.clock.elapsed_start_ms != first.clock.elapsed_start_ms + i * WINDOW_DURATION_MS
                or (i and w.clock.started_at != self.windows[i - 1].clock.ended_at)
            ):
                raise ValueError("passive windows must be consecutive in one unchanged acquisition")
        if first.capture_method.method_version == FIXED_CAPTURE_METHOD_VERSION:
            if first.clock.elapsed_start_ms != 0:
                raise ValueError("fixed recording run must start at zero")
            for w in self.windows:
                if not w.validity.is_valid or any(
                    w.measurements[name].summary.status.value != "complete"
                    for name in SCORING_FEATURES
                ):
                    raise ValueError("fixed recording run requires complete scoring measurements")
                # All scoring metrics from one poll share the same physical rows.
                # A retained summary cannot claim completeness using a different
                # row inventory (including a smaller but numerically full span).
                source_rows = {}
                for name in SCORING_FEATURES:
                    summary = w.measurements[name].summary
                    rows = summary.usable_source_rows
                    source = summary.source
                    if (
                        len(rows) != w.sources[source].available_row_count
                        or summary.accepted_interval_count != len(rows) - 1
                        or source_rows.setdefault(source, rows) != rows
                    ):
                        raise ValueError("fixed recording run has inconsistent scoring source rows")
            for source in MetricSource:
                if (
                    sum(w.sources[source].available_row_count for w in self.windows)
                    < PASSIVE_PROTOCOL["min_samples_per_run"]
                ):
                    raise ValueError("fixed recording run has insufficient valid source rows")
                series = [
                    next(
                        w.measurements[name].summary
                        for name in SCORING_FEATURES
                        if w.measurements[name].summary.source == source
                    )
                    for w in self.windows
                ]
                rows = [row for summary in series for row in summary.usable_source_rows]
                if rows != sorted(set(rows)):
                    raise ValueError("fixed recording run reuses source rows")
                if any(
                    b.window_start_ms - a.window_end_ms > PASSIVE_PROTOCOL["max_sample_gap_ms"]
                    for a, b in zip(series, series[1:], strict=False)
                ):
                    raise ValueError("fixed recording run has a boundary sampling gap")
        return self

    @property
    def run_id(self):
        return self.windows[0].run_id


def feature_values(run):
    """One raw median per metric per run. Missing windows never become zero."""
    values = {}
    for name in FEATURE_NAMES:
        measurements = [window.measurements[name] for window in run.windows]
        values[name] = (
            median([metric.summary.value for metric in measurements])
            if all(
                metric.support.state == "supported"
                and metric.summary.status.value == "complete"
                and metric.summary.value is not None
                for metric in measurements
            )
            else None
        )
    return values
