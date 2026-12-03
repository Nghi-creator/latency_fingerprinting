"""Study binding with a stubbed already-verified archive layer, not live proof."""

import hashlib
import json

import pytest

from latency_fingerprinting.scenarios import contention_witness as module
from latency_fingerprinting.scenarios.manifest import ExperimentManifest

from .test_contention_witness import inspected
from .test_contention_witness_study import plan


def create(tmp_path, monkeypatch, change=None):
    value = plan()
    data = json.dumps(value).encode()
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    review = dict(
        plan_sha256=digest,
        runtime_image=value["runtime_image"],
        method_release=value["method_release"],
        maximum_acquisitions=4,
        source_sha256={"declared-source": "sha256:" + "a" * 64},
        state="reviewed_for_execution",
        acquisition_authority=True,
    )
    review_bytes = json.dumps(review).encode()
    index = dict(
        schema_version="n11-contention-study-index-v1",
        study_id=value["study_id"],
        state="completed",
        plan_sha256=digest,
        review_sha256="sha256:" + hashlib.sha256(review_bytes).hexdigest(),
        slots=[],
    )
    objects = {}
    budget = dict(
        state="observed",
        cpu_allocation=1,
        affinity_cpu_count=8,
        limits=[dict(ancestor_depth=0, quota_us=100000, period_us=100000)],
    )
    for slot in value["slots"]:
        case = tmp_path / slot["slot_id"]
        case.mkdir()
        campaign = slot["campaign_plan"]
        case_data = json.dumps(campaign).encode()
        (case / "reviewed-plan.json").write_bytes(case_data)
        child_review = dict(
            review,
            parent_study_sha256=digest,
            slot_id=slot["slot_id"],
            plan_sha256="sha256:" + hashlib.sha256(case_data).hexdigest(),
            execution_mode="contention_witness_case_v1",
        )
        (case / "review.json").write_text(json.dumps(child_review))
        fixture = dict(
            cpu_budget_start=budget,
            cpu_budget_end=budget,
            fixture_started_ns=1,
            scene_launch_ns=2,
            readiness_observed_ns=3,
        )
        result = dict(
            state="exported",
            container_removed=True,
            private_network_removed=True,
            volume_removed=True,
            fixture=fixture,
        )
        (case / "result.json").write_text(json.dumps(result))
        directory = case / "exports" / campaign["campaign_id"]
        directory.mkdir(parents=True)
        (directory / "campaign-plan.json").write_bytes(case_data)
        payload = slot["slot_id"].encode()
        archive_hash = hashlib.sha256(payload).hexdigest()
        (directory / "run-1.tar.gz").write_bytes(payload)
        (directory / "campaign-index.json").write_text(
            json.dumps(dict(trials=[dict(file_name="run-1.tar.gz", sha256=archive_hash)]))
        )
        stub = inspected(
            load=slot["condition"] == "load", degraded=26 if slot["condition"] == "load" else 30
        )
        manifest = stub.manifest.model_dump()
        manifest.update(
            provenance="producer_capture",
            workload_id="workload-1201",
            experiment_id="experiment-" + campaign["campaign_id"].split("-")[1],
        )
        manifest["runtime"].update(kind="linux_x11")
        objects[str(directory / "run-1.tar.gz")] = type(stub)(
            ExperimentManifest.model_validate(manifest), stub.result, stub.effect, stub.artifacts
        )
        index["slots"].append(
            dict(
                slot_id=slot["slot_id"],
                pair_id=slot["pair_id"],
                condition=slot["condition"],
                source_id=campaign["trials"][0]["source_id"],
                state="exported",
            )
        )
    (tmp_path / "study-plan.json").write_bytes(data)
    (tmp_path / "study-review.json").write_bytes(review_bytes)
    (tmp_path / "study-index.json").write_text(json.dumps(index))
    monkeypatch.setattr(module, "inspect_campaign", lambda _: dict(state="finished"))
    monkeypatch.setattr(module, "inspect_experiment_bundle", lambda path: objects[str(path)])
    if change:
        path = tmp_path / "slot-2/result.json"
        result = json.loads(path.read_text())
        if change == "budget":
            result["fixture"]["cpu_budget_end"]["limits"][-1]["period_us"] = 1000000
        if change == "cleanup":
            result["volume_removed"] = False
        if change == "startup":
            result["fixture"]["readiness_observed_ns"] = 0
        path.write_text(json.dumps(result))
    return value


def test_full_study_preserves_failed_legacy_and_never_claims_broad_acceptance(
    tmp_path, monkeypatch
):
    create(tmp_path, monkeypatch)
    report = module.inspect_contention_witness(tmp_path)
    assert report["state"] == "qualified"
    assert [row["effect"]["state"] for row in report["legacy_effects"]] == [
        "verified",
        "failed",
        "failed",
        "verified",
    ]
    assert report["scientific_acceptance"] is False
    assert report["empirical_independent_groups"] == 0


@pytest.mark.parametrize("change", ["budget", "cleanup", "startup"])
def test_receipt_mismatch_never_qualifies(tmp_path, monkeypatch, change):
    create(tmp_path, monkeypatch, change)
    with pytest.raises(ValueError):
        module.inspect_contention_witness(tmp_path)


def test_missing_output_and_changed_submitted_plan_rejected(tmp_path, monkeypatch):
    create(tmp_path, monkeypatch)
    path = tmp_path / "slot-1/reviewed-plan.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError):
        module.inspect_contention_witness(tmp_path)
