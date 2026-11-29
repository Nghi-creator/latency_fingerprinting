"""Processor boundaries: original-file training only, immutable fitting, no query truth input."""

import json

import pytest

from experiments.n11.physical_challenges import processor
from experiments.n11.physical_challenges.pilot import file_sha
from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates.physical_challenge_candidate import (
    fit_physical_candidate,
)
from latency_fingerprinting.evaluation.protocols.physical_challenge_study import (
    create_physical_study,
)
from latency_fingerprinting.evaluation.responses.fixture_conditions import CONDITIONS
from tests.evaluation.candidates.test_physical_challenge_candidate import CONTEXT, raw, training


def test_fit_reads_only_declared_training_originals_and_freezes_matching_new_source(
    tmp_path, monkeypatch
):
    context = json.loads(raw("context"))["context"]
    proto = create_physical_study(
        study_id="mxs1",
        session_id="one-session",
        source_manifest_hash=CONTEXT,
        image_sha256=context["image"],
        excluded_case_ids=sorted(f"n11-raw-old-{i:04d}" for i in range(984)),
    )
    (tmp_path / "protocol.json").write_text(json.dumps(proto))
    cases = []
    calls = []
    for c in proto["cases"]:
        item = dict(c)
        if c["role"] == "training":
            d = tmp_path / "cases" / c["acquisition_id"]
            d.mkdir(parents=True)
            (d / "acquisition.json").write_text(
                raw(c["acquisition_id"], CONDITIONS.index(c["condition"]))
            )
            (d / "plan.json").write_text(
                json.dumps(
                    dict(
                        acquisition_id=c["acquisition_id"],
                        recipe=c["recipe"],
                        source_manifest_hash=CONTEXT,
                        image=proto["image_sha256"],
                    )
                )
            )
            (d / "raw-export.json").write_text('{"scope":"invented processor fixture"}')
            (d / "exclusions.json").write_text("{}")
            item["plan_sha256"] = file_sha(d / "plan.json")
        else:
            item["plan_sha256"] = CONTEXT
        cases.append(item)
    p = dict(
        method="n11-physical-challenge-study-v1",
        cases=cases,
        source_manifest_hash=CONTEXT,
        image=proto["image_sha256"],
        protocol_sha256=file_sha(tmp_path / "protocol.json"),
    )
    p["content_hash"] = payload_hash(p)
    file = tmp_path / "study.json"
    file.write_text(json.dumps(p))

    def inspect(d, producer):
        assert "-cal-" in d.name
        calls.append(d.name)
        return dict(
            qualification=dict(
                original_sha256={
                    n: file_sha(d / n)
                    for n in ("acquisition.json", "plan.json", "raw-export.json", "exclusions.json")
                }
            )
        )

    monkeypatch.setattr(processor, "inspect_case", inspect)
    fitted = processor.build_calibration(file, tmp_path)
    assert len(calls) == 18 and fitted["calibration"]["state"] == "candidate_calibration_available"
    assert len(fitted["case_files"]) == 72
    assert all("-cal-" in path for path in fitted["case_files"])
    assert not any("-qry-" in d.name for d in (tmp_path / "cases").iterdir())


@pytest.mark.parametrize("damage", ["fit", "original", "symlink"])
def test_tampered_fit_or_original_is_rejected_before_query_comparison(tmp_path, damage):
    blocks = training()
    file = tmp_path / "original.json"
    file.write_text("{}")
    fitted = dict(
        blocks=blocks,
        calibration=fit_physical_candidate(blocks, session_id="one-session"),
        case_files={str(file): file_sha(file)},
        session_id="one-session",
        context_hash=CONTEXT,
    )
    if damage == "fit":
        fitted["calibration"]["thresholds"]["minimum_gap"]["numerator"] += 1
    elif damage == "original":
        file.write_text('{"changed":true}')
    else:
        target = tmp_path / "copy.json"
        target.write_text("{}")
        file.unlink()
        file.symlink_to(target)
    with pytest.raises((ValueError, OSError)):
        processor.score_source(fitted, raw("later"), block_id="query", session_id="one-session")
