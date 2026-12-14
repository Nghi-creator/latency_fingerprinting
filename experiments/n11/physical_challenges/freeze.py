"""File/environment snapshots for review only. Never launches a container."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from experiments.n11.physical_challenges.pilot import file_sha, inventory
from experiments.n11.physical_challenges.qualify import verify_sources


def command(args, cwd):
    return subprocess.run(  # noqa: S603 - explicit argv supplied by the local preparer
        args, cwd=cwd, capture_output=True, text=True, check=True, timeout=60
    ).stdout.strip()


def snapshot_environment(core, producer, root, image, docker, plans):
    runtime = producer / "engine/runtime"
    node = shutil.which("node")
    if node is None:
        raise ValueError("Node required")
    context = command([str(docker), "context", "show"], core)
    server = command([str(docker), "info", "--format", "{{.ServerVersion}}"], core)
    cached = json.loads(
        command([str(docker), "image", "inspect", image, "--format", "{{json .}}"], core)
    )
    if (
        cached["Id"] != image
        or cached["Os"] != "linux"
        or cached["Architecture"] != "arm64"
        or command([str(docker), "ps", "--quiet"], core)
    ):
        raise ValueError("idle cached Linux/arm64 runtime required")
    versions = json.loads(
        command(
            [
                node,
                "--input-type=module",
                "-e",
                "import {chromium} from 'playwright';import {createRequire} from 'node:module';"
                "const r=createRequire(import.meta.url);"
                "console.log(JSON.stringify({node:process.version,"
                "playwright:r('playwright/package.json').version,typescript:r('typescript/package.json').version,"
                "browser:chromium.executablePath()}));",
            ],
            runtime,
        )
    )
    first = plans[0]
    for p in plans:
        for key in (
            "source_sha256",
            "source_manifest_hash",
            "native_software_hash",
            "producer_revision",
            "core_revision",
            "image",
        ):
            if p[key] != first[key]:
                raise ValueError("source/revision changed between preparations")
    command(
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
            str(root / "plans" / (first["acquisition_id"] + ".json")),
        ],
        runtime,
    )
    verify_sources(root / "snapshot/producer", producer, first["source_sha256"])
    sources = {}
    for file in (
        sorted((core / "src").rglob("*.py"))
        + sorted((core / "legacy/src").rglob("*.py"))
        + sorted(Path(__file__).parent.glob("*.py"))
        + [core / "experiments/run_study_job.py"]
    ):
        name = str(file.relative_to(core))
        target = root / "snapshot/core" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
        sources[name] = file_sha(file)
    deps = {}
    for i, file in enumerate(
        [
            core / "pyproject.toml",
            core / ".venv/pyvenv.cfg",
            producer / "package.json",
            producer / "package-lock.json",
            runtime / "package.json",
            runtime / "package-lock.json",
            producer / "node_modules/.package-lock.json",
        ]
    ):
        target = root / "snapshot/dependencies" / (f"{i:02d}-" + file.name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
        deps[str(file)] = file_sha(file)
    for file in (Path(sys.executable), Path(node), docker, Path(versions["browser"])):
        deps[str(file)] = file_sha(file)
    return dict(
        core=str(core),
        producer=str(producer),
        python=sys.executable,
        node=node,
        docker=str(docker),
        docker_context=context,
        docker_server_version=server,
        image=image,
        image_os="linux",
        image_arch="arm64",
        core_revision=first["core_revision"],
        producer_revision=first["producer_revision"],
        core_sources=sources,
        producer_sources=first["source_sha256"],
        source_manifest_hash=first["source_manifest_hash"],
        native_software_hash=first["native_software_hash"],
        dependency_files=deps,
        python_version=sys.version,
        python_inventory=inventory(),
        host_browser_versions=versions,
    )
