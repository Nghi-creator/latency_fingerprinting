"""Owned local bitrate-pulse feasibility test at unchanged frame rate."""

import argparse
import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from statistics import median

from experiments.n11.experiment_scenarios.queue_vs_variable_delay import RELAY
from experiments.n11.experiment_scenarios.queue_vs_variable_delay_fps import (
    ARMS,
    DOCKER,
    VARIABLE_AMPLITUDE_MS,
    VARIABLE_DELAY_MS,
    phase_doses,
)
from experiments.n11.producer_copy import patch
from experiments.n11.queue_only.stage import stage
from experiments.n11.queue_only.telemetry import PHASES, save

BITRATES = (1500, 750, 1500)
WORKER_CONTROL = """
        # The marker directory belongs to this disposable acceptance container.
        tested_bitrate = (1500000 if os.path.isfile("/acceptance/n11-prime-recovery.json")
                          else 750000 if os.path.isfile("/acceptance/n11-prime-relief.json")
                          else None)
        if tested_bitrate is not None:
            encoder = self.pipeline.get_by_name("video_encoder")
            if encoder.get_property("target-bitrate") != tested_bitrate:
                encoder.set_property("target-bitrate", tested_bitrate)
"""
HOST_CAPTURE = """
            await first.waitForFunction(async () => {
                try {return Boolean(await window.queueStats());} catch {return false;}
            }, undefined, {timeout:2500});
            const phaseData = {};
            for (const [phase, rate] of [['degraded',1500],['relief',750],['recovery',1500]]) {
                if (phase !== 'degraded') {
                    await publishCompletionMarker(directory, 'n11-prime-'+phase+'.json');
                }
                await first.evaluate(rate => globalThis.confirmBitrate(rate), rate);
                await checkpoint(phase, 'start');
                const raw = await first.evaluate(
                    rate => globalThis.collectRawObservation(rate), rate);
                await checkpoint(phase, 'end');
                if (raw.failure) throw Error(phase + ': ' + raw.failure);
                phaseData[phase] = raw;
            }
            rawObservation = {
                failure:null,
                browser_samples:Object.values(phaseData).flatMap(p=>p.browser_samples),
                bitrate_phases:phaseData,
            };
"""
BROWSER_CONFIRM = """
window.confirmBitrate=async(rate)=>{
 const deadline=Date.now()+1400;
 while(Date.now()<deadline){
  const res=await fetch('/n11-raw-observation',{
   signal:AbortSignal.timeout(750),headers:{Authorization:'Bearer '+${'RAW_TOKEN'}}});
  const body=await res.json();
  if(res.ok && body.encoder?.targetBitrateKbps===rate && body.encoder?.targetFps===30)
   return;
  await new Promise(r=>setTimeout(r,50));
 }
 throw Error('encoder did not confirm the bitrate at unchanged FPS');
};
"""
CAPTURE = """
import {writeFileSync} from 'node:fs';
import {runNativeBrowserAcceptance} from '../n10/browser/nativeBrowserAcceptance.mjs';
const [,,dir,image]=process.argv;
try {
 const out=await runNativeBrowserAcceptance(image,'n11-raw-observation',
  {capacity:512,log:dir+'/queue.jsonl'});
 writeFileSync(dir+'/capture.json',JSON.stringify(out,null,2),{flag:'wx'});
} catch(e) {
 if(e.acquisition)
  writeFileSync(dir+'/failed-capture.json',JSON.stringify(e.acquisition),{flag:'wx'});
 console.error(e.message.split('\\n')[0]);process.exitCode=1;
}
"""


def prepare(root, bottleneck_kbps=None):
    script = stage(root)
    research = script.parent
    relay = RELAY.read_text()
    if bottleneck_kbps is not None:
        begin = relay.index("function enqueue(x){")
        end = relay.index("back.on('message',b=>{", begin)
        relay = (
            relay[:begin]
            + f"""function enqueue(x){{
 const start=Math.max(x.t,lastDue);
 const service=x.b.length*8/{bottleneck_kbps};
 lastDue=start+service;
 if(lastDue-x.t>950)throw Error('owned FIFO exceeds 950 ms safety bound');
 if(x.v && start-x.t>1)heldVideo++;
 setTimeout(()=>deliver(x),Math.max(0,Math.ceil(lastDue+50-performance.now())));
}}
"""
            + relay[end:]
        )
    relay = relay.replace(
        " sampleMs:performance.now()",
        " sampleMs:performance.now(),queuedServiceMs:Math.max(0,lastDue-performance.now())",
    )
    (research / "relay.cjs").write_text(relay)
    patch(
        research / "bridge.mjs",
        "capacity:options.capacity});",
        "capacity:options.capacity,arm:process.env.N11_DELAY_ARM,"
        "delay:Number(process.env.N11_FIXED_MS),amp:Number(process.env.N11_AMP_MS)});",
    )
    if bottleneck_kbps is not None:
        patch(
            research / "bridge.mjs",
            "    const stats = await first.evaluate(() => window.queueStats());",
            "    await first.waitForFunction(async () => {"
            "try {return Boolean(await window.queueStats());} catch {return false;}"
            "}, undefined, {timeout:600});"
            "const stats = await first.evaluate(() => window.queueStats());",
        )
    host = research.parent / "n10/browser/nativeBrowserAcceptance.mjs"
    patch(
        host,
        "rawObservation = await first.evaluate(() => globalThis.collectRawObservation());",
        HOST_CAPTURE.strip(),
    )
    patch(
        host,
        "rawObservation.browser_samples.length === 8",
        "rawObservation.browser_samples.length === 9",
    )
    patch(
        host.parent / "nativeBrowserPage.mjs",
        'rawObservationPageScript().replace("RAW_TOKEN", JSON.stringify(token))',
        'rawObservationPageScript().replaceAll("RAW_TOKEN", JSON.stringify(token))',
    )
    worker = root / "engine/runtime/research/live_probe_control/peers/peer_worker.py"
    patch(worker, "    def poll(self):\n", "    def poll(self):\n" + WORKER_CONTROL)
    page = research / "browser/rawObservationPage.mjs"
    patch(page, "let rawRunning=false;", BROWSER_CONFIRM.strip())
    patch(
        page,
        "window.collectRawObservation=async()=>{",
        "window.collectRawObservation=async(rate)=>{",
    )
    patch(page, " if(rawRunning)throw Error('raw collection is single use');rawRunning=true;\n", "")
    patch(
        page,
        " } catch {failure='raw_collection_failed';}",
        " } catch (error) {failure='raw_collection_failed:'+String(error.message);}",
    )
    patch(page, "i<8", "i<3")
    patch(page, "if(i<7)", "if(i<2)")
    patch(
        page,
        "  if(response.ok&&body.sampleSequence!==sequence)",
        "   if(!response.ok||body.encoder?.targetBitrateKbps!==rate||body.encoder?.targetFps!==30)"
        "throw Error('encoder setting changed in phase');"
        "if(body.sampleSequence!==sequence)",
    )
    target = research / "bitrateCapture.mjs"
    target.write_text(CAPTURE)
    return target


def summarize(case, arm):
    capture = json.loads((case / "capture.json").read_text())
    if capture["status"] != "passed":
        raise ValueError("container or browser did not complete normally")
    phases = capture["raw_observation"]["bitrate_phases"]
    doses = phase_doses(case, arm)
    for name, rate in zip(PHASES, BITRATES, strict=True):
        phase = phases[name]
        encoders = [row["encoder"] for row in phase["engine_snapshots"]]
        if (
            not encoders
            or phase["failure"]
            or any(e["targetBitrateKbps"] != rate or e["targetFps"] != 30 for e in encoders)
        ):
            raise ValueError("bitrate/FPS settings or restoration not verified")
        doses[name]["confirmed_bitrate_kbps"] = rate
        doses[name]["confirmed_fps"] = 30
        for field in ("roundTripTimeMs", "jitterMs"):
            values = [
                r[field] for r in phase["browser_samples"] if type(r.get(field)) in (int, float)
            ]
            doses[name][field] = median(values) if values else None
    logged = [json.loads(line) for line in (case / "queue.jsonl").read_text().splitlines()][1:]
    for start, end in zip(logged[::2], logged[1::2], strict=True):
        phase = doses[start["phase"]]
        phase["backlog_start_ms"] = start["queuedServiceMs"]
        phase["backlog_end_ms"] = end["queuedServiceMs"]
    base, probe, restored = (doses[p] for p in PHASES)
    return dict(
        phases=doses,
        relay_drops=0,
        video_reduction_percent=100
        * (1 - probe["video_kbps"] / median([base["video_kbps"], restored["video_kbps"]])),
        delay_reduction_ms=median([base["relay_mean_delay_ms"], restored["relay_mean_delay_ms"]])
        - probe["relay_mean_delay_ms"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bottleneck-kbps", type=int, help="constant forward FIFO capacity")
    args = parser.parse_args()
    capacity = args.bottleneck_kbps
    if capacity is not None and not 900 <= capacity <= 1800:
        parser.error("--bottleneck-kbps must be within 900–1800")
    os.umask(0o077)
    if (
        Path.cwd() != Path(__file__).resolve().parents[3]
        or Path("local").is_symlink()
        or Path("local/evidence").is_symlink()
    ):
        raise ValueError("run from the repository root with private local evidence")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required")
    root = Path("local/evidence").resolve() / ("queue-variable-bitrate-" + uuid.uuid4().hex[:10])
    root.mkdir(parents=True)
    print(root, flush=True)
    shutil.copyfile(__file__, root / "bitrate_runner.py")
    shutil.copyfile(RELAY, root / "relay.cjs")
    image = subprocess.check_output(  # noqa: S603
        [DOCKER, "image", "inspect", "b95f6599b115", "--format", "{{.Id}}"], text=True
    ).strip()
    script = prepare(root / "producer", capacity)
    shutil.copyfile(script.parent / "relay.cjs", root / "relay.cjs")
    save(
        root / "plan.json",
        dict(
            arms=ARMS,
            bottleneck_kbps=capacity,
            bitrate_kbps=BITRATES,
            fps=30,
            min_video_reduction_percent=10,
            queue_reduction_of_interest_ms=3,
            browser_rtt_tolerance_ms=8,
            browser_jitter_tolerance_ms=4,
        ),
    )
    results = []
    for i, arm in enumerate(ARMS):
        case = root / f"{i}-{arm}"
        case.mkdir()
        item = dict(slot=i, arm=arm)
        try:
            with (case / "log").open("x") as log:
                subprocess.run(  # noqa: S603
                    [node, str(script), str(case), image],
                    stdout=log,
                    stderr=log,
                    check=True,
                    timeout=75,
                    env={
                        **os.environ,
                        "N11_DELAY_ARM": arm,
                        "N11_FIXED_MS": str(VARIABLE_DELAY_MS),
                        "N11_AMP_MS": str(VARIABLE_AMPLITUDE_MS),
                    },
                )
            item.update(summarize(case, arm))
        except Exception as exc:
            item["error"] = str(exc) or type(exc).__name__
        results.append(item)
        save(case / "result.json", item)
        print(item, flush=True)
    matched_pairs = []
    for one, two in zip(results[::2], results[1::2], strict=True):
        b1 = one.get("phases", {}).get("degraded", {})
        b2 = two.get("phases", {}).get("degraded", {})
        matched = all(
            b1.get(k) is not None and b2.get(k) is not None and abs(b1[k] - b2[k]) <= tolerance
            for k, tolerance in (("roundTripTimeMs", 8), ("jitterMs", 4))
        )
        matched_pairs.append(dict(slots=[one["slot"], two["slot"]], matched=matched))
    save(root / "report.json", dict(results=results, pairs=matched_pairs))
    return int(any("error" in row for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
