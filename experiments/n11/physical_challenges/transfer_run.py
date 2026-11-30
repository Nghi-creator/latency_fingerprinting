"""Run one reviewed later-session block pair; never invent or cross a host boundary."""

import argparse
import datetime
import subprocess
from pathlib import Path

from experiments.n11.physical_challenges.pilot import inspect_environment, write_new
from experiments.n11.physical_challenges.processor import read, verify_training_files
from experiments.n11.physical_challenges.qualify import read_regular, sha
from experiments.n11.physical_challenges.transfer import inspect, score_next
from experiments.run_study_job import publish
from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates.cross_session_candidate import (
    _session,
    _timestamp,
)


def now():
    return datetime.datetime.now(datetime.UTC).isoformat()


def run_session(root, p, index, *, record, check, acquire, score):
    """Exclusive per-session attempts and one monotone, no-retry eighteen-slot ledger."""
    root = Path(root)
    if type(index) is not int or not 1 <= index <= 3:
        raise ValueError("session index must be 1..3")
    if (root / "transfer-result.json").exists():
        raise ValueError("transfer cohort already closed")
    start = (index - 1) * 6
    if index == 1:
        write_new(
            root / "transfer.attempt.json",
            dict(content_hash=p["content_hash"], started_at_utc=now()),
        )
        rows = [{**c, "status": "unstarted"} for c in p["cases"]]
        publish(
            root / "transfer-progress.json",
            dict(content_hash=p["content_hash"], cases=rows),
            exclusive=True,
        )
    else:
        if read(root / "transfer.attempt.json")["content_hash"] != p["content_hash"]:
            raise ValueError("transfer attempt identity changed")
        previous = read(root / f"session-{index - 1:02d}" / "session-result.json")
        if previous["state"] != "completed" or _timestamp(
            record["prior_session_ended_at_utc"]
        ) < _timestamp(previous["ended_at_utc"]):
            raise ValueError("previous session must complete before the next boundary")
        saved = read(root / "transfer-progress.json")
        if saved["content_hash"] != p["content_hash"]:
            raise ValueError("transfer progress identity changed")
        rows = saved["cases"]
        if previous["cases"] != rows[start - 6 : start]:
            raise ValueError("prior terminal prefix changed")
        if len(rows) != 18 or any(
            any(row[k] != slot[k] for k in slot)
            or row["status"] != ("verified" if i < start else "unstarted")
            for i, (row, slot) in enumerate(zip(rows, p["cases"], strict=True))
        ):
            raise ValueError("complete ordered transfer prefix required")
    directory = root / f"session-{index:02d}"
    directory.mkdir(mode=0o700)
    write_new(directory / "session-record.json", record)
    write_new(directory / "session.attempt.json", dict(started_at_utc=now(), retry_allowed=False))
    failure = None
    try:
        for c, row in zip(p["cases"][start : start + 6], rows[start : start + 6], strict=True):
            check()
            row["status"] = "attempted"
            publish(
                root / "transfer-progress.json", dict(content_hash=p["content_hash"], cases=rows)
            )
            case = acquire(c)
            decision = score(c, case)
            write_new(Path(case) / "prediction.json", decision)
            if decision["state"] not in {"candidate_condition_prediction", "abstain"}:
                raise ValueError("transfer source/context/calibration unavailable or rejected")
            check()
            row.update(
                status="verified",
                decision_state=decision["state"],
                predicted_condition=decision["predicted_condition"],
            )
            row["prediction_sha256"] = sha(
                read_regular(Path(case) / "prediction.json", 4 * 1024 * 1024)
            )
            publish(
                root / "transfer-progress.json", dict(content_hash=p["content_hash"], cases=rows)
            )
    except BaseException as error:
        failure = type(error).__name__ + ": " + str(error).split("\n")[0][:512]
        for row in rows:
            if row["status"] == "attempted":
                row["status"] = "failed_or_uncertain"
        raise
    finally:
        publish(root / "transfer-progress.json", dict(content_hash=p["content_hash"], cases=rows))
        write_new(
            directory / "session-result.json",
            dict(
                state="completed" if failure is None else "failed_closed",
                failure=failure,
                ended_at_utc=now(),
                cases=rows[start : start + 6],
                independent_support_groups=0,
            ),
        )
        if failure is not None or index == 3:
            write_new(
                root / "transfer-result.json",
                dict(
                    state="completed" if failure is None else "failed_closed",
                    failure=failure,
                    cases=rows,
                    ended_at_utc=now(),
                    retry_allowed=False,
                    independent_support_groups=0,
                    empirical_acceptance=False,
                ),
            )
            excluded = read(root / "exclusions.json")["excluded_case_ids"]
            write_new(
                root / "exclusions-next.json",
                dict(
                    excluded_case_ids=sorted(
                        set(excluded) | {c["acquisition_id"] for c in p["cases"]}
                    ),
                    retry_allowed=False,
                ),
            )


def execute(proposal, authorization, record_file, boundary_file, index):
    proposal = Path(proposal).resolve()
    root = proposal.parent
    auth = read(authorization, 65536)
    # No Docker access or attempt before this exact eighteen-query approval.
    if (
        auth.get("state") != "approved"
        or auth.get("transfer_sha256") != sha(read_regular(proposal, 8 * 1024 * 1024))
        or auth.get("scope") != "eighteen_query_three_later_session_transfer_only"
        or auth.get("maximum_acquisitions") != 18
        or auth.get("retry_allowed") is not False
    ):
        raise ValueError("exact eighteen-query cross-session collection approval required")
    if type(index) is not int or not 1 <= index <= 3:
        raise ValueError("session index must be 1..3")
    record = read(record_file, 65536)
    boundary = read(boundary_file, 65536)
    raw_proposal = read(proposal)
    session_id = f"{raw_proposal['transfer_id']}-session-{index:02d}"
    _session(record, payload_hash(record), raw_proposal["calibration_session_id"])
    if (
        record["session_id"] != session_id
        or record["host_id"] != raw_proposal["transfer_host_id"]
        or boundary.get("state") != "reviewed_actual_host_boundary"
        or boundary.get("session_record_hash") != payload_hash(record)
        or boundary.get("transfer_sha256") != auth["transfer_sha256"]
        or not boundary.get("evidence_files")
        or _timestamp(record["prior_session_ended_at_utc"])
        < _timestamp(raw_proposal["calibration_ended_at_utc"])
        or _timestamp(record["started_at_utc"]) > _timestamp(now())
    ):
        raise ValueError("reviewed genuine later host boundary required")
    for file, digest in boundary["evidence_files"].items():
        if sha(read_regular(Path(file), 1024 * 1024)) != digest:
            raise ValueError("boundary observation bytes changed")
    p, fitted, frozen = inspect(proposal, auth["transfer_sha256"])
    observed = record["observed_context"]
    if (
        observed["source_manifest_hash"] != p["source_manifest_hash"]
        or observed["runtime_context_hash"] != fitted["calibration"]["runtime_context_hash"]
        or observed["image_sha256"] != p["image"]
    ):
        raise ValueError("session source/runtime record differs before acquisition")
    prior = []
    progress = read(root / "transfer-progress.json")["cases"] if index > 1 else []
    for c in p["cases"][: (index - 1) * 6]:
        file = root / "cases" / c["acquisition_id"] / "prediction.json"
        row = progress[len(prior)]
        if (
            row["acquisition_id"] != c["acquisition_id"]
            or sha(read_regular(file, 4 * 1024 * 1024)) != row["prediction_sha256"]
        ):
            raise ValueError("prior prediction custody changed")
        prior.append(read(file))

    def check():
        inspect_environment(p, root)
        verify_training_files(fitted)
        if (
            read(authorization, 65536) != auth
            or read(record_file, 65536) != record
            or read(boundary_file, 65536) != boundary
        ):
            raise ValueError("review/record changed during session")
        for file, digest in boundary["evidence_files"].items():
            if sha(read_regular(Path(file), 1024 * 1024)) != digest:
                raise ValueError("boundary evidence changed during session")

    def acquire(c):
        target = root / "cases" / c["acquisition_id"]
        with (root / "logs" / (c["acquisition_id"] + ".log")).open("xb") as log:
            subprocess.run(  # noqa: S603 -- source-pinned explicit argv; no shell
                [
                    p["node"],
                    str(
                        Path(p["producer"])
                        / "engine/runtime/scripts/research/n11/acquisition"
                        / "physicalChallengeObservation.mjs"
                    ),
                    "acquire",
                    "--plan",
                    str(root / "plans" / (c["acquisition_id"] + ".json")),
                    "--output-directory",
                    str(target),
                ],
                cwd=Path(p["producer"]) / "engine/runtime",
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=120,
            )  # noqa: S603
        return target

    def score(c, case):
        decision = score_next(
            p,
            fitted,
            frozen,
            session_record=record,
            session_hash=payload_hash(record),
            case=case,
            prior_queries=prior,
        )
        prior.append(decision)
        return decision

    check()
    run_session(root, p, index, record=record, check=check, acquire=acquire, score=score)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("proposal", "authorization", "session-record", "boundary-review"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--session-index", type=int, required=True)
    args = parser.parse_args()
    execute(
        args.proposal,
        args.authorization,
        args.session_record,
        args.boundary_review,
        args.session_index,
    )


if __name__ == "__main__":
    main()
