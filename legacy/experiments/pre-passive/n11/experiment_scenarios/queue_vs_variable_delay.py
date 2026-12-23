"""Pixelated passive-only follow-up; match browser RTT before comparing jitter."""

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from statistics import median

from experiments.n11.experiment_scenarios.queue_vs_fixed_delay import DOCKER
from experiments.n11.producer_copy import patch
from experiments.n11.queue_only import verify_phase
from experiments.n11.queue_only.stage import stage
from experiments.n11.queue_only.telemetry import save

RELAY = Path(__file__).with_suffix(".cjs")


def main():
    os.umask(0o077)
    if (
        Path.cwd() != Path(__file__).resolve().parents[3]
        or Path("local").is_symlink()
        or Path("local/evidence").is_symlink()
    ):
        raise ValueError("expected private local evidence directory")
    root = Path("local/evidence").resolve() / ("queue-variable-path-" + uuid.uuid4().hex[:10])
    root.mkdir(parents=True)
    print(root, flush=True)
    shutil.copyfile(__file__, root / "passive_runner.py")
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is required")
    image = subprocess.check_output(  # noqa: S603
        [DOCKER, "image", "inspect", "b95f6599b115", "--format", "{{.Id}}"], text=True
    ).strip()
    script = stage(root / "producer")
    research = script.parent
    shutil.copyfile(RELAY, research / "relay.cjs")
    shutil.copyfile(RELAY, root / "relay.cjs")
    save(
        root / "design.json",
        dict(
            queue_cycle_ms=100,
            queue_blocked_ms=30,
            queue_base_forward_delay_ms=50,
            reverse_delay_ms=0,
            pair_rtt_tolerance_ms=8,
            probe=False,
        ),
    )
    patch(
        research / "bridge.mjs",
        "capacity:options.capacity});",
        "capacity:options.capacity,arm:process.env.N11_DELAY_ARM,delay:Number(process.env.N11_FIXED_MS),amp:Number(process.env.N11_AMP_MS)});",
    )
    patch(research / "bridge.mjs", "phase === 'recovery'", "phase === 'passive'")
    host = research.parent / "n10/browser/nativeBrowserAcceptance.mjs"
    patch(
        host,
        "rawObservation = await first.evaluate(() => globalThis.collectRawObservation());",
        "await checkpoint('passive','start');"
        "rawObservation = await first.evaluate(() => globalThis.collectRawObservation());"
        "await checkpoint('passive','end');",
    )
    (research / "passiveCapture.mjs").write_text("""
import {writeFileSync} from 'node:fs';
import {runNativeBrowserAcceptance} from '../n10/browser/nativeBrowserAcceptance.mjs';
const [,,dir,image]=process.argv;
try {
 const result=await runNativeBrowserAcceptance(image,'n11-raw-observation',
  {capacity:512,log:dir+'/queue.jsonl'});
 writeFileSync(dir+'/capture.json',JSON.stringify(result,null,2),{flag:'wx'});
} catch(e) {
 if(e.acquisition)writeFileSync(dir+'/failed-capture.json',JSON.stringify(e.acquisition),{flag:'wx'});
 console.error(e.message.split('\\n')[0]);process.exitCode=1;
}
""")
    results = []
    amplitude = 16

    def capture(arm, role, fixed=0):
        i = len(results)
        case = root / f"{i:02}-{arm}-{role}"
        case.mkdir()
        try:
            with (case / "log").open("x") as log:
                subprocess.run(  # noqa: S603
                    [node, str(research / "passiveCapture.mjs"), str(case), image],
                    check=True,
                    timeout=90,
                    stdout=log,
                    stderr=log,
                    env={
                        **os.environ,
                        "N11_DELAY_ARM": arm,
                        "N11_FIXED_MS": str(fixed),
                        "N11_AMP_MS": str(amplitude),
                    },
                )
            d = json.loads((case / "capture.json").read_text())
            if d["status"] != "passed" or d["raw_observation"]["failure"] is not None:
                raise ValueError("passive capture failed")
            if not any(
                e["kind"] == "n11_raw_complete" and e["action_journal_created"] is False
                for e in d["events"]
            ) or any(e["kind"].startswith("n11_pair_") for e in d["events"]):
                raise ValueError("not a passive-only capture")
            endpoint, a, b = [
                json.loads(x) for x in (case / "queue.jsonl").read_text().splitlines()
            ]
            if (a["phase"], a["edge"], b["phase"], b["edge"]) != (
                "passive",
                "start",
                "passive",
                "end",
            ):
                raise ValueError("missing passive checkpoints")
            if a["mode"] != arm or b["mode"] != arm or a["drops"] or b["drops"]:
                raise ValueError("unexpected arm or packet drops")
            if verify_phase("clean", endpoint["port"], a, b):
                raise ValueError("unexpected packet drops")
            if arm == "queue" and b["heldVideo"] <= a["heldVideo"]:
                raise ValueError("no observed queue wait")
            samples = d["raw_observation"]["browser_samples"]
            rtt = [
                s["roundTripTimeMs"]
                for s in samples
                if isinstance(s.get("roundTripTimeMs"), (float, int))
            ]
            jitter = [s["jitterMs"] for s in samples if isinstance(s.get("jitterMs"), (float, int))]
            if len(rtt) < 6 or len(jitter) < 6:
                raise ValueError("not enough browser RTT or jitter samples")
            item = dict(
                slot=i,
                arm=arm,
                role=role,
                fixed_delay_ms=fixed,
                rtt_ms=median(rtt),
                jitter_ms=median(jitter),
                rtt_samples=rtt,
                jitter_samples=jitter,
                relay_drops=0,
                probe=False,
            )
            f = {}
            for k in (
                "jitterBufferDelayMeanMs",
                "bitrateKbps",
                "availableIncomingBitrateKbps",
                "decodeTimeMeanMs",
                "fps",
            ):
                xs = [x[k] for x in samples if isinstance(x.get(k), (int, float))]
                if len(xs) >= 6:
                    f[k] = median(xs)
            for k in ("packetsLostTotal", "freezeCount", "framesDropped"):
                if isinstance(samples[0].get(k), (int, float)) and isinstance(
                    samples[-1].get(k), (int, float)
                ):
                    f[k] = samples[-1][k] - samples[0][k]
            f["rttSpreadMs"] = max(rtt) - min(rtt)
            f["jitterSpreadMs"] = max(jitter) - min(jitter)
            item.update(variation_amplitude_ms=amplitude if arm == "variable" else 0, passive=f)

        except Exception as exc:
            item = dict(
                slot=i,
                arm=arm,
                role=role,
                fixed_delay_ms=fixed,
                error=str(exc) or type(exc).__name__,
            )
        save(case / "result.json", item)
        results.append(item)
        print(item, flush=True)
        return item

    def report(**kwargs):
        save(root / "report.json", dict(results=results, **kwargs))

    q = [capture("queue", "calibration") for _ in range(2)]
    if any("error" in x for x in q):
        report(status="queue calibration failed")
        return 1
    target = median(x["rtt_ms"] for x in q)
    jt = median(x["jitter_ms"] for x in q)
    center = max(35, min(100, round(target - 4)))
    for _ in range(4):
        v = capture("variable", "calibration", center)
        if "error" in v:
            report(status="variable calibration failed")
            return 1
        if abs(v["rtt_ms"] - target) <= 7 and abs(v["jitter_ms"] - jt) <= 3:
            break
        center = max(35, min(100, round(center + target - v["rtt_ms"])))
        amplitude = max(5, min(26, round(amplitude + 2 * (jt - v["jitter_ms"]))))
    else:
        report(
            status="could not jointly match calibration", target_rtt_ms=target, target_jitter_ms=jt
        )
        return 1
    qkeys = set.intersection(*(set(x["passive"]) for x in q))
    qref = {k: median(x["passive"][k] for x in q) for k in qkeys}
    vref = v["passive"]
    save(
        root / "frozen_plan.json",
        dict(
            target_rtt_ms=target,
            target_jitter_ms=jt,
            center_ms=center,
            amplitude_ms=amplitude,
            period_ms=175,
            rtt_tolerance_ms=8,
            jitter_tolerance_ms=4,
            queue_reference=qref,
            variable_reference=vref,
            arms=["variable", "queue", "queue", "variable"] * 3,
        ),
    )
    test = [
        capture(a, "heldout", center if a == "variable" else 0)
        for a in ("variable", "queue", "queue", "variable") * 3
    ]

    def guess(row):
        x = row.get("passive", {})
        keys = sorted(x.keys() & qref.keys() & vref.keys())
        if not keys:
            return None
        d = [
            sum((x[k] - r[k]) ** 2 / max(abs(qref[k]), abs(vref[k]), 1) ** 2 for k in keys)
            for r in (qref, vref)
        ]
        return ("queue" if d[0] < d[1] else "variable") if d[0] != d[1] else None

    def spread_guess(row):
        spread = row.get("passive", {}).get("jitterSpreadMs")
        if spread is None:
            return None
        qd = abs(spread - qref["jitterSpreadMs"])
        vd = abs(spread - vref["jitterSpreadMs"])
        return ("queue" if qd < vd else "variable") if qd != vd else None

    pairs = []
    for one, two in zip(test[::2], test[1::2], strict=True):
        matched = (
            all("rtt_ms" in x for x in (one, two))
            and abs(one["rtt_ms"] - two["rtt_ms"]) <= 8
            and abs(one["jitter_ms"] - two["jitter_ms"]) <= 4
        )
        guesses = [guess(x) for x in (one, two)]
        pairs.append(
            dict(
                slots=[one["slot"], two["slot"]],
                matched=matched,
                other_passive_guesses=guesses,
                jitter_spread_guesses=[spread_guess(one), spread_guess(two)],
                correct=sum(g == x["arm"] for g, x in zip(guesses, (one, two), strict=True))
                if matched
                else None,
            )
        )
    report(status="complete", pairs=pairs)
    print(pairs, flush=True)
    return int(not any(x["matched"] for x in pairs))


if __name__ == "__main__":
    raise SystemExit(main())
