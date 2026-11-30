"""Execute only an exactly reviewed, source-pinned four-case engineering pilot."""

import argparse
import datetime
import hashlib
import importlib.metadata
import json
import re
import subprocess
import sys
from pathlib import Path

from experiments.n11.physical_challenges.qualify import qualify_case, read_regular, verify_sources
from experiments.run_study_job import publish
from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.json_io import strict_json_loads

RECIPES = (
    "control_no_injected_fault",
    "mixed_delay_pressure",
    "delay_to_pressure",
    "pressure_to_delay",
)


def sha(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def file_sha(path):
    with Path(path).open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def inventory():
    return sorted(
        (
            dict(
                name=d.metadata["Name"],
                version=d.version,
                record_sha256=sha((d.read_text("RECORD") or "").encode()),
            )
            for d in importlib.metadata.distributions()
        ),
        key=lambda r: (r["name"].lower(), r["version"]),
    )


def verify_checkout_revisions(pilot):
    """The collector canonically binds Git metadata as well as source file bytes."""
    for repository in ("core", "producer"):
        revision = subprocess.run(  # noqa: S603
            ["git", "rev-parse", "HEAD"],  # noqa: S607 - same local Git used by preparation
            cwd=pilot[repository],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        ).stdout.strip()
        if revision != pilot[repository + "_revision"]:
            raise ValueError(f"changed {repository} checkout revision")


def write_new(path, value):
    with Path(path).open("x") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")


def owned_pressure_progress(acquisition_bytes):
    """Read declared phase witnesses; report workload evidence, never media degradation."""
    a = strict_json_loads(acquisition_bytes.decode())
    traces = [
        e["transcript"] for e in a["events"] if e.get("kind") == "n11_challenge_command_transcript"
    ]
    if len(traces) != 1:
        raise ValueError("unique lifecycle transcript required")
    terminal = strict_json_loads(traces[0]["records"][-1]["ack_json"])["events"]
    result = []
    for phase in ("degraded", "relief", "recovery"):
        starts = [e for e in terminal if e["kind"] == "phase_start" and e["phase"] == phase]
        ends = [e for e in terminal if e["kind"] == "phase_end" and e["phase"] == phase]
        if len(starts) != len(ends) or len(starts) != 1:
            raise ValueError("whole owned pressure phase required")
        a, b = starts[0]["witness"], ends[0]["witness"]
        p, q = a["pressure"], b["pressure"]
        active = p["active_workers"] == q["active_workers"] == 2
        evidence = dict(
            phase=phase,
            owned_workers=2 if active else 0,
            requirement_applies=active,
            positive_owned_cpu_progress=None,
        )
        if active:
            duration = b["read_end_ns"] - a["read_start_ns"]
            cpu = [y - x for x, y in zip(p["cpu_ns"], q["cpu_ns"], strict=True)]
            valid = (
                duration > 0
                and all(type(v) is int and v > 0 for v in cpu)
                and sum(cpu) <= 2 * duration
            )
            evidence.update(
                outer_elapsed_ns=duration,
                used_cpu_ns=cpu,
                positive_owned_cpu_progress=valid,
                resource_indicator=sum(cpu) * 100 >= 50 * duration
                and q["cgroup"]["nr_throttled"] > p["cgroup"]["nr_throttled"],
            )
        result.append(evidence)
    return dict(
        scope="owned_two_worker_cpu_progress_not_media_degradation",
        phases=result,
        owned_injection_progress_verified=all(
            not r["requirement_applies"] or r["positive_owned_cpu_progress"] is True for r in result
        ),
        resource_dose_verified=False,
        empirical_acceptance=False,
    )


def pilot_ids(pilot_id):
    if type(pilot_id) is not str or re.fullmatch(r"[a-z][a-z0-9]{1,15}", pilot_id) is None:
        raise ValueError("explicit fresh pilot identity required")
    return tuple(f"n11-raw-{pilot_id}-eng-{i:03d}" for i in range(1, 5))


def prior_exclusion_chain(prior_directory, exclusion_bytes):
    """Bind every closed slot to the original reviewed predecessor and terminal state."""
    prior = Path(prior_directory).resolve()
    original = read_regular(prior / "pilot.json", 4 * 1024 * 1024)
    p = strict_json_loads(original.decode())
    terminal_raw = read_regular(prior / "pilot-result.json", 1024 * 1024)
    terminal = strict_json_loads(terminal_raw.decode())
    auth = strict_json_loads(read_regular(prior / "authorization.json", 65536).decode())
    attempt = strict_json_loads(read_regular(prior / "pilot.attempt.json", 65536).decode())
    base_raw = read_regular(prior / "exclusions.json", 1024 * 1024)
    base = strict_json_loads(base_raw.decode())["excluded_case_ids"]
    carried = strict_json_loads(exclusion_bytes.decode())
    closed = [c["acquisition_id"] for c in p["cases"]]
    if (
        p["method"]
        not in (
            "n11-physical-challenge-engineering-pilot-v1",
            "n11-physical-challenge-engineering-pilot-v2",
        )
        or p["content_hash"] != payload_hash({k: v for k, v in p.items() if k != "content_hash"})
        or terminal["state"] not in ("failed_closed", "completed")
        or terminal["pilot_content_hash"] != p["content_hash"]
        or attempt["pilot_content_hash"] != p["content_hash"]
        or auth.get("state") != "approved"
        or auth.get("pilot_sha256") != sha(original)
        or auth.get("scope") != "four_case_engineering_only"
        or p["exclusions_sha256"] != sha(base_raw)
        or len(closed) != len(set(closed))
        or len(closed) != 4
        or len(base) < 960
        or len(base) != len(set(base))
        or set(base) & set(closed)
        or read_regular(prior / "exclusions-next.json", 1024 * 1024) != exclusion_bytes
        or carried.get("retry_allowed") is not False
        or len(carried["excluded_case_ids"]) != len(base) + 4
        or len(set(carried["excluded_case_ids"])) != len(base) + 4
        or set(carried["excluded_case_ids"]) != set(base) | set(closed)
    ):
        raise ValueError("closed predecessor and complete carried exclusion ledger required")
    return dict(
        prior_directory=str(prior),
        prior_pilot_sha256=sha(original),
        prior_terminal_sha256=sha(terminal_raw),
        exclusions_sha256=sha(exclusion_bytes),
        excluded_prior_ids=len(carried["excluded_case_ids"]),
    )


def inspect_pilot(file, authorization):
    file = Path(file).resolve()
    raw = read_regular(file, 4 * 1024 * 1024)
    p = strict_json_loads(raw.decode())
    auth = strict_json_loads(read_regular(Path(authorization), 65536).decode())
    if (
        p["method"] != "n11-physical-challenge-engineering-pilot-v2"
        or p["content_hash"] != payload_hash({k: v for k, v in p.items() if k != "content_hash"})
        or tuple(c["recipe"] for c in p["cases"]) != RECIPES
        or tuple(c["acquisition_id"] for c in p["cases"]) != pilot_ids(p["pilot_id"])
        or p["maximum_acquisitions"] != 4
        or p["retry_allowed"] is not False
        or p["stop_on_failure"] is not True
        or p["independent_support_groups"] != 0
    ):
        raise ValueError("changed engineering pilot scope")
    if (
        auth.get("pilot_sha256") != sha(raw)
        or auth.get("state") != "approved"
        or auth.get("maximum_acquisitions") != 4
        or auth.get("retry_allowed") is not False
        or auth.get("scope") != "four_case_engineering_only"
    ):
        raise ValueError("exact pilot review receipt required")
    return inspect_environment(p, file.parent)


def inspect_environment(p, root):
    """Shared frozen-file/runtime checks; callers first validate their own scope and approval."""
    root = Path(root)
    verify_checkout_revisions(p)
    producer = Path(p["producer"])
    for name, expected in p["core_sources"].items():
        if (
            file_sha(Path(p["core"]) / name) != expected
            or file_sha(root / "snapshot/core" / name) != expected
        ):
            raise ValueError("changed core source")
    verify_sources(root / "snapshot/producer", producer, p["producer_sources"])
    for name, expected in p["dependency_files"].items():
        if file_sha(name) != expected:
            raise ValueError("changed dependency or tool")
    if inventory() != p["python_inventory"] or sys.version != p["python_version"]:
        raise ValueError("changed Python dependency environment")
    excluded = read_regular(root / "exclusions.json", 1024 * 1024)
    if sha(excluded) != p["exclusions_sha256"]:
        raise ValueError("changed exclusions")
    ids = strict_json_loads(excluded.decode())["excluded_case_ids"]
    if len(ids) != p["excluded_prior_ids"] or len(set(ids)) != len(ids) or len(ids) < 964:
        raise ValueError("reviewed carried-forward exclusion ledger required")
    chain = p["prior_chain"]
    if chain.get("kind") == "closed_physical_challenge_study_v1":
        from experiments.n11.physical_challenges.study_lineage import prior_study_exclusion_chain

        current_chain = prior_study_exclusion_chain(chain["prior_directory"], excluded)
    elif "kind" in chain:
        raise ValueError("unknown predecessor chain")
    else:
        current_chain = prior_exclusion_chain(chain["prior_directory"], excluded)
    if current_chain != chain:
        raise ValueError("predecessor closure/ledger chain changed")
    for c in p["cases"]:
        if c["acquisition_id"] in ids:
            raise ValueError("pilot identity collides with exclusions")
        plan = root / "plans" / (c["acquisition_id"] + ".json")
        if (
            sha(read_regular(plan, 1024 * 1024)) != c["plan_sha256"]
            or read_regular(Path(str(plan) + ".exclusions.json"), 1024 * 1024) != excluded
        ):
            raise ValueError("changed case plan")
        v = strict_json_loads(plan.read_text())
        if (
            v["acquisition_id"] != c["acquisition_id"]
            or v["recipe"] != c["recipe"]
            or v["image"] != p["image"]
            or v["source_sha256"] != p["producer_sources"]
            or v["native_software_hash"] != p["native_software_hash"]
            or v["producer_revision"] != p["producer_revision"]
            or v["core_revision"] != p["core_revision"]
        ):
            raise ValueError("case source/recipe differs from pilot")
    docker = p["docker"]

    def command(args):
        return subprocess.run(  # noqa: S603
            [docker, *args], capture_output=True, text=True, check=True, timeout=15
        ).stdout.strip()

    if command(["context", "show"]) != p["docker_context"]:
        raise ValueError("changed Docker context")
    if command(["info", "--format", "{{.ServerVersion}}"]) != p["docker_server_version"]:
        raise ValueError("changed Docker server version")
    image = json.loads(command(["image", "inspect", p["image"], "--format", "{{json .}}"]))
    if image["Id"] != p["image"] or image["Os"] != "linux" or image["Architecture"] != "arm64":
        raise ValueError("cached fixture image unavailable or different")
    if command(["ps", "--quiet"]):
        raise ValueError("pilot requires idle Docker runtime")
    return p


def _run_cases(root, p, check, acquire, qualify):
    """One exclusive attempt; interrupted/failed suffix is closed, never resumed."""
    write_new(
        root / "pilot.attempt.json",
        dict(
            pilot_content_hash=p["content_hash"],
            started_utc=datetime.datetime.now(datetime.UTC).isoformat(),
            retry_allowed=False,
        ),
    )
    rows = [
        dict(recipe=c["recipe"], acquisition_id=c["acquisition_id"], status="unstarted")
        for c in p["cases"]
    ]
    failure = None

    def progress():
        return dict(pilot_content_hash=p["content_hash"], cases=rows, retry_allowed=False)

    publish(root / "pilot-progress.json", progress(), exclusive=True)
    try:
        for c, row in zip(p["cases"], rows, strict=True):
            check()
            row["status"] = "attempted"
            publish(root / "pilot-progress.json", progress())
            directory = acquire(c)
            report = qualify(directory)
            expected = (
                "rejected_changing_pair"
                if "_to_" in c["recipe"]
                else "descriptive_phase_rates_available"
            )
            if (
                report["measurements"]["state"] != "counter_windows_reconstructed"
                or report["projection"]["state"] != expected
            ):
                raise ValueError("native measurement/projection qualification failed")
            pressure = owned_pressure_progress(
                read_regular(directory / "acquisition.json", 4 * 1024 * 1024)
            )
            write_new(directory / "pilot-owned-progress.json", pressure)
            if not pressure["owned_injection_progress_verified"]:
                raise ValueError("owned pressure CPU progress unavailable")
            check()
            row["status"] = "verified"
            row["projection_state"] = expected
            write_new(directory / "pilot-qualification.json", report)
            publish(root / "pilot-progress.json", progress())
    except BaseException as error:
        failure = type(error).__name__ + ": " + str(error).split("\n")[0][:512]
        for row in rows:
            if row["status"] == "attempted":
                row["status"] = "failed_or_uncertain"
        raise
    finally:
        publish(root / "pilot-progress.json", progress())
        write_new(
            root / "pilot-result.json",
            dict(
                method=p["method"],
                pilot_content_hash=p["content_hash"],
                state="completed" if failure is None else "failed_closed",
                failure=failure,
                cases=rows,
                retry_allowed=False,
                independent_support_groups=0,
                empirical_acceptance=False,
            ),
        )


def execute(file, authorization):
    file, authorization = Path(file).resolve(), Path(authorization).resolve()
    p = inspect_pilot(file, authorization)
    root = file.parent
    collector = (
        Path(p["producer"])
        / "engine/runtime/scripts/research/n11/acquisition/physicalChallengeObservation.mjs"
    )

    def acquire(c):
        directory = root / "cases" / c["acquisition_id"]
        with (root / "logs" / (c["acquisition_id"] + ".log")).open("xb") as log:
            subprocess.run(  # noqa: S603
                [
                    p["node"],
                    str(collector),
                    "acquire",
                    "--plan",
                    str(root / "plans" / (c["acquisition_id"] + ".json")),
                    "--output-directory",
                    str(directory),
                ],
                cwd=Path(p["producer"]) / "engine/runtime",
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=120,
            )  # noqa: S603
        return directory

    return _run_cases(
        root,
        p,
        lambda: inspect_pilot(file, authorization),
        acquire,
        lambda d: qualify_case(d, Path(p["producer"])),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--authorization", type=Path, required=True)
    args = parser.parse_args()
    execute(args.pilot, args.authorization)


if __name__ == "__main__":
    main()
