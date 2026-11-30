"""Freeze a four-case review subject and runtime preflight; never acquire a case."""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from experiments.n11.physical_challenges.pilot import (
    RECIPES,
    file_sha,
    inventory,
    pilot_ids,
    prior_exclusion_chain,
    sha,
    verify_checkout_revisions,
    write_new,
)
from experiments.n11.physical_challenges.qualify import read_regular, verify_sources
from experiments.n11.physical_challenges.study_lineage import prior_study_exclusion_chain
from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.projections.physical_challenge_projection import (
    physical_challenge_projection_spec,
)
from latency_fingerprinting.json_io import strict_json_loads


def prepare(
    producer,
    image,
    exclusions,
    output,
    docker,
    *,
    pilot_id,
    prior_directory=None,
    prior_study_directory=None,
):
    core = Path(__file__).resolve().parents[3]
    producer = Path(producer).resolve()
    root = Path(output).resolve()
    docker = Path(docker).resolve()
    node = shutil.which("node")
    if node is None or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("Node and exact cached image digest required")
    ids = pilot_ids(pilot_id)
    excluded = read_regular(Path(exclusions), 1024 * 1024)
    x = strict_json_loads(excluded.decode())
    if (
        x.get("retry_allowed") is not False
        or len(x["excluded_case_ids"]) < 964
        or len(set(x["excluded_case_ids"])) != len(x["excluded_case_ids"])
        or set(ids) & set(x["excluded_case_ids"])
    ):
        raise ValueError("carried exclusion ledger and fresh slots required")
    if (prior_directory is None) == (prior_study_directory is None):
        raise ValueError("one closed predecessor required")
    prior_chain = (
        prior_study_exclusion_chain(prior_study_directory, excluded)
        if prior_study_directory is not None
        else prior_exclusion_chain(prior_directory, excluded)
    )

    def cmd(args, cwd=core):
        return subprocess.run(  # noqa: S603
            args, cwd=cwd, check=True, capture_output=True, text=True, timeout=60
        ).stdout.strip()

    context = cmd([str(docker), "context", "show"])
    server = cmd([str(docker), "info", "--format", "{{.ServerVersion}}"])
    cached = json.loads(cmd([str(docker), "image", "inspect", image, "--format", "{{json .}}"]))
    if (
        cached["Id"] != image
        or cached["Os"] != "linux"
        or cached["Architecture"] != "arm64"
        or cmd([str(docker), "ps", "--quiet"])
    ):
        raise ValueError("idle runtime and cached Linux/arm64 image required")
    runtime = producer / "engine/runtime"
    versions = json.loads(
        cmd(
            [
                node,
                "--input-type=module",
                "-e",
                "import {chromium} from 'playwright';"
                "import {createRequire} from 'node:module';const r=createRequire(import.meta.url);"
                "console.log(JSON.stringify({node:process.version,"
                "playwright:r('playwright/package.json').version,"
                "typescript:r('typescript/package.json').version,"
                "browser:chromium.executablePath()}));",
            ],
            runtime,
        )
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
    core_revision = cmd(["git", "rev-parse", "HEAD"])
    collector = runtime / "scripts/research/n11/acquisition/physicalChallengeObservation.mjs"
    cases = []
    plans = []
    for identifier, recipe in zip(ids, RECIPES, strict=True):
        plan = root / "plans" / (identifier + ".json")
        cmd(
            [
                node,
                str(collector),
                "prepare",
                "--image",
                image,
                "--acquisition-id",
                identifier,
                "--core-revision",
                core_revision,
                "--recipe",
                recipe,
                "--exclusions",
                str(root / "exclusions.json"),
                "--output",
                str(plan),
            ],
            runtime,
        )
        raw = read_regular(plan, 1024 * 1024)
        p = strict_json_loads(raw.decode())
        plans.append(p)
        cases.append(
            dict(
                acquisition_id=identifier,
                recipe=recipe,
                plan_sha256=sha(raw),
                status="proposed_unstarted",
            )
        )
    p = plans[0]
    if any(
        v["source_sha256"] != p["source_sha256"]
        or v["native_software_hash"] != p["native_software_hash"]
        or v["producer_revision"] != p["producer_revision"]
        or v["core_revision"] != core_revision
        for v in plans
    ):
        raise ValueError("source changed between case preparations")
    cmd(
        [
            node,
            "--input-type=module",
            "-e",
            "const fs=await import('node:fs/promises');"
            "const {freezeSourceFiles}=await import(process.argv[1]);"
            "const p=JSON.parse(await fs.readFile(process.argv[3]));"
            "await freezeSourceFiles(process.argv[2],p.source_sha256);",
            (runtime / "scripts/research/n11/acquisition/rawObservation.mjs").as_uri(),
            str(root / "snapshot/producer"),
            str(root / "plans" / (ids[0] + ".json")),
        ],
        runtime,
    )
    verify_sources(root / "snapshot/producer", producer, p["source_sha256"])
    code = (
        sorted((core / "src").rglob("*.py"))
        + sorted(Path(__file__).parent.glob("*.py"))
        + [core / "experiments/run_study_job.py"]
    )
    core_sources = {}
    for file in code:
        name = str(file.relative_to(core))
        target = root / "snapshot/core" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
        core_sources[name] = file_sha(file)
    dependency_files = {}
    texts = [
        core / "pyproject.toml",
        core / ".venv/pyvenv.cfg",
        producer / "package.json",
        producer / "package-lock.json",
        runtime / "package.json",
        runtime / "package-lock.json",
        producer / "node_modules/.package-lock.json",
    ]
    for index, file in enumerate(texts):
        target = root / "snapshot/dependencies" / (f"{index:02d}-" + file.name)
        shutil.copyfile(file, target)
        dependency_files[str(file)] = file_sha(file)
    for file in (Path(sys.executable), Path(node), docker, Path(versions["browser"])):
        dependency_files[str(file)] = file_sha(file)
    python_inventory = inventory()
    pilot = dict(
        method="n11-physical-challenge-engineering-pilot-v2",
        pilot_id=pilot_id,
        prior_chain=prior_chain,
        state="prepared_pending_exact_review",
        scope="four_case_engineering_only",
        purpose="source_lifecycle_media_and_projection_verification_not_recognition",
        core=str(core),
        producer=str(producer),
        python=sys.executable,
        node=node,
        docker=str(docker),
        docker_context=context,
        docker_server_version=server,
        image=image,
        image_os=cached["Os"],
        image_arch=cached["Architecture"],
        core_revision=core_revision,
        producer_revision=p["producer_revision"],
        core_sources=core_sources,
        producer_sources=p["source_sha256"],
        source_manifest_hash=p["source_manifest_hash"],
        native_software_hash=p["native_software_hash"],
        dependency_files=dependency_files,
        python_version=sys.version,
        python_inventory=python_inventory,
        host_browser_versions=versions,
        exclusions_sha256=sha(excluded),
        excluded_prior_ids=len(x["excluded_case_ids"]),
        cases=cases,
        maximum_acquisitions=4,
        retry_allowed=False,
        stop_on_failure=True,
        resume_allowed=False,
        session_scope="one_correlated_host_engineering_session_no_claimed_independent_boundary",
        independent_support_groups=0,
        maximum_active_condition_ns=20_000_000_000,
        child_failsafe_ns=40_000_000_000,
        action_ns=5_000_000_000,
        native_container_watchdog_seconds=42,
        case_process_watchdog_seconds=120,
        whole_job_watchdog_seconds=900,
        expected_constant_projection="descriptive_phase_rates_available",
        expected_changing_projection="rejected_changing_pair",
        require_all_measurement_windows=True,
        require_positive_owned_cpu_progress=True,
        resource_indicator="descriptive_only_existing_50_percent_one_core_plus_throttled_period_progress",
        projection_spec=physical_challenge_projection_spec(),
        old_fit_reuse=False,
        training=False,
        prediction=False,
        new_acquisitions=0,
        native_qualification=False,
        empirical_acceptance=False,
        acquisition_authority=False,
    )
    if (
        any(
            file_sha(core / name) != expected or file_sha(root / "snapshot/core" / name) != expected
            for name, expected in core_sources.items()
        )
        or inventory() != python_inventory
    ):
        raise ValueError("source/dependency change during preparation")
    pilot["content_hash"] = payload_hash(pilot)
    verify_checkout_revisions(pilot)
    write_new(root / "pilot.json", pilot)
    write_new(
        root / "preflight.json",
        dict(
            state="ready_for_exact_review",
            cached_image=image,
            docker_server_version=server,
            docker_context=context,
            running_containers=[],
            host_browser=versions,
            source_manifest_hash=p["source_manifest_hash"],
            native_software_hash=p["native_software_hash"],
            core_files=len(core_sources),
            producer_files=len(p["source_sha256"]),
            python_packages=len(python_inventory),
            new_acquisitions=0,
        ),
    )
    return pilot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--producer", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--exclusions", type=Path, required=True)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--docker", type=Path, required=True)
    parser.add_argument("--pilot-id", required=True)
    prior = parser.add_mutually_exclusive_group(required=True)
    prior.add_argument("--prior-pilot-directory", type=Path)
    prior.add_argument("--prior-study-directory", type=Path)
    args = parser.parse_args()
    p = prepare(
        args.producer,
        args.image,
        args.exclusions,
        args.output_directory,
        args.docker,
        pilot_id=args.pilot_id,
        prior_directory=args.prior_pilot_directory,
        prior_study_directory=args.prior_study_directory,
    )
    print(
        json.dumps(
            dict(
                state=p["state"],
                content_hash=p["content_hash"],
                maximum_acquisitions=4,
                new_acquisitions=0,
            )
        )
    )


if __name__ == "__main__":
    main()
