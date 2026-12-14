"""A successor excludes every slot of an exactly approved, closed predecessor."""

import json

import pytest

from experiments.n11.physical_challenges.pilot import file_sha
from experiments.n11.physical_challenges.study_lineage import prior_study_exclusion_chain
from latency_fingerprinting.analytical.policy_release import payload_hash
from tests.evaluation.protocols.test_physical_challenge_study import protocol


def fixture(tmp_path, state="failed_closed"):
    p = protocol()
    (tmp_path / "protocol.json").write_text(json.dumps(p))
    base = dict(excluded_case_ids=p["excluded_case_ids"], retry_allowed=False)
    (tmp_path / "exclusions.json").write_text(json.dumps(base))
    study = dict(
        method="n11-physical-challenge-study-v1",
        scope="thirty_case_physical_challenge_study_only",
        cases=p["cases"],
        protocol_sha256=file_sha(tmp_path / "protocol.json"),
        source_manifest_hash=p["source_manifest_hash"],
        image=p["image_sha256"],
        maximum_acquisitions=30,
        exclusions_sha256=file_sha(tmp_path / "exclusions.json"),
        excluded_prior_ids=984,
        retry_allowed=False,
        stop_on_failure=True,
    )
    study["content_hash"] = payload_hash(study)
    (tmp_path / "study.json").write_text(json.dumps(study))
    auth = dict(
        state="approved",
        study_sha256=file_sha(tmp_path / "study.json"),
        scope="thirty_case_physical_challenge_study_only",
        maximum_acquisitions=30,
        retry_allowed=False,
    )
    (tmp_path / "authorization.json").write_text(json.dumps(auth))
    (tmp_path / "study.attempt.json").write_text(
        json.dumps(dict(study_content_hash=study["content_hash"]))
    )
    statuses = (
        ["failed_or_uncertain"] + ["unstarted"] * 29
        if state == "failed_closed"
        else ["verified"] * 18 + ["unstarted"] * 12
        if state == "calibration_unavailable_closed"
        else ["verified"] * 30
    )
    terminal = dict(
        method=study["method"],
        state=state,
        study_content_hash=study["content_hash"],
        failure="invented failure" if state == "failed_closed" else None,
        cases=[dict(c, status=s) for c, s in zip(p["cases"], statuses, strict=True)],
    )
    (tmp_path / "study-result.json").write_text(json.dumps(terminal))
    carried = dict(
        excluded_case_ids=sorted(
            p["excluded_case_ids"] + [c["acquisition_id"] for c in p["cases"]]
        ),
        retry_allowed=False,
    )
    raw = json.dumps(carried).encode()
    (tmp_path / "exclusions-next.json").write_bytes(raw)
    return raw


@pytest.mark.parametrize("state", ["failed_closed", "calibration_unavailable_closed", "completed"])
def test_closed_study_carries_all_thirty_slots_including_unstarted(tmp_path, state):
    carried = fixture(tmp_path, state)
    chain = prior_study_exclusion_chain(tmp_path, carried)
    assert chain["excluded_prior_ids"] == 1014
    assert chain["prior_study_sha256"] == file_sha(tmp_path / "study.json")
    assert chain["kind"] == "closed_physical_challenge_study_v1"


@pytest.mark.parametrize(
    "damage",
    [
        "running",
        "approval",
        "attempt",
        "missing_slot",
        "duplicate",
        "case_identity",
        "attempted_status",
        "wrong_calibration_suffix",
    ],
)
def test_incomplete_or_changed_predecessor_cannot_start_a_successor(tmp_path, damage):
    raw = fixture(tmp_path)
    if damage in ("missing_slot", "duplicate"):
        carried = json.loads(raw)
        if damage == "missing_slot":
            carried["excluded_case_ids"].pop()
        else:
            carried["excluded_case_ids"].append(carried["excluded_case_ids"][0])
        raw = json.dumps(carried).encode()
        (tmp_path / "exclusions-next.json").write_bytes(raw)
    else:
        name = (
            "authorization.json"
            if damage == "approval"
            else "study.attempt.json"
            if damage == "attempt"
            else "study-result.json"
        )
        p = json.loads((tmp_path / name).read_text())
        if damage == "approval":
            p["scope"] = "four_case_engineering_only"
        elif damage == "attempt":
            p["study_content_hash"] = "sha256:" + "f" * 64
        elif damage == "running":
            p["state"] = "running"
        elif damage == "case_identity":
            p["cases"][-1]["acquisition_id"] = "n11-raw-foreign"
        elif damage == "attempted_status":
            p["cases"][0]["status"] = "attempted"
        else:
            p["state"] = "calibration_unavailable_closed"
            p["failure"] = None
        (tmp_path / name).write_text(json.dumps(p))
    with pytest.raises(ValueError):
        prior_study_exclusion_chain(tmp_path, raw)
