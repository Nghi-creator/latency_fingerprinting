"""One reviewed prospective experiment; no retries or queries before a frozen valid fit."""

import argparse
import datetime
import subprocess
from pathlib import Path

from experiments.n11.physical_challenges.outcomes import summarize_outcomes
from experiments.n11.physical_challenges.pilot import inspect_environment, write_new
from experiments.n11.physical_challenges.processor import (
    build_calibration,
    inspect_case,
    load_study,
    read,
    score_source,
    verify_training_files,
)
from experiments.n11.physical_challenges.qualify import read_regular, sha
from experiments.run_study_job import publish


def inspect_study(file, authorization):
    p, protocol = load_study(file)
    auth = read(authorization, 65536)
    if (
        auth.get("state") != "approved"
        or auth.get("study_sha256") != sha(read_regular(Path(file), 8 * 1024 * 1024))
        or auth.get("scope") != "thirty_case_physical_challenge_study_only"
        or auth.get("maximum_acquisitions") != 30
        or auth.get("retry_allowed") is not False
    ):
        raise ValueError("exact thirty-case study review receipt required")
    if (
        p["maximum_acquisitions"] != 30
        or p["scope"] != "thirty_case_physical_challenge_study_only"
        or p["retry_allowed"] is not False
        or p["stop_on_failure"] is not True
        or p["independent_support_groups"] != 0
        or p["method_content_hash"] != protocol["method_content_hash"]
        or p["whole_job_watchdog_seconds"] != 5400
        or p["case_process_watchdog_seconds"] != 120
        or p["native_container_watchdog_seconds"] != 42
        or p["maximum_active_condition_ns"] != 20000000000
        or p["child_failsafe_ns"] != 40000000000
        or p["action_ns"] != 5000000000
    ):
        raise ValueError("changed study scope")
    if (
        protocol["excluded_case_ids"]
        != read(Path(file).resolve().parent / "exclusions.json")["excluded_case_ids"]
    ):
        raise ValueError("study/protocol exclusions differ")
    return inspect_environment(p, Path(file).resolve().parent)


def _run_study(root, p, check, acquire, qualify, fit, score, *, excluded_case_ids=()):
    root = Path(root)
    closed_ids = [c["acquisition_id"] for c in p["cases"]]
    if (
        len(set(excluded_case_ids)) != len(excluded_case_ids)
        or len(set(closed_ids)) != len(closed_ids)
        or set(excluded_case_ids) & set(closed_ids)
    ):
        raise ValueError("unique excluded and reserved study identities required")
    write_new(
        root / "study.attempt.json",
        dict(
            study_content_hash=p["content_hash"],
            started_utc=datetime.datetime.now(datetime.UTC).isoformat(),
            retry_allowed=False,
        ),
    )
    rows = [
        dict(
            acquisition_id=c["acquisition_id"],
            role=c["role"],
            block_id=c["block_id"],
            recipe=c["recipe"],
            status="unstarted",
        )
        for c in p["cases"]
    ]
    failure = None
    state = "completed"
    fitted = None
    frozen_fit = None

    def progress():
        return dict(study_content_hash=p["content_hash"], cases=rows, retry_allowed=False)

    publish(root / "study-progress.json", progress(), exclusive=True)
    try:
        for index, (c, row) in enumerate(zip(p["cases"], rows, strict=True)):
            if index == 18:
                check()
                fitted = fit()
                write_new(root / "calibration.json", fitted["calibration"])
                frozen_fit = sha(read_regular(root / "calibration.json", 4 * 1024 * 1024))
                write_new(
                    root / "calibration-freeze.json",
                    dict(
                        calibration_sha256=frozen_fit,
                        before_query_acquisitions=0,
                        training_originals=fitted["case_files"],
                    ),
                )
                if fitted["calibration"]["state"] != "candidate_calibration_available":
                    state = "calibration_unavailable_closed"
                    break
            check()
            if (
                index >= 18
                and sha(read_regular(root / "calibration.json", 4 * 1024 * 1024)) != frozen_fit
            ):
                raise ValueError("frozen calibration bytes changed")
            if index >= 18:
                verify_training_files(fitted)
            row["status"] = "attempted"
            publish(root / "study-progress.json", progress())
            directory = acquire(c)
            report = qualify(directory)
            q = report["qualification"]
            projection = q["projection"]["state"]
            if (
                q["state"] != "source_components_consistent"
                or not report["owned_progress"]["owned_injection_progress_verified"]
                or ("_to_" in c["recipe"] and projection != "rejected_changing_pair")
                or (
                    "_to_" not in c["recipe"]
                    and projection not in ("descriptive_phase_rates_available", "unavailable")
                )
            ):
                raise ValueError("case source/projection verification failed")
            write_new(directory / "study-qualification.json", q)
            write_new(directory / "study-owned-progress.json", report["owned_progress"])
            if index >= 18:
                if sha(read_regular(root / "calibration.json", 4 * 1024 * 1024)) != frozen_fit:
                    raise ValueError("frozen calibration bytes changed")
                decision = score(fitted, c, directory)
                write_new(directory / "prediction.json", decision)
                row["decision_state"] = decision["state"]
                row["predicted_condition"] = decision.get("predicted_condition")
                if decision["state"] == "rejected_query_input":
                    raise ValueError("query source/session/context eligibility rejected")
            check()
            row["status"] = "verified"
            row["projection_state"] = projection
            publish(root / "study-progress.json", progress())
    except BaseException as error:
        state = "failed_closed"
        failure = type(error).__name__ + ": " + str(error).split("\n")[0][:512]
        for row in rows:
            if row["status"] == "attempted":
                row["status"] = "failed_or_uncertain"
        raise
    finally:
        publish(root / "study-progress.json", progress())
        write_new(
            root / "exclusions-next.json",
            dict(excluded_case_ids=sorted([*excluded_case_ids, *closed_ids]), retry_allowed=False),
        )
        write_new(root / "outcome-summary.json", summarize_outcomes(rows))
        write_new(
            root / "study-result.json",
            dict(
                method=p["method"],
                state=state,
                failure=failure,
                study_content_hash=p["content_hash"],
                cases=rows,
                retry_allowed=False,
                independent_support_groups=0,
                empirical_acceptance=False,
            ),
        )


def execute(file, authorization):
    file = Path(file).resolve()
    p = inspect_study(file, authorization)
    root = file.parent
    protocol = read(root / "protocol.json")
    producer = Path(p["producer"])
    collector = (
        producer
        / "engine/runtime/scripts/research/n11/acquisition/physicalChallengeObservation.mjs"
    )

    def acquire(c):
        directory = root / "cases" / c["acquisition_id"]
        with (root / "logs" / (c["acquisition_id"] + ".log")).open("xb") as log:
            subprocess.run(  # noqa: S603 - reviewed source-pinned collector argv
                [
                    p["node"],
                    str(collector),
                    "acquire",
                    "--plan",
                    str(root / "plans" / (c["acquisition_id"] + ".json")),
                    "--output-directory",
                    str(directory),
                ],
                cwd=producer / "engine/runtime",
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=120,
            )  # noqa: S603
        return directory

    return _run_study(
        root,
        p,
        lambda: inspect_study(file, authorization),
        acquire,
        lambda d: inspect_case(d, producer),
        lambda: build_calibration(file, producer),
        lambda fitted, c, d: score_source(
            fitted,
            read_regular(d / "acquisition.json", 4 * 1024 * 1024).decode(),
            block_id=c["block_id"],
            session_id=protocol["session_id"],
        ),
        excluded_case_ids=protocol["excluded_case_ids"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True, type=Path)
    parser.add_argument("--authorization", required=True, type=Path)
    a = parser.parse_args()
    execute(a.study, a.authorization)


if __name__ == "__main__":
    main()
