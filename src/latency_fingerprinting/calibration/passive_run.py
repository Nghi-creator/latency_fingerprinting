"""One independent acquisition, with six consecutive passive measurement windows."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from ..config import read_config
from ..contracts import ArtifactModel
from ..models.observation import Observation
from ..profiles.arithmetic import median
from ..profiles.policy_release import FEATURE_NAMES

_PROTOCOL = read_config("passive_protocol.json")
WINDOW_COUNT = _PROTOCOL["window_count"]
WINDOW_DURATION_MS = _PROTOCOL["window_duration_ms"]
if (
    type(WINDOW_COUNT) is not int
    or not 1 <= WINDOW_COUNT <= 256
    or type(WINDOW_DURATION_MS) is not int
    or WINDOW_DURATION_MS <= 0
):
    raise ValueError("invalid passive measurement protocol")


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
                or w.context != first.context
                or w.source_artifact != first.source_artifact
                or w.registry != first.registry
                or w.capture_method != first.capture_method
                or w.provenance != first.provenance
                or w.phase != first.phase
                or w.clock.domain_id != first.clock.domain_id
                or w.clock.basis != first.clock.basis
                or w.clock.provenance != first.clock.provenance
                or w.effective_settings != first.effective_settings
                or w.clock.duration_ms != WINDOW_DURATION_MS
                or w.clock.elapsed_start_ms != first.clock.elapsed_start_ms + i * WINDOW_DURATION_MS
                or (i and w.clock.started_at != self.windows[i - 1].clock.ended_at)
            ):
                raise ValueError("passive windows must be consecutive in one unchanged acquisition")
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
