"""Prepare and replay a frozen-fit transfer proposal; never launches acquisition."""

import argparse
import json
import shutil
from itertools import permutations
from pathlib import Path

from experiments.n11.physical_challenges.freeze import command, snapshot_environment
from experiments.n11.physical_challenges.pilot import inspect_environment, write_new
from experiments.n11.physical_challenges.processor import (
    build_calibration,
    inspect_case,
    load_study,
    read,
    verify_training_files,
)
from experiments.n11.physical_challenges.qualify import read_regular, sha, verify_sources
from experiments.n11.physical_challenges.study_lineage import prior_study_exclusion_chain
from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates.physical_challenge_transfer import (
    physical_transfer_spec,
    score_physical_transfer,
)
from latency_fingerprinting.evaluation.responses.fixture_conditions import CONDITIONS
from latency_fingerprinting.evaluation.responses.median_response import _alias

METHOD = "n11-physical-challenge-transfer-proposal-v1"


def allocation(identifier):
    _alias(identifier)
    if not identifier.isalnum() or not identifier.islower() or not 2 <= len(identifier) <= 12:
        raise ValueError("lowercase alphanumeric transfer identity required")
    cases = []
    for index, order in enumerate(permutations(CONDITIONS)):
        for condition in order:
            cases.append(
                dict(
                    acquisition_id=f"n11-raw-{identifier}-qry-{len(cases) + 1:03d}",
                    role="query",
                    session_id=f"{identifier}-session-{index // 2 + 1:02d}",
                    block_id=f"{identifier}-block-{index + 1:02d}",
                    recipe="control_" + condition,
                )
            )
    return cases


def baseline(file, producer):
    """Rebuild original training only; never tune or ingest baseline query outcomes."""
    file = Path(file).resolve()
    p, protocol = load_study(file)
    root = file.parent
    if read(root / "study-result.json")["state"] != "completed":
        raise ValueError("completed physical-challenge baseline required")
    verify_sources(root / "snapshot/producer", Path(producer), p["producer_sources"])
    # New additive transfer sources may exist; original numerical code cannot drift.
    for name, expected in p["core_sources"].items():
        if sha(read_regular(Path(p["core"]) / name, 4 * 1024 * 1024)) != expected:
            raise ValueError("baseline execution source changed")
    fitted = build_calibration(file, Path(producer))
    frozen = read_regular(root / "calibration.json", 4 * 1024 * 1024)
    if (
        fitted["calibration"] != json.loads(frozen)
        or fitted["calibration"]["state"] != "candidate_calibration_available"
        or sha(frozen) != read(root / "calibration-freeze.json")["calibration_sha256"]
    ):
        raise ValueError("frozen baseline does not replay")
    return p, protocol, fitted, frozen


def prepare(study, producer, docker, output, *, identifier):
    study, producer = Path(study).resolve(), Path(producer).resolve()
    old, protocol, fitted, frozen = baseline(study, producer)
    exclusions = read_regular(study.parent / "exclusions-next.json", 1024 * 1024)
    chain = prior_study_exclusion_chain(study.parent, exclusions)
    cases = allocation(identifier)
    if {c["acquisition_id"] for c in cases} & set(json.loads(exclusions)["excluded_case_ids"]):
        raise ValueError("transfer IDs overlap excluded lineage")
    root = Path(output).resolve()
    root.mkdir(mode=0o700)
    for folder in (
        "plans",
        "cases",
        "logs",
        "snapshot/core",
        "snapshot/producer",
        "snapshot/dependencies",
    ):
        (root / folder).mkdir(parents=True)
    (root / "exclusions.json").write_bytes(exclusions)
    node = shutil.which("node")
    if node is None:
        raise ValueError("Node required for source preparation")
    revision = command(["git", "rev-parse", "HEAD"], Path(old["core"]))
    plans = []
    for c in cases:
        file = root / "plans" / (c["acquisition_id"] + ".json")
        command(
            [
                node,
                str(
                    producer
                    / "engine/runtime/scripts/research/n11/acquisition"
                    / "physicalChallengeObservation.mjs"
                ),
                "prepare",
                "--image",
                old["image"],
                "--acquisition-id",
                c["acquisition_id"],
                "--core-revision",
                revision,
                "--recipe",
                c["recipe"],
                "--exclusions",
                str(root / "exclusions.json"),
                "--output",
                str(file),
            ],
            producer / "engine/runtime",
        )
        plan = read(file)
        if plan["source_manifest_hash"] != old["source_manifest_hash"]:
            raise ValueError("transfer producer differs from frozen fit source")
        plans.append(plan)
        c["plan_sha256"] = sha(read_regular(file, 1024 * 1024))
    environment = snapshot_environment(
        Path(old["core"]), producer, root, old["image"], Path(docker).resolve(), plans
    )
    runtime = read(study.parent / "cases" / old["cases"][0]["acquisition_id"] / "acquisition.json")[
        "context"
    ]
    proposal = dict(
        **environment,
        method=METHOD,
        transfer_id=identifier,
        state="prepared_boundary_records_and_collection_review_pending",
        method_spec=physical_transfer_spec(),
        prior_chain=chain,
        baseline_study=str(study),
        baseline_study_sha256=sha(read_regular(study, 8 * 1024 * 1024)),
        frozen_fit_sha256=sha(frozen),
        calibration_session_id=protocol["session_id"],
        calibration_ended_at_utc=read(study.parent / "job/result.json")["ended_at_utc"],
        baseline_training_originals=fitted["case_files"],
        exclusions_sha256=sha(exclusions),
        excluded_prior_ids=len(json.loads(exclusions)["excluded_case_ids"]),
        cases=cases,
        maximum_acquisitions=18,
        session_count=3,
        blocks_per_session=2,
        acquisitions_per_session=6,
        independent_support_groups=0,
        transfer_host_id="contained-fixture-host",
        retry_allowed=False,
        resume_allowed=False,
        stop_on_failure=True,
        new_training=False,
        threshold_tuning=False,
        proposed_session_watchdog_seconds=1200,
        case_process_watchdog_seconds=120,
        native_container_watchdog_seconds=42,
        maximum_active_condition_ns=20000000000,
        child_failsafe_ns=40000000000,
        action_ns=5000000000,
        boundary_rule=(
            "documented_real_host_session_after_baseline_and_previous_session; "
            "no_chat_or_container_boundary"
        ),
        execution_rule="strict_order_stop_all_remaining_on_acquisition_or_source_failure_no_retry",
        acquisition_authority=False,
        empirical_acceptance=False,
    )
    proposal["content_hash"] = payload_hash(proposal)
    inspect_environment(proposal, root)
    write_new(root / "transfer.json", proposal)
    for index in range(1, 4):
        write_new(
            root / f"session-{index:02d}.template.json",
            dict(
                schema_version="n11-transfer-session-record-v1",
                calibration_session_id=protocol["session_id"],
                session_id=f"{identifier}-session-{index:02d}",
                host_id=proposal["transfer_host_id"],
                prior_session_ended_at_utc=None,
                started_at_utc=None,
                documented_by=None,
                boundary_description=None,
                observed_context=dict(
                    boot_identity=None,
                    browser_version=None,
                    background_load_description=None,
                    source_manifest_hash=old["source_manifest_hash"],
                    runtime_context_hash=fitted["calibration"]["runtime_context_hash"],
                    image_sha256=old["image"],
                    host_platform=runtime["host_platform"],
                    host_arch=runtime["host_arch"],
                ),
            ),
        )
    return proposal


def inspect(file, expected_hash):
    file = Path(file).resolve()
    if sha(read_regular(file, 8 * 1024 * 1024)) != expected_hash:
        raise ValueError("transfer proposal hash changed")
    p = read(file)
    if p["content_hash"] != payload_hash({k: v for k, v in p.items() if k != "content_hash"}):
        raise ValueError("transfer content changed")
    cases = [{k: v for k, v in c.items() if k != "plan_sha256"} for c in p["cases"]]
    if (
        p["method"] != METHOD
        or p["method_spec"] != physical_transfer_spec()
        or cases != allocation(p["transfer_id"])
        or p["maximum_acquisitions"] != 18
        or p["session_count"] != 3
        or p["retry_allowed"] is not False
        or p["resume_allowed"] is not False
        or p["stop_on_failure"] is not True
        or p["new_training"] is not False
        or p["threshold_tuning"] is not False
        or p["independent_support_groups"] != 0
        or p["acquisition_authority"] is not False
    ):
        raise ValueError("transfer scope changed")
    study = Path(p["baseline_study"])
    if sha(read_regular(study, 8 * 1024 * 1024)) != p["baseline_study_sha256"]:
        raise ValueError("baseline study changed")
    old, protocol, fitted, frozen = baseline(study, Path(p["producer"]))
    if (
        sha(frozen) != p["frozen_fit_sha256"]
        or fitted["case_files"] != p["baseline_training_originals"]
        or p["calibration_session_id"] != protocol["session_id"]
        or p["source_manifest_hash"] != old["source_manifest_hash"]
        or p["calibration_ended_at_utc"] != read(study.parent / "job/result.json")["ended_at_utc"]
    ):
        raise ValueError("baseline fit/training custody changed")
    inspect_environment(p, file.parent)
    return p, fitted, frozen


def score_next(p, fitted, frozen, *, session_record, session_hash, case, prior_queries):
    """Read-only replay of the next planned query; no collection or session fabrication."""
    if not 0 <= len(prior_queries) < 18:
        raise ValueError("bounded complete prior-query prefix required")
    for slot, row in zip(p["cases"], prior_queries, strict=False):
        if row["state"] not in {"candidate_condition_prediction", "abstain"} or (
            row["query_id"],
            row["query_block_id"],
            row["query_session_id"],
        ) != (slot["acquisition_id"], slot["block_id"], slot["session_id"]):
            raise ValueError("prior query order differs")
    slot = p["cases"][len(prior_queries)]
    if (
        session_record["session_id"] != slot["session_id"]
        or session_record["host_id"] != p["transfer_host_id"]
    ):
        raise ValueError("next planned session required")
    case = Path(case)
    if sha(read_regular(case / "plan.json", 1024 * 1024)) != slot["plan_sha256"]:
        raise ValueError("query is not its allocated original plan")
    inspect_case(case, Path(p["producer"]))
    verify_training_files(fitted)
    return score_physical_transfer(
        read_regular(case / "acquisition.json", 4 * 1024 * 1024).decode(),
        fitted["blocks"],
        frozen_calibration_json=frozen.decode(),
        expected_fit_sha256=p["frozen_fit_sha256"],
        expected_source_manifest_hash=p["source_manifest_hash"],
        calibration_ended_at_utc=p["calibration_ended_at_utc"],
        session_record=session_record,
        expected_session_record_hash=session_hash,
        query_id=slot["acquisition_id"],
        query_block_id=slot["block_id"],
        prior_queries=prior_queries,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    prepare_parser = modes.add_parser("prepare")
    for name in ("study", "producer", "docker", "output-directory"):
        prepare_parser.add_argument("--" + name, type=Path, required=True)
    prepare_parser.add_argument("--identifier", required=True)
    for mode in ("inspect", "score"):
        sub = modes.add_parser(mode)
        sub.add_argument("--proposal", type=Path, required=True)
        sub.add_argument("--expected-sha256", required=True)
        if mode == "score":
            sub.add_argument("--session-record", type=Path, required=True)
            sub.add_argument("--session-hash", required=True)
            sub.add_argument("--case", type=Path, required=True)
            sub.add_argument("--prior-prediction", type=Path, action="append", default=[])
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "prepare":
        p = prepare(
            args.study,
            args.producer,
            args.docker,
            args.output_directory,
            identifier=args.identifier,
        )
        print(p["content_hash"])
        return
    p, fitted, frozen = inspect(args.proposal, args.expected_sha256)
    if args.mode == "inspect":
        print(
            json.dumps(
                dict(
                    state=p["state"],
                    proposed_queries=18,
                    native_acquisitions=0,
                    acquisition_authority=False,
                ),
                indent=2,
            )
        )
    else:
        decision = score_next(
            p,
            fitted,
            frozen,
            session_record=read(args.session_record),
            session_hash=args.session_hash,
            case=args.case,
            prior_queries=[read(f) for f in args.prior_prediction],
        )
        write_new(args.output, decision)
        print(json.dumps(decision, indent=2))


if __name__ == "__main__":
    main()
