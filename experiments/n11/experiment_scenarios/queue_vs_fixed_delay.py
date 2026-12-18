"""Private Pixelated pilot: forward-path queue wait vs fixed forward-path delay."""

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path

from experiments.n11.producer_copy import REVISION, patch
from experiments.n11.queue_only.matcher import reference, score
from experiments.n11.queue_only.stage import stage
from experiments.n11.queue_only.telemetry import analyze, save
from latency_fingerprinting.models import FeaturePolicyV1

DOCKER = "/Applications/Docker.app/Contents/Resources/bin/docker"
RELAY = Path(__file__).with_suffix(".cjs")


def rows(case, arm):
    contents = [json.loads(s) for s in (case / "queue.jsonl").read_text().splitlines()][1:]
    if len(contents) != 6:
        raise ValueError("missing phase")
    result = []
    for a, b in zip(contents[::2], contents[1::2], strict=True):
        n = b["waitN"] - a["waitN"]
        if n <= 0 or a["mode"] != arm or b["mode"] != arm or b["drops"] != 0:
            raise ValueError("relay dose or zero-drop verification failed")
        if arm == "queue" and b["heldVideo"] <= a["heldVideo"]:
            raise ValueError("no video packet waited behind another packet")
        result.append(dict(phase=b["phase"], packets=n, wait_ms=b["waitMs"] - a["waitMs"]))
    return result


def main():
    os.umask(0o077)
    repo = Path(__file__).resolve().parents[3]
    if Path.cwd() != repo or Path("local").is_symlink() or Path("local/evidence").is_symlink():
        raise ValueError("run from the repository root with local private storage")
    token = uuid.uuid4().hex[:10]
    root = Path("local/evidence").resolve() / ("queue-delay-" + token)
    root.mkdir(parents=True)
    print(root, flush=True)
    shutil.copyfile(__file__, root / "pilot.py")
    shutil.copyfile(RELAY, root / "relay.cjs")
    image = subprocess.check_output(  # noqa: S603
        [DOCKER, "image", "inspect", "b95f6599b115", "--format", "{{.Id}}"], text=True
    ).strip()
    script = stage(root / "producer")
    shutil.copyfile(RELAY, script.parent / "relay.cjs")
    patch(
        script.parent / "bridge.mjs",
        "capacity:options.capacity});",
        "capacity:options.capacity,arm:process.env.N11_DELAY_ARM,delay:Number(process.env.N11_FIXED_MS)});",
    )
    patch(
        script.parent / "export/rawObservationExport.mjs",
        "contained-queue-paired-v1",
        "contained-delay-paired-v1",
    )
    policy = FeaturePolicyV1.model_validate_json(
        Path("docs/analysis/N3_FEATURE_POLICY_SPEC.json").read_bytes()
    )
    arms = [
        ("queue", "calibration"),
        ("queue", "reference"),
        ("fixed", "reference"),
        ("fixed", "query"),
        ("queue", "query"),
        ("queue", "query"),
        ("fixed", "query"),
    ]
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is required for the Pixelated fixture")
    refs = []
    results = []
    fixed = None
    for i, (arm, role) in enumerate(arms):
        case = root / f"{i}-{arm}-{role}"
        case.mkdir()
        identity = f"n11-raw-delay-{token}-{i}"
        try:
            with (case / "log").open("x") as log:
                subprocess.run(  # noqa: S603
                    [node, str(script), str(case), image, REVISION, identity, "clean"],
                    stdout=log,
                    stderr=log,
                    check=True,
                    timeout=100,
                    env={**os.environ, "N11_DELAY_ARM": arm, "N11_FIXED_MS": str(fixed or 0)},
                )
            sample = rows(case, arm)
            _, response = analyze(case, "clean", identity, policy)
            mean = sum(p["wait_ms"] for p in sample) / sum(p["packets"] for p in sample)
            item = dict(
                slot=i,
                arm=arm,
                role=role,
                relay_wait_mean_ms=mean,
                phase_witness=sample,
                relay_drops=0,
            )
            if role == "calibration":
                fixed = round(mean)
                if not 5 <= fixed <= 200:
                    raise ValueError(f"implausible calibration: {fixed}")
                item["fixed_delay_ms"] = fixed
            else:
                if abs(mean - fixed) > max(10, fixed * 0.25):
                    raise ValueError(
                        f"mean {mean:.1f} ms failed the frozen matching tolerance around {fixed} ms"
                    )
                if role == "reference":
                    refs.append(reference(case, response, arm))
                else:
                    item.update(score(case, response, refs, policy))
        except Exception as exc:
            item = dict(slot=i, arm=arm, role=role, error=str(exc))
        save(case / "pilot_result.json", item)
        results.append(item)
        print({k: v for k, v in item.items() if k != "phase_witness"}, flush=True)
        if item.get("error") and role != "query":
            break
    save(root / "pilot_report.json", dict(results=results, fixed_delay_ms=fixed, planned=arms))
    return int(any("error" in item for item in results))


if __name__ == "__main__":
    raise SystemExit(main())
