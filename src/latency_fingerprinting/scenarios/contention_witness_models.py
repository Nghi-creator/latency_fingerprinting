"""Experimental prospective sidecar; no changes to legacy scenario models."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from ..observability.contracts import Hash
from .campaign_models import CampaignPlan, SourceID
from .contracts import ExperimentModel

METHOD = "n11-owned-contention-witness-1.0.0"
ORDER = (("A", "control"), ("A", "load"), ("B", "load"), ("B", "control"))


class WitnessSlot(ExperimentModel):
    slot_id: Literal["slot-1", "slot-2", "slot-3", "slot-4"]
    pair_id: Literal["A", "B"]
    condition: Literal["control", "load"]
    campaign_plan: CampaignPlan


class WitnessStudyPlan(ExperimentModel):
    schema_version: Literal["n11-contention-witness-plan-v1"]
    method_release: Literal["n11-owned-contention-witness-1.0.0"]
    study_id: Annotated[str, Field(strict=True, pattern=r"^study-[1-9][0-9]{0,8}$")]
    runtime_image: Annotated[str, Field(strict=True, pattern=r"^sha256:[0-9a-f]{64}$")]
    cpu_quota_us: Annotated[int, Field(strict=True, ge=100000, le=100000)]
    cpu_period_us: Annotated[int, Field(strict=True, ge=100000, le=100000)]
    excluded_source_ids: Annotated[tuple[SourceID, ...], Field(min_length=6, max_length=512)]
    excluded_bundle_sha256: Annotated[tuple[Hash, ...], Field(min_length=6, max_length=512)]
    slots: Annotated[tuple[WitnessSlot, ...], Field(min_length=4, max_length=4)]

    @model_validator(mode="after")
    def fixed_protocol(self):
        if tuple((s.pair_id, s.condition) for s in self.slots) != ORDER:
            raise ValueError("fixed opposite-order matched pairs required")
        campaigns, sources, contexts = [], [], []
        for number, slot in enumerate(self.slots, 1):
            plan = slot.campaign_plan
            if slot.slot_id != f"slot-{number}" or len(plan.trials) != 1:
                raise ValueError("one exact campaign per ordered slot required")
            trial = plan.trials[0]
            expected = "healthy" if slot.condition == "control" else "host_contention"
            if (plan.workload_id, plan.seed, plan.host_workers) != ("workload-1201", 7, 1):
                raise ValueError("fixed single-core fixture required")
            if (trial.scenario, trial.assignment, trial.repeat_index) != (
                expected,
                "engineering",
                1,
            ):
                raise ValueError("condition or assignment drift")
            campaigns.append(plan.campaign_id)
            sources.append(trial.source_id)
            contexts.append(
                (
                    plan.core_version,
                    plan.producer_version,
                    plan.node_id,
                    plan.workload_id,
                    plan.node_version,
                    plan.seed,
                    plan.host_workers,
                )
            )
        if (
            len(set(campaigns)) != 4
            or len(set(sources)) != 4
            or set(sources) & set(self.excluded_source_ids)
        ):
            raise ValueError("fresh disjoint acquisitions required")
        if any(context != contexts[0] for context in contexts):
            raise ValueError("matched source context required")
        return self
