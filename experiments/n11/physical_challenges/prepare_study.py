"""Prepare a concrete prospective experiment review; no acquisition authority."""

import argparse
import shutil
from pathlib import Path

from experiments.n11.physical_challenges.freeze import command, snapshot_environment
from experiments.n11.physical_challenges.pilot import (
    inspect_environment,
    prior_exclusion_chain,
    write_new,
)
from experiments.n11.physical_challenges.processor import inspect_case, read
from experiments.n11.physical_challenges.qualify import read_regular, sha
from experiments.n11.physical_challenges.study_lineage import prior_study_exclusion_chain
from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.protocols.physical_challenge_study import (
    create_physical_study,
)


def prepare(
    producer,
    image,
    exclusions,
    output,
    docker,
    *,
    study_id,
    session_id,
    prior_directory,
    prior_study_directory=None,
):
    core = Path(__file__).resolve().parents[3]
    producer = Path(producer).resolve()
    root = Path(output).resolve()
    docker = Path(docker).resolve()
    node = shutil.which("node")
    excluded = read_regular(Path(exclusions), 1024 * 1024)
    x = read(exclusions)
    if x.get("retry_allowed") is not False:
        raise ValueError("no-retry exclusion ledger required")
    chain = (
        prior_study_exclusion_chain(prior_study_directory, excluded)
        if prior_study_directory is not None
        else prior_exclusion_chain(prior_directory, excluded)
    )
    prior = Path(prior_directory).resolve()
    terminal = read(prior / "pilot-result.json")
    old = read(prior / "pilot.json")
    if terminal["state"] != "completed" or any(
        c["status"] != "verified" for c in terminal["cases"]
    ):
        raise ValueError("completed four-case engineering pilot required")
    if node is None:
        raise ValueError("Node required")
    # Re-read the qualified source before snapshotting a proposal. No new native run.
    proofs = {}
    for c in old["cases"]:
        q = inspect_case(prior / "cases" / c["acquisition_id"], producer)["qualification"]
        proofs[c["acquisition_id"]] = dict(
            report_hash=payload_hash(q), original_sha256=q["original_sha256"]
        )
    native = read(prior / "preflight.json")
    if old["image"] != image:
        raise ValueError("pilot image differs")
    protocol = create_physical_study(
        study_id=study_id,
        session_id=session_id,
        source_manifest_hash=native["source_manifest_hash"],
        image_sha256=image,
        excluded_case_ids=x["excluded_case_ids"],
    )
    root.mkdir(mode=0o700)
    for name in (
        "plans",
        "cases",
        "logs",
        "snapshot/core",
        "snapshot/producer",
        "snapshot/dependencies",
    ):
        (root / name).mkdir(parents=True)
    (root / "exclusions.json").write_bytes(excluded)
    write_new(root / "protocol.json", protocol)
    revision = command(["git", "rev-parse", "HEAD"], core)
    cases = []
    plans = []
    for c in protocol["cases"]:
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
                image,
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
        plans.append(plan)
        if (
            plan["source_manifest_hash"] != native["source_manifest_hash"]
            or plan["native_software_hash"] != old["native_software_hash"]
        ):
            raise ValueError("producer changed since native pilot")
        cases.append({**c, "plan_sha256": sha(read_regular(file, 1024 * 1024))})
    environment = snapshot_environment(core, producer, root, image, docker, plans)
    study = {**environment, "method": "n11-physical-challenge-study-v1"}
    study.update(
        study_id=study_id,
        state="prepared_pending_exact_review",
        scope="thirty_case_physical_challenge_study_only",
        protocol_sha256=sha(read_regular(root / "protocol.json", 4 * 1024 * 1024)),
        method_content_hash=protocol["method_content_hash"],
        prior_chain=chain,
        engineering_evidence=proofs,
        engineering_pilot_directory=str(prior),
        exclusions_sha256=sha(excluded),
        excluded_prior_ids=len(x["excluded_case_ids"]),
        cases=cases,
        maximum_acquisitions=30,
        retry_allowed=False,
        resume_allowed=False,
        stop_on_failure=True,
        independent_support_groups=0,
        whole_job_watchdog_seconds=5400,
        case_process_watchdog_seconds=120,
        native_container_watchdog_seconds=42,
        maximum_active_condition_ns=20000000000,
        child_failsafe_ns=40000000000,
        action_ns=5000000000,
        old_fit_reuse=False,
        new_acquisitions=0,
        empirical_acceptance=False,
        acquisition_authority=False,
    )
    study["content_hash"] = payload_hash(study)
    inspect_environment(study, root)
    write_new(root / "study.json", study)
    write_new(
        root / "preflight.json",
        dict(
            state="prepared_pending_exact_review",
            new_acquisitions=0,
            engineering_cases_replayed=4,
            cached_image=image,
            running_containers=[],
            core_files=len(environment["core_sources"]),
            producer_files=len(environment["producer_sources"]),
        ),
    )
    return study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("producer", "exclusions", "output-directory", "docker", "prior-pilot-directory"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("study-id", "session-id", "image"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--prior-study-directory", type=Path)
    a = parser.parse_args()
    p = prepare(
        a.producer,
        a.image,
        a.exclusions,
        a.output_directory,
        a.docker,
        study_id=a.study_id,
        session_id=a.session_id,
        prior_directory=a.prior_pilot_directory,
        prior_study_directory=a.prior_study_directory,
    )
    print(p["content_hash"])


if __name__ == "__main__":
    main()
