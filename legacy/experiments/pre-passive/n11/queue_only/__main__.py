"""One bounded engineering comparison. Run from the core repository root."""

import os
import shutil
import subprocess
import uuid
from pathlib import Path

from experiments.n11.experiment_scenarios.queue_overflow import QUERY_ARMS, REFERENCE_ARMS
from experiments.n11.producer_copy import REVISION
from latency_fingerprinting.models import FeaturePolicyV1

from .matcher import reference, score
from .stage import stage
from .telemetry import analyze, save

DOCKER = "/Applications/Docker.app/Contents/Resources/bin/docker"
ORDER = REFERENCE_ARMS + QUERY_ARMS


def main():
    os.umask(0o077)
    token = uuid.uuid4().hex[:20]
    repo = Path(__file__).resolve().parents[3]
    if (
        Path.cwd() != repo
        or (repo / "local").is_symlink()
        or (repo / "local/evidence").is_symlink()
    ):
        raise ValueError("run from the repository root with local private storage")
    root = Path("local/evidence").resolve() / ("queue-" + token)
    root.mkdir(parents=True)
    print(root, flush=True)
    shutil.copytree(
        Path(__file__).parent, root / "runner", ignore=shutil.ignore_patterns("__pycache__")
    )
    try:
        image = subprocess.check_output(  # noqa: S603
            [DOCKER, "image", "inspect", "b95f6599b115", "--format", "{{.Id}}"], text=True
        ).strip()
        save(
            root / "schedule.json",
            dict(
                references=REFERENCE_ARMS,
                queries=QUERY_ARMS,
                image=image,
                producer=REVISION,
                keyframe_max_dist=12,
                burst_ms=350,
                capacity_packets={"clean": 512, "overflow": 2},
            ),
        )
        script = stage(root / "producer")
    except Exception as exc:
        save(root / "failure.json", dict(error=str(exc), unstarted=ORDER))
        raise
    policy = FeaturePolicyV1.model_validate_json(
        Path("docs/analysis/N3_FEATURE_POLICY_SPEC.json").read_bytes()
    )
    refs, results = [], []
    for i, arm in enumerate(ORDER):
        case = root / f"{i}-{arm}"
        case.mkdir()
        identity = f"n11-raw-q-{token}-{i}"
        result = dict(slot=i, truth=arm, role="reference" if i < 2 else "query")
        try:
            with (case / "log").open("x") as log:
                subprocess.run(  # noqa: S603
                    ["node", script, case, image, REVISION, identity, arm],  # noqa: S607
                    stdout=log,
                    stderr=log,
                    check=True,
                    timeout=90,
                )
            drops, response = analyze(case, arm, identity, policy)
            result.update(drops=drops)
            if i < 2:
                refs.append(reference(case, response, arm))
                result.update(status="reference")
            else:
                result.update(score(case, response, refs, policy))
                pick = result["prediction"]
                result["status"] = (
                    "abstain" if pick is None else "correct" if pick == arm else "wrong"
                )
        except Exception as exc:
            save(case / "failure.json", dict(error=str(exc)))
            result.update(status="failed", error=str(exc).splitlines()[0])
        save(case / "result.json", result)
        results.append(result)
        print(result, flush=True)
        if result["status"] == "failed" and i < 2:
            break
    save(
        root / "report.json",
        dict(
            results=results,
            unstarted=ORDER[len(results) :],
            counts={
                s: sum(r["status"] == s for r in results)
                for s in ("correct", "wrong", "abstain", "failed")
            },
        ),
    )
    return int(any(r["status"] == "failed" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
