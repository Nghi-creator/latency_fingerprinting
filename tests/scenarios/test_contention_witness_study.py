"""Frozen four-slot metadata and guarded public inspection, without collection."""

import hashlib
import json

import pytest

from latency_fingerprinting.cli import main
from latency_fingerprinting.scenarios.contention_witness_models import WitnessStudyPlan


def plan():
    slots = []
    for number, (pair, condition) in enumerate(
        (("A", "control"), ("A", "load"), ("B", "load"), ("B", "control")), 1
    ):
        campaign = dict(
            schema_version="n5-campaign-plan-v1",
            campaign_id=f"campaign-{100 + number}",
            core_version="a" * 40,
            producer_version="b" * 40,
            node_id="node-1",
            workload_id="workload-1201",
            node_version="24.22.1",
            host_workers=1,
            seed=7,
            trials=[
                dict(
                    run_id="run-1",
                    source_id=str(number) * 32,
                    repeat_index=1,
                    assignment="engineering",
                    scenario="healthy" if condition == "control" else "host_contention",
                )
            ],
        )
        slots.append(
            dict(
                slot_id=f"slot-{number}", pair_id=pair, condition=condition, campaign_plan=campaign
            )
        )
    return dict(
        schema_version="n11-contention-witness-plan-v1",
        method_release="n11-owned-contention-witness-1.0.0",
        study_id="study-1",
        runtime_image="sha256:" + "c" * 64,
        cpu_quota_us=100000,
        cpu_period_us=100000,
        excluded_source_ids=[f"{i:032x}" for i in range(10, 16)],
        excluded_bundle_sha256=[f"{i:064x}" for i in range(10, 16)],
        slots=slots,
    )


@pytest.mark.parametrize("change", ["reorder", "reuse", "old", "resource", "assignment", "period"])
def test_changed_protocol_is_rejected(change):
    value = plan()
    if change == "reorder":
        value["slots"].reverse()
    elif change == "reuse":
        value["slots"][1]["campaign_plan"]["trials"][0]["source_id"] = "1" * 32
    elif change == "old":
        value["excluded_source_ids"][0] = "1" * 32
    elif change == "resource":
        value["slots"][0]["campaign_plan"]["host_workers"] = 2
    elif change == "assignment":
        value["slots"][0]["campaign_plan"]["trials"][0]["assignment"] = "held_out_query"
    else:
        value["cpu_period_us"] = 1000000
    with pytest.raises(ValueError):
        WitnessStudyPlan.model_validate(value)


def test_prepared_plan_inspects_as_unavailable_not_accepted(tmp_path):
    value = plan()
    WitnessStudyPlan.model_validate(value)
    data = (json.dumps(value) + "\n").encode()
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    review = dict(
        plan_sha256=digest,
        runtime_image=value["runtime_image"],
        acquisition_authority=False,
        method_release="n11-owned-contention-witness-1.0.0",
        maximum_acquisitions=4,
    )
    review_bytes = json.dumps(review).encode()
    index = dict(
        schema_version="n11-contention-study-index-v1",
        study_id=value["study_id"],
        plan_sha256=digest,
        review_sha256="sha256:" + hashlib.sha256(review_bytes).hexdigest(),
        state="prepared",
        slots=[
            dict(
                slot_id=s["slot_id"],
                pair_id=s["pair_id"],
                condition=s["condition"],
                source_id=s["campaign_plan"]["trials"][0]["source_id"],
                state="unstarted",
            )
            for s in value["slots"]
        ],
    )
    (tmp_path / "study-plan.json").write_bytes(data)
    (tmp_path / "study-review.json").write_bytes(review_bytes)
    (tmp_path / "study-index.json").write_text(json.dumps(index))
    output = tmp_path / "report.json"
    assert (
        main(["inspect-contention-witness", "--directory", str(tmp_path), "--output", str(output)])
        == 0
    )
    report = json.loads(output.read_bytes())
    assert report["state"] == "unavailable"
    assert report["scientific_acceptance"] is False
    index["slots"][0]["source_id"] = "9" * 32
    (tmp_path / "study-index.json").write_text(json.dumps(index))
    assert (
        main(
            [
                "inspect-contention-witness",
                "--directory",
                str(tmp_path),
                "--output",
                str(tmp_path / "bad.json"),
            ]
        )
        != 0
    )
