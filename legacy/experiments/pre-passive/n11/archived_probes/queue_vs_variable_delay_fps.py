"""Verify the FPS probe's network load and queue-delay effects on the local fixture."""

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from statistics import median

from experiments.n11.experiment_scenarios.queue_vs_fixed_delay import DOCKER
from experiments.n11.experiment_scenarios.queue_vs_variable_delay import RELAY
from experiments.n11.producer_copy import REVISION, patch
from experiments.n11.queue_only import verify_phase
from experiments.n11.queue_only.stage import stage
from experiments.n11.queue_only.telemetry import PHASES, analyze, save
from latency_fingerprinting.models import FeaturePolicyV1

ARMS = ("queue", "variable", "variable", "queue")
VARIABLE_DELAY_MS = 50
VARIABLE_AMPLITUDE_MS = 16


def phase_doses(case, arm):
    endpoint, *rows = [json.loads(line) for line in (case / "queue.jsonl").read_text().splitlines()]
    if [(r["phase"], r["edge"]) for r in rows] != [
        (p, e) for p in PHASES for e in ("start", "end")
    ]:
        raise ValueError("missing phase checkpoints")
    if any(
        r["pair"] != rows[0]["pair"]
        or r["ssrc"] != rows[0]["ssrc"]
        or r["changes"] != rows[0]["changes"]
        for r in rows
    ):
        raise ValueError("unstable browser path")
    doses = {}
    for a, b in zip(rows[::2], rows[1::2], strict=True):
        if (
            verify_phase("clean", endpoint["port"], a, b)
            or a["mode"] != arm
            or b["mode"] != arm
            or a["drops"]
            or b["drops"]
        ):
            raise ValueError("unexpected arm or packet drops")
        if arm == "queue" and b["heldVideo"] <= a["heldVideo"]:
            raise ValueError("no observed queue wait")
        time_ms = b["sampleMs"] - a["sampleMs"]
        sent = b["waitN"] - a["waitN"]
        bytes_seen = b["offeredBytes"] - a["offeredBytes"]
        wait = b["waitMs"] - a["waitMs"]
        if min(time_ms, sent, bytes_seen) <= 0 or wait < 0:
            raise ValueError("missing valid packet and time deltas")
        doses[b["phase"]] = dict(
            bytes=bytes_seen,
            duration_ms=time_ms,
            video_kbps=bytes_seen * 8 / time_ms,
            relay_mean_delay_ms=wait / sent,
        )
    return doses


def main():
    os.umask(0o077)
    if (
        Path.cwd() != Path(__file__).resolve().parents[3]
        or Path("local").is_symlink()
        or Path("local/evidence").is_symlink()
    ):
        raise ValueError("run from the repository root with private local evidence")
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is required")
    token = uuid.uuid4().hex[:10]
    root = Path("local/evidence").resolve() / ("queue-variable-fps-" + token)
    root.mkdir(parents=True)
    print(root, flush=True)
    shutil.copyfile(__file__, root / "fps_runner.py")
    shutil.copyfile(RELAY, root / "relay.cjs")
    image = subprocess.check_output(  # noqa: S603
        [DOCKER, "image", "inspect", "b95f6599b115", "--format", "{{.Id}}"], text=True
    ).strip()
    script = stage(root / "producer")
    shutil.copyfile(RELAY, script.parent / "relay.cjs")
    patch(
        script.parent / "bridge.mjs",
        "capacity:options.capacity});",
        "capacity:options.capacity,arm:process.env.N11_DELAY_ARM,"
        "delay:Number(process.env.N11_FIXED_MS),amp:Number(process.env.N11_AMP_MS)});",
    )
    patch(
        script.parent / "export/rawObservationExport.mjs",
        "contained-queue-paired-v1",
        "contained-queue-variable-fps-v1",
    )
    policy = FeaturePolicyV1.model_validate_json(
        Path("docs/analysis/N3_FEATURE_POLICY_SPEC.json").read_bytes()
    )
    save(
        root / "plan.json",
        dict(
            arms=ARMS,
            change_fps=[30, 24, 30],
            center_ms=VARIABLE_DELAY_MS,
            amplitude_ms=VARIABLE_AMPLITUDE_MS,
            target_min_video_reduction_percent=10,
            queue_reduction_of_interest_ms=3,
            browser_pair_rtt_tolerance_ms=8,
            browser_pair_jitter_tolerance_ms=4,
        ),
    )
    results = []
    for i, arm in enumerate(ARMS):
        case = root / f"{i}-{arm}"
        case.mkdir()
        identity = f"n11-raw-fpsv-{token}-{i}"
        item = dict(slot=i, arm=arm)
        try:
            with (case / "log").open("x") as log:
                subprocess.run(  # noqa: S603
                    [node, str(script), str(case), image, REVISION, identity, "clean"],
                    stdout=log,
                    stderr=log,
                    check=True,
                    timeout=90,
                    env={
                        **os.environ,
                        "N11_DELAY_ARM": arm,
                        "N11_FIXED_MS": str(VARIABLE_DELAY_MS),
                        "N11_AMP_MS": str(VARIABLE_AMPLITUDE_MS),
                    },
                )
            doses = phase_doses(case, arm)
            _, response = analyze(case, "clean", identity, policy)
            observation = response.model_dump(mode="json", by_alias=True)
            target = observation["observation"]
            fps = [
                target[k]["effectiveSettings"]["targetFps"]
                for k in ("degradedWindow", "reliefWindow")
            ]
            if fps != [30, 24]:
                raise ValueError("FPS change was not verified")
            base, probe, restored = (doses[p] for p in PHASES)
            loss_summary = observation["features"]
            item.update(
                phases=doses,
                relay_drops=0,
                baseline_rtt_ms=loss_summary["transport.round_trip_time_ms"]["degraded"][
                    "primaryValue"
                ],
                baseline_jitter_ms=loss_summary["transport.jitter_ms"]["degraded"]["primaryValue"],
                video_reduction_percent=100
                * (1 - probe["video_kbps"] / median([base["video_kbps"], restored["video_kbps"]])),
                delay_reduction_ms=median(
                    [base["relay_mean_delay_ms"], restored["relay_mean_delay_ms"]]
                )
                - probe["relay_mean_delay_ms"],
            )
        except Exception as exc:
            item["error"] = str(exc) or type(exc).__name__
        save(case / "fps_result.json", item)
        results.append(item)
        print(item, flush=True)
    pairs = []
    for one, two in zip(results[::2], results[1::2], strict=True):
        comparable = all(
            isinstance(row.get(key), (int, float))
            for row in (one, two)
            for key in ("baseline_rtt_ms", "baseline_jitter_ms")
        )
        pairs.append(
            dict(
                slots=[one["slot"], two["slot"]],
                matched=(
                    comparable
                    and abs(one["baseline_rtt_ms"] - two["baseline_rtt_ms"]) <= 8
                    and abs(one["baseline_jitter_ms"] - two["baseline_jitter_ms"]) <= 4
                ),
            )
        )
    save(root / "report.json", dict(results=results, pairs=pairs))
    return int(any("error" in row for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
