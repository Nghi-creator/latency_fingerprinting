"""Owned local bitrate-pulse feasibility test at unchanged frame rate."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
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
from experiments.n11.producer_copy import PRODUCER, patch
from experiments.n11.queue_only.stage import stage
from experiments.n11.queue_only.telemetry import PHASES, save

BITRATES = (1500, 750, 1500)
SHAM_BITRATES = (1500, 1500, 1500)
CONTROL_ORDER = (False, True, True, False, False, True)
WORKER_CONTROL = """
        # Disposable local fixture only. A lost controller cannot leave the cut latched.
        recovery = os.path.isfile("/acceptance/n11-prime-recovery.json")
        relief = os.path.isfile("/acceptance/n11-prime-relief.json")
        if relief or recovery:
            encoder = self.pipeline.get_by_name("video_encoder")
            now = time.monotonic()
            lease = getattr(self, "_n11_bitrate_lease", None)
            if lease is None and relief and not recovery:
                lease = (encoder.get_property("target-bitrate"), now + 4.0)
                self._n11_bitrate_lease = lease
            if lease is not None:
                previous, until = lease
                target = previous if recovery or now >= until else 750000
                if encoder.get_property("target-bitrate") != target:
                    encoder.set_property("target-bitrate", target)
        # Keep an independent, bounded receipt in the disposable container.
        current = self.pipeline.get_by_name("video_encoder").get_property("target-bitrate")
        state = (relief, recovery, current)
        if state != getattr(self, "_n11_last_bitrate_receipt", None):
            self._n11_last_bitrate_receipt = state
            count = getattr(self, "_n11_bitrate_receipts", 0)
            if count < 16:
                self._n11_bitrate_receipts = count + 1
                try:
                    with open("/tmp/n11-bitrate-worker-trace.tsv", "a") as receipt:
                        print(time.monotonic_ns(), int(relief), int(recovery), current,
                              sep=chr(9), file=receipt)
                except OSError:
                    pass
"""
# Only the explicitly selected local replay fixture gets this bounded RTP header trace.
SENDER_FRAME_TRACE = """
        trace_count = 0
        def record_rtp_frame(pad, info):
            nonlocal trace_count
            if trace_count >= 600:
                return Gst.PadProbeReturn.OK
            try:
                if info.type & Gst.PadProbeType.BUFFER_LIST:
                    packet_list = info.get_buffer_list()
                    packets = (packet_list.get(i) for i in range(packet_list.length()))
                else:
                    packets = (info.get_buffer(),)
                for packet in packets:
                    if packet is None or packet.get_size() < 12:
                        continue
                    header = packet.extract_dup(0, 12)
                    if (header[0] >> 6) != 2 or not (header[1] & 128):
                        continue
                    with open("/tmp/n11-sender-frame-trace.tsv", "a") as receipt:
                        print(int.from_bytes(header[4:8], "big"), time.monotonic_ns(),
                              sep=chr(9), file=receipt)
                    trace_count += 1
                    if trace_count >= 600:
                        break
            except (OSError, AttributeError, TypeError):
                pass
            return Gst.PadProbeReturn.OK
        sender_pad = self.pipeline.get_by_name("post_encoder_queue").get_static_pad("src")
        sender_pad.add_probe(
            Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST, record_rtp_frame
        )
"""
HOST_CAPTURE = """
            await first.waitForFunction(async () => {
                try {return Boolean(await window.queueStats());} catch {return false;}
            }, undefined, {timeout:2500});
            const phaseData = {};
            const sham = process.env.N11_BITRATE_SHAM === '1';
            const pulseKbps = Number(process.env.N11_PULSE_KBPS || 750);
            if (process.env.N11_MATCHED_CONTROL === '1')
                await new Promise(resolve => setTimeout(resolve, 1500));
            if (process.env.N11_PRIME_QUEUE === '1') await checkpoint.prime();
            await first.evaluate(() => {
                    const video = document.querySelector('video');
                    const timing = [];
                    let handle;
                    const valid = x => Number.isFinite(x) && x >= 0 && x < 5000;
                    function sample(now, meta) {
                        const wire = meta.receiveTime - meta.captureTime;
                        const display = meta.expectedDisplayTime - meta.captureTime;
                        timing.push({
                            atMs: now,
                            rtpTimestamp: Number.isFinite(meta.rtpTimestamp)
                                ? meta.rtpTimestamp : null,
                            receiveTimeMs: Number.isFinite(meta.receiveTime)
                                ? meta.receiveTime : null,
                            displayTimeMs: Number.isFinite(meta.expectedDisplayTime)
                                ? meta.expectedDisplayTime : null,
                            hasCaptureTime: Number.isFinite(meta.captureTime),
                            hasReceiveTime: Number.isFinite(meta.receiveTime),
                            hasRtpTimestamp: Number.isFinite(meta.rtpTimestamp),
                            captureToReceiveMs: valid(wire) ? wire : null,
                            captureToDisplayMs: valid(display) ? display : null,
                        });
                        if (timing.length > 450) timing.shift();
                        handle = video.requestVideoFrameCallback(sample);
                    }
                    if (video?.requestVideoFrameCallback)
                        handle = video.requestVideoFrameCallback(sample);
                    window.n11VideoTiming = {
                        between: (start, end) => timing.filter(
                            row => row.atMs >= start && row.atMs <= end),
                        stop: () => {
                            if (handle !== undefined) video.cancelVideoFrameCallback(handle);
                            delete window.n11VideoTiming;
                        },
                    };
            });
            let pulseRequested = false;
            let restorePublished = false;
            let restoreConfirmed = false;
            const restore = async () => {
                if (!restorePublished) {
                    await publishCompletionMarker(directory, 'n11-prime-recovery.json');
                    restorePublished = true;
                    events.push({kind:'n11_bitrate_restore_requested'});
                }
                await first.evaluate(() => globalThis.confirmBitrate(1500));
                restoreConfirmed = true;
                events.push({kind:'n11_bitrate_restore_confirmed'});
            };
            try {
              for (const [phase, rate] of [
                ['degraded',1500],['relief',sham ? 1500 : pulseKbps],['recovery',1500]]) {
                const gate = phase === 'relief' && checkpoint.waitBacklog
                    ? await checkpoint.waitBacklog() : null;
                const pre = phase === 'relief' ? await first.evaluate(() => {
                    const now = performance.now();
                    return window.n11VideoTiming.between(now-650, now);
                }) : null;
                const offeredBefore = phase === 'relief' && checkpoint.offeredRate
                    ? await checkpoint.offeredRate() : null;
                if (!sham && phase === 'relief') {
                    pulseRequested = true;
                    await publishCompletionMarker(directory, 'n11-prime-relief.json');
                    events.push({kind:'n11_bitrate_cut_requested'});
                }
                if (pulseRequested && phase === 'recovery') await restore();
                else await first.evaluate(rate => globalThis.confirmBitrate(rate), rate);
                if (pulseRequested && phase === 'relief')
                    events.push({kind:'n11_bitrate_cut_confirmed'});
                await checkpoint(phase, 'start');
                const interval = phase === 'degraded' && process.env.N11_SHORT_BASELINE === '1'
                    ? 300 : undefined;
                const raw = await first.evaluate(async ({rate,interval}) => {
                    const start = performance.now();
                    const result = await globalThis.collectRawObservation(rate,interval);
                    return {...result, video_frame_timing:
                        window.n11VideoTiming.between(start, performance.now())};
                }, {rate,interval});
                await checkpoint(phase, 'end');
                if (raw.failure) throw Error(phase + ': ' + raw.failure);
                phaseData[phase] = {...raw, gate_backlog_ms:gate, pre_marker_frame_timing:pre,
                    pre_marker_offered_kbps:offeredBefore};
              }
            } finally {
              if (pulseRequested && !restoreConfirmed)
                  await restore().catch(() => events.push({kind:'n11_bitrate_restore_unverified'}));
              // Read the worker receipt only after rollback, before the owned container exits.
              if (options.log) {
                  try {
                      const receipt = command(
                          ["exec",name,"cat","/tmp/n11-bitrate-worker-trace.tsv"]);
                      await fs.writeFile(options.log+".encoder.tsv", receipt.slice(0,4096),
                          {mode:0o600,flag:"wx"});
                  } catch { /* A missing receipt is not proof the encoder stayed unchanged. */ }
                  if (process.env.N11_TRACE_SENDER_FRAMES === "1") {
                      try {
                          const sender = command(
                              ["exec",name,"cat","/tmp/n11-sender-frame-trace.tsv"]);
                          await fs.writeFile(options.log+".sender.tsv", sender.slice(0,32768),
                              {mode:0o600,flag:"wx"});
                      } catch { /* Missing endpoint evidence must not imply a result. */ }
                  }
              }
              await first.evaluate(() => window.n11VideoTiming?.stop()).catch(() => {});
            }
            rawObservation = {
                failure:null,
                browser_samples:Object.values(phaseData).flatMap(p=>p.browser_samples),
                bitrate_phases:phaseData,
            };
"""
BROWSER_CONFIRM = """
window.confirmBitrate=async(rate, single=false)=>{
 const deadline=Date.now()+1400;
 const observed=[];
 while(Date.now()<deadline){
  const res=await fetch('/n11-raw-observation/encoder',{
   signal:AbortSignal.timeout(750),headers:{Authorization:'Bearer '+${'RAW_TOKEN'}}});
  const body=await res.json();
  if(res.ok && body.encoder?.targetBitrateKbps===rate && body.encoder?.targetFps===30)
   return body.encoder;
  const sample=[res.status,body.encoder?.targetBitrateKbps??null,body.encoder?.targetFps??null];
  if(observed.length<8 && !observed.some(row=>JSON.stringify(row)===JSON.stringify(sample)))
   observed.push(sample);
  if(single)break;
  await new Promise(r=>setTimeout(r,50));
 }
 throw Error('encoder did not confirm the bitrate at unchanged FPS; expected '+rate+
  ' kb/s observed [status, bitrate, FPS] '+JSON.stringify(observed));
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
 const message=e instanceof Error ? e.message : String(e);
 const newline=message.indexOf('\\n');
 const heading=(newline===-1 ? message : message.slice(0,newline)).slice(0,1024);
 // The acceptance host puts its bounded native output tail after the heading.
 // Keep it beside the failed attempt, not in the concise report or Git.
 if(newline!==-1){
  const tail=Buffer.from(message.slice(newline+1),'utf8').subarray(-32768);
  writeFileSync(dir+'/failure-detail.log',tail,{flag:'wx',mode:0o600});
 }
 console.error(heading);process.exitCode=1;
}
"""


def prepare(
    root,
    bottleneck_kbps=None,
    *,
    queue_controls=False,
    matched_causes=False,
    prime_queue=False,
    fixed_scene=False,
    pulse_kbps=750,
    prime_kbps=1050,
    keyframe_frames=12,
    variable_period_ms=350,
    marker_dose=False,
    replay_clip=None,
    replay_marker_frame=30,
    trace_sender_frames=False,
    startup_seconds=10,
):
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
    if queue_controls or matched_causes:
        # Keep the browser's control messages out of the video queue in both arms.
        relay = relay.replace(
            " if(mode==='queue')enqueue(x);",
            " if(mode==='queue'){if(v)enqueue(x);else setTimeout(()=>deliver(x),50);}",
        )
    if prime_queue:
        relay = (
            relay.replace(
                "let lastDue=0;",
                f"let lastDue=0, linkKbps={bottleneck_kbps};",
            )
            .replace(
                f"x.b.length*8/{bottleneck_kbps}",
                "x.b.length*8/linkKbps",
            )
            .replace(
                " if(video!==c.video)",
                f" if(c.prime)linkKbps={prime_kbps}; if(c.nominal)linkKbps={bottleneck_kbps};"
                " if(video!==c.video)",
            )
        )
    if matched_causes:
        # Preset video travel varies with time, not with the offered rate.
        # The CLI bounds the waveform slope so packet order is preserved.
        relay = relay.replace(
            "Math.max(1,Math.ceil(delay+amp*Math.sin(2*Math.PI*(x.t-epoch)/175)))",
            f"v ? Math.ceil(delay+amp*Math.sin(2*Math.PI*(x.t-epoch)/{variable_period_ms})) : 50",
        )
    relay = relay.replace(
        " sampleMs:performance.now()",
        " sampleMs:performance.now(),queuedServiceMs:Math.max(0,lastDue-performance.now())",
    )
    if marker_dose:
        relay = (
            relay.replace(
                "let offeredBytes=0;",
                """let offeredBytes=0;
const byteHistory=[{at:performance.now(),total:0}];
function offeredRate(){
 const now=performance.now(), cutoff=now-650;
 while(byteHistory.length>1 && byteHistory[1].at<=cutoff)byteHistory.shift();
 if(byteHistory[0].at>cutoff)return null;
 return 8*(offeredBytes-byteHistory[0].total)/650;
}""",
            )
            .replace(
                "offeredBytes+=b.length;",
                "offeredBytes+=b.length;byteHistory.push({at:performance.now(),total:offeredBytes});",
            )
            .replace(
                "sampleMs:performance.now()",
                "offered650Kbps:offeredRate(),sampleMs:performance.now()",
            )
        )
    (research / "relay.cjs").write_text(relay)
    patch(
        research / "bridge.mjs",
        "capacity:options.capacity});",
        "capacity:options.capacity,arm:process.env.N11_DELAY_ARM,"
        "delay:Number(process.env.N11_FIXED_MS),amp:Number(process.env.N11_AMP_MS)});",
    )
    if queue_controls or matched_causes:
        bridge = research / "bridge.mjs"
        patch(
            bridge,
            "  return async (phase, edge) => {",
            "  let currentVideo;\n  const check = async (phase, edge) => {",
        )
        patch(
            bridge,
            "    log({phase, edge, ...stats, ...row});",
            "    currentVideo=stats.ssrc;\n    log({phase, edge, ...stats, ...row});",
        )
        patch(
            bridge,
            "  };\n}\n",
            """  };
  check.waitBacklog=async()=>{
    if(process.env.N11_DELAY_ARM!=='queue')return null;
    const deadline=performance.now()+1600;
    while(performance.now()<deadline){
      const sample=await ask({video:currentVideo,capacity:options.capacity});
      if(sample.drops!==0)throw Error('relay dropped packets');
      if(sample.queuedServiceMs>=60 && sample.queuedServiceMs<=280)
        return sample.queuedServiceMs;
      await new Promise(r=>setTimeout(r,30));
    }
    throw Error('no qualifying pre-intervention backlog');
  };
  return check;
}
""",
        )
    if marker_dose:
        patch(
            research / "bridge.mjs",
            "  check.waitBacklog=async()=>{",
            """  check.offeredRate=async()=>{
    const row=await ask({video:currentVideo,capacity:options.capacity});
    if(row.drops!==0)throw Error('relay dropped packets before pulse');
    return row.offered650Kbps;
  };
  check.waitBacklog=async()=>{""",
        )
    if prime_queue:
        patch(
            research / "bridge.mjs",
            "  return check;\n}",
            """  check.prime=async()=>{
    const {ssrc}=await readSelectedVideo();
    const arm=process.env.N11_DELAY_ARM;
    const request={video:ssrc,capacity:options.capacity,arm,
      delay:Number(process.env.N11_FIXED_MS),amp:Number(process.env.N11_AMP_MS)};
    await ask({...request,start:true,prime:arm==='queue'});
    if(arm!=='queue'){
      await new Promise(r=>setTimeout(r,650));
      return;
    }
    const deadline=performance.now()+3000;
    while(performance.now()<deadline){
      const row=await ask(request);
      if(row.drops!==0)throw Error('relay dropped packets during priming');
      if(row.queuedServiceMs>=150 && row.queuedServiceMs<=260){
        await ask({...request,nominal:true});
        return;
      }
      await new Promise(r=>setTimeout(r,20));
    }
    throw Error('queue did not reach the priming target');
  };
  return check;
}""",
        )
    if bottleneck_kbps is not None:
        bridge = research / "bridge.mjs"
        patch(
            bridge,
            "  let bound = false;",
            """  const readSelectedVideo=async()=>{
    const deadline=performance.now()+2500;
    let failure;
    while(performance.now()<deadline){
      try{return await first.evaluate(()=>window.queueStats());}
      catch(error){failure=error;}
      await new Promise(r=>setTimeout(r,40));
    }
    throw failure ?? Error('selected queue endpoint did not settle');
  };
  let bound = false;""",
        )
        patch(
            bridge,
            "    const stats = await first.evaluate(() => window.queueStats());",
            "    const stats = await readSelectedVideo();",
        )
    host = research.parent / "n10/browser/nativeBrowserAcceptance.mjs"
    patch(
        host,
        'event.kind === "camera_ready"), 10);',
        f'event.kind === "camera_ready"), {startup_seconds});',
    )
    patch(
        host,
        "rawObservation = await first.evaluate(() => globalThis.collectRawObservation());",
        HOST_CAPTURE.strip(),
    )
    patch(
        host,
        'for (const asset of ["index.html",',
        'for (const asset of ["raw-stats.js","raw-stream.js","raw-artifact.js","index.html",',
    )
    patch(
        host,
        "chromium.launch({ headless:",
        "chromium.launch({ executablePath:process.env.N11_CHROMIUM || undefined, headless:",
    )
    patch(
        host,
        "const docker = process.platform",
        "const docker = process.env.N11_DOCKER || (process.platform",
    )
    patch(host, 'bin/docker" : "docker";', 'bin/docker" : "docker");')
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
    if keyframe_frames != 12:
        patch(worker, "keyframe-max-dist=12", f"keyframe-max-dist={keyframe_frames}")
    control = WORKER_CONTROL.replace("750000", str(pulse_kbps * 1000))
    patch(worker, "    def poll(self):\n", "    def poll(self):\n" + control)
    if trace_sender_frames:
        patch(
            worker,
            "        self.pipeline = Gst.parse_launch(text)\n",
            "        self.pipeline = Gst.parse_launch(text)\n" + SENDER_FRAME_TRACE,
        )
    if replay_clip:
        # A zero RTP origin maps the clip's presentation clock to its 60-frame cycle.
        patch(worker, "rtpvp8pay pt=96", "rtpvp8pay pt=96 timestamp-offset=0")
        replay_relay = research / "relay.cjs"
        patch(replay_relay, "let offeredBytes=0;", "let clipFrame=null; let offeredBytes=0;")
        patch(
            replay_relay,
            "offeredBytes+=b.length;",
            "clipFrame=Math.round(b.readUInt32BE(4)/3000)%60;offeredBytes+=b.length;",
        )
        patch(replay_relay, "reply({offered,sent", "reply({clipFrame,offered,sent")
        bridge = research / "bridge.mjs"
        patch(
            bridge,
            "if(process.env.N11_DELAY_ARM!=='queue')return null;",
            "const queue=process.env.N11_DELAY_ARM==='queue';",
        )
        patch(bridge, "performance.now()+1600", "performance.now()+4200")
        patch(
            bridge,
            "if(sample.queuedServiceMs>=60 && sample.queuedServiceMs<=280)\n"
            "        return sample.queuedServiceMs;",
            f"if(sample.clipFrame==={replay_marker_frame} && (!queue || "
            "(sample.queuedServiceMs>=60 && "
            "sample.queuedServiceMs<=280))){check.replayMarkerFrame=sample.clipFrame;"
            "return queue ? sample.queuedServiceMs : null;}",
        )
        patch(bridge, "setTimeout(r,30)", "setTimeout(r,8)")
        # This individual read-only mount is traversable by the mapped container UID.
        clip = root / "game.i420"
        shutil.copyfile(replay_clip, clip)
        clip.chmod(0o644)
        patch(
            host,
            'args.push("--entrypoint",',
            'args.push("--mount", '
            + json.dumps(f"type=bind,src={clip},dst=/n11-game.i420,readonly")
            + '); args.push("--entrypoint",',
        )
        patch(
            worker,
            '"ximagesrc name=video_capture display-name=:99 use-damage=false show-pointer=false"',
            '"multifilesrc location=/n11-game.i420 loop=true start-index=0 stop-index=0 '
            "! rawvideoparse format=i420 width=640 height=480 framerate=30/1 "
            '! identity sync=true name=video_capture"',
        )
        patch(
            host,
            "gate_backlog_ms:gate,",
            "gate_backlog_ms:gate,replay_marker_frame:phase==='relief'?checkpoint.replayMarkerFrame:null,",
        )
    if fixed_scene:
        patch(
            worker,
            '"ximagesrc name=video_capture display-name=:99 use-damage=false show-pointer=false"',
            '"videotestsrc name=video_capture is-live=true pattern=zone-plate '
            'kx2=20 ky2=20 kt=1 ! video/x-raw,width=640,height=480"',
        )
    # Confirm the control on a fresh encoder read, leaving the passive sampler at 1 Hz.
    raw_route = research / "browser/rawObservationTelemetry.cjs"
    patch(
        raw_route, "createSnapshot, readCounters })", "createSnapshot, readCounters, readEncoder })"
    )
    patch(raw_route, "let snapshot, identities,", "let snapshot, identities, encoderPath,")
    patch(
        raw_route,
        "      snapshot = createSnapshot(",
        "      encoderPath = event.telemetry_path; snapshot = createSnapshot(",
    )
    patch(
        raw_route,
        "    if (req.url !== '/n11-raw-observation') return false;",
        "    const encoderOnly = req.url === '/n11-raw-observation/encoder';"
        " if (!encoderOnly && req.url !== '/n11-raw-observation') return false;",
    )
    patch(
        raw_route,
        "body = snapshot(sessionId);",
        "body = encoderOnly ? {encoder:readEncoder(encoderPath,sessionId)} : snapshot(sessionId);",
    )
    native_relay = host.parent / "nativeBrowserRelay.cjs"
    patch(
        native_relay,
        "camera, createSnapshot:createResearchTelemetrySnapshot, "
        "readCounters:readLinuxProcessCounters",
        "camera, createSnapshot:createResearchTelemetrySnapshot, "
        "readCounters:readLinuxProcessCounters,"
        " readEncoder:require('../../../../dist/src/telemetry/encoderTelemetryState.js')"
        ".readEncoderTelemetryState",
    )
    page = research / "browser/rawObservationPage.mjs"
    patch(page, "let rawRunning=false;", BROWSER_CONFIRM.strip())
    patch(
        page,
        "window.collectRawObservation=async()=>{",
        "window.collectRawObservation=async(rate,interval)=>{",
    )
    patch(page, " if(rawRunning)throw Error('raw collection is single use');rawRunning=true;\n", "")
    patch(
        page,
        " } catch {failure='raw_collection_failed';}",
        " } catch (error) {failure='raw_collection_failed:'+String(error.message);}",
    )
    patch(page, "i<8", "i<3")
    patch(page, "if(i<7)", "if(i<2)")
    spacing = 600 if queue_controls or matched_causes else 1000
    patch(page, "setTimeout(r,1000)", f"setTimeout(r,interval ?? {spacing})", count=2)
    patch(
        page,
        "  if(response.ok&&body.sampleSequence!==sequence)",
        "   if(!response.ok)throw Error('passive observation unavailable');"
        " const readback=await window.confirmBitrate(rate, true);"
        " (prefix.encoder_readbacks??=[]).push(readback);"
        " if(body.sampleSequence!==sequence)",
    )
    target = research / "bitrateCapture.mjs"
    target.write_text(CAPTURE)
    # Only staged runtime sources are mounted. The enclosing evidence root stays private.
    runtime = root / "engine/runtime"
    for directory in (runtime / "dist", runtime / "research", runtime / "scripts"):
        for path in (directory, *directory.rglob("*")):
            path.chmod(0o755 if path.is_dir() else 0o644)
    for path in runtime.glob("*.py"):
        path.chmod(0o644)
    return target


def relative_frame_timing(phases, clock_field):
    # RFC 7741: the VP8 RTP timestamp uses a 90 kHz sender clock.
    # Its unknown offset disappears when comparing phases within the same run.
    # Use the last 650 ms of each phase, after the initial transition.
    rows = {
        phase: [
            row
            for row in data.get("video_frame_timing", [])
            if row.get("rtpTimestamp") is not None and row.get(clock_field) is not None
        ]
        for phase, data in phases.items()
    }
    if not rows["degraded"]:
        return {}
    origin = rows["degraded"][0]
    output = {}
    for phase, frames in rows.items():
        if not frames:
            continue
        latest = frames[-1]["atMs"]
        values = [
            row[clock_field]
            - origin[clock_field]
            - (((row["rtpTimestamp"] - origin["rtpTimestamp"] + 2**31) % 2**32) - 2**31) / 90
            for row in frames
            if row["atMs"] >= latest - 650
        ]
        if len(values) >= 8:
            output[phase] = median(values)
    return output


def summarize(case, arm, *, sham=False, pulse_kbps=750, marker_dose=False):
    capture = json.loads((case / "capture.json").read_text())
    if capture["status"] != "passed":
        raise ValueError("container or browser did not complete normally")
    phases = capture["raw_observation"]["bitrate_phases"]
    event_types = {row["kind"] for row in capture.get("events", [])}
    wanted = {
        "n11_bitrate_cut_requested",
        "n11_bitrate_cut_confirmed",
        "n11_bitrate_restore_requested",
        "n11_bitrate_restore_confirmed",
    }
    if (sham and event_types & wanted) or (not sham and not wanted <= event_types):
        raise ValueError("unexpected or missing bitrate lifecycle evidence")
    doses = phase_doses(case, arm)
    frame_phases = {
        **phases,
        "pre_marker": {"video_frame_timing": phases["relief"].get("pre_marker_frame_timing") or []},
    }
    arrivals = relative_frame_timing(frame_phases, "receiveTimeMs")
    displays = relative_frame_timing(phases, "displayTimeMs")
    expected_rates = SHAM_BITRATES if sham else (1500, pulse_kbps, 1500)
    for name, rate in zip(PHASES, expected_rates, strict=True):
        doses[name]["relative_video_arrival_ms"] = arrivals.get(name)
        if name == "relief":
            doses[name]["pre_marker_relative_video_arrival_ms"] = arrivals.get("pre_marker")
        doses[name]["relative_video_display_ms"] = displays.get(name)
        phase = phases[name]
        encoders = phase.get("encoder_readbacks")
        if encoders is None:
            encoders = [row["encoder"] for row in phase["engine_snapshots"]]
        if (
            not encoders
            or phase["failure"]
            or any(e["targetBitrateKbps"] != rate or e["targetFps"] != 30 for e in encoders)
        ):
            raise ValueError("bitrate/FPS settings or restoration not verified")
        doses[name]["pre_intervention_backlog_ms"] = phase.get("gate_backlog_ms")
        doses[name]["confirmed_bitrate_kbps"] = rate
        doses[name]["confirmed_fps"] = 30
        frame_rows = phase.get("video_frame_timing", [])
        doses[name]["frame_callbacks"] = len(frame_rows)
        for flag in ("hasCaptureTime", "hasReceiveTime", "hasRtpTimestamp"):
            doses[name][flag + "_count"] = sum(bool(row.get(flag)) for row in frame_rows)
        for field in ("captureToReceiveMs", "captureToDisplayMs"):
            values = [row[field] for row in frame_rows if row.get(field) is not None]
            doses[name][field] = median(values) if len(values) >= 10 else None
            doses[name][field + "_count"] = len(values)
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
        if marker_dose:
            phase["end_offered_650_kbps"] = end.get("offered650Kbps")
    base, probe, restored = (doses[p] for p in PHASES)
    legacy_dose = 100 * (
        1 - probe["video_kbps"] / median([base["video_kbps"], restored["video_kbps"]])
    )
    pre = phases["relief"].get("pre_marker_offered_kbps")
    post = probe.get("end_offered_650_kbps")
    actual_dose = legacy_dose
    if marker_dose:
        actual_dose = (
            100 * (1 - post / pre) if pre is not None and pre > 0 and post is not None else None
        )
    return dict(
        phases=doses,
        dose_window="marker-aligned-650ms" if marker_dose else "legacy-recovery-normalized",
        pre_marker_offered_kbps=pre,
        late_relief_offered_kbps=post,
        relay_drops=0,
        probe_cut_confirmed=not sham,
        probe_restore_confirmed=not sham,
        video_reduction_percent=actual_dose,
        legacy_video_reduction_percent=legacy_dose,
        delay_reduction_ms=median([base["relay_mean_delay_ms"], restored["relay_mean_delay_ms"]])
        - probe["relay_mean_delay_ms"],
    )


def compare_control_set(rows):
    """Apply the original pair gates and independently qualify the unchanged queue."""
    q, v, sham = (
        next(r for r in rows if (r["arm"], r["role"]) == key)
        for key in (("queue", "pulse"), ("variable", "pulse"), ("queue", "sham"))
    )

    def phases(row, phase):
        return row.get("phases", {}).get(phase, {})

    def similar(a, b):
        before_a, before_b = phases(a, "degraded"), phases(b, "degraded")
        return all(
            before_a.get(k) is not None
            and before_b.get(k) is not None
            and abs(before_a[k] - before_b[k]) <= tolerance
            for k, tolerance in (("roundTripTimeMs", 8), ("jitterMs", 4))
        )

    def arrival_change(row):
        relief = phases(row, "relief")
        start = relief.get(
            "pre_marker_relative_video_arrival_ms",
            phases(row, "degraded").get("relative_video_arrival_ms"),
        )
        end = relief.get("relative_video_arrival_ms")
        return round(start - end, 2) if start is not None and end is not None else None

    queue_before = phases(q, "relief").get("pre_intervention_backlog_ms")
    sham_before = phases(sham, "relief").get("pre_intervention_backlog_ms")
    case_match = similar(q, v)
    dose = all(
        r.get("video_reduction_percent") is not None and r["video_reduction_percent"] >= 10
        for r in (q, v)
    )
    control_match = (
        similar(q, sham)
        and queue_before is not None
        and sham_before is not None
        and min(queue_before, sham_before) >= 60
        and abs(queue_before - sham_before) <= 150
    )
    values = [arrival_change(r) for r in (q, v, sham)]
    eligible = case_match and dose and control_match and all(x is not None for x in values)
    effect = dict(zip(("queue_pulse", "variable_pulse", "queue_unchanged"), values, strict=True))
    return dict(
        slots=[r["slot"] for r in (q, v, sham)],
        cause_match=case_match,
        dose_verified=dose,
        control_match=control_match,
        eligible=eligible,
        frame_arrival_reduction_ms=effect,
    )


def trace_main(argv):
    """Run the offline encoder on equal frame windows and retain a private receipt."""
    parser = argparse.ArgumentParser(description="frame-aligned offline VP8 trace")
    parser.add_argument("--clip", type=Path, required=True)
    parser.add_argument("--offset", required=True, type=int, choices=range(60))
    parser.add_argument("--capacity-kbps", required=True, type=int, choices=range(900, 1801))
    parser.add_argument("--gst-python", default=sys.executable)
    args = parser.parse_args(argv)
    os.umask(0o077)
    evidence = Path("local/evidence")
    if (
        Path.cwd() != Path(__file__).resolve().parents[3]
        or evidence.is_symlink()
        or evidence.parent.is_symlink()
    ):
        parser.error("use the repository root and private local/evidence")
    clip = args.clip.resolve(strict=True)
    if (
        not clip.is_relative_to(evidence.resolve())
        or clip.stat().st_size != 60 * 640 * 480 * 3 // 2
    ):
        parser.error("expected a private 60-frame I420 fixture clip")
    python = shutil.which(args.gst_python)
    if not python:
        parser.error("GStreamer Python executable unavailable")
    root = evidence / ("bitrate-trace-" + uuid.uuid4().hex)
    root.mkdir()
    save(
        root / "plan.json",
        dict(
            stage="encoder-trace",
            offset=args.offset,
            capacity_kbps=args.capacity_kbps,
            clip_sha256=hashlib.sha256(clip.read_bytes()).hexdigest(),
        ),
    )
    runner = Path(__file__).parents[1] / "queue_only/replay_encoder_trace.py"
    with clip.open("rb") as source, (root / "log").open("x") as log:
        result = subprocess.run(  # noqa: S603
            [
                python,
                str(runner),
                "--offset",
                str(args.offset),
                "--capacity",
                str(args.capacity_kbps),
            ],
            stdin=source,
            stdout=subprocess.PIPE,
            stderr=log,
            timeout=60,
            text=True,
        )
    print(root, flush=True)
    if result.returncode:
        save(root / "failure.json", {"exit_code": result.returncode})
        return 1
    save(root / "report.json", json.loads(result.stdout))
    return 0


def main():
    if sys.argv[1:2] == ["trace"]:
        return trace_main(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--startup-seconds",
        type=int,
        default=10,
        help="outer container creation and ready deadline, 10 to 60 seconds",
    )
    parser.add_argument(
        "--docker", default=shutil.which("docker") or DOCKER, help="local Docker CLI executable"
    )
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="validate pins, stage the private fixture and write its plan",
    )
    parser.add_argument("--replay-clip", type=Path, help="private 60-frame fixture I420 clip")
    parser.add_argument(
        "--replay-marker-frame",
        type=int,
        default=30,
        metavar="0..59",
        help="replay frame selected using separate queue calibration (default: 30)",
    )
    parser.add_argument("--trace-sender-frames", action="store_true")
    parser.add_argument("--chromium", help="explicit Chromium executable")
    parser.add_argument("--image-id", default="b95f6599b115", help="pinned native image ID")
    parser.add_argument("--bottleneck-kbps", type=int, help="constant forward FIFO capacity")
    parser.add_argument(
        "--queue-controls",
        action="store_true",
        help="compare alternating pulse and unchanged bitrate on the same FIFO",
    )
    parser.add_argument(
        "--matched-causes",
        action="store_true",
        help="compare a video FIFO with preset video travel time on the same control path",
    )
    parser.add_argument("--variable-mean-ms", type=int, default=145)
    parser.add_argument("--variable-amplitude-ms", type=int, default=45)
    parser.add_argument("--variable-period-ms", type=int, default=350)
    parser.add_argument("--pairs", type=int, default=2)
    parser.add_argument(
        "--with-control",
        action="store_true",
        help="add an unchanged-bitrate queue run to each matched pair",
    )
    parser.add_argument(
        "--prime-queue",
        action="store_true",
        help="build a controlled starting backlog before baseline sampling",
    )
    parser.add_argument(
        "--fixed-scene",
        action="store_true",
        help="stream the same deterministic animated test pattern in all arms",
    )
    parser.add_argument(
        "--short-baseline",
        action="store_true",
        help="halve pre-marker sampling intervals before the queue can outrun the fixture",
    )
    parser.add_argument(
        "--pulse-kbps",
        type=int,
        default=750,
        help="encoder target during the brief cut, from 350 to 1000 kb/s",
    )
    parser.add_argument(
        "--prime-kbps", type=int, default=1050, help="pre-baseline queue service rate"
    )
    parser.add_argument(
        "--keyframe-frames",
        type=int,
        default=12,
        help="use the same VP8 keyframe interval in all arms",
    )
    parser.add_argument(
        "--marker-dose",
        action="store_true",
        help="compare offered bytes in equal windows near the timing markers",
    )
    args = parser.parse_args()
    if not 10 <= args.startup_seconds <= 60:
        parser.error("--startup-seconds must be within 10 to 60")
    if not 0 <= args.replay_marker_frame < 60 or (
        args.replay_marker_frame != 30 and not args.replay_clip
    ):
        parser.error("--replay-marker-frame must be 0 to 59 and requires a replay clip")
    if args.trace_sender_frames and not args.replay_clip:
        parser.error("--trace-sender-frames requires a private replay clip")
    if args.replay_clip:
        args.replay_clip = args.replay_clip.resolve(strict=True)
        if (
            not args.replay_clip.is_relative_to(Path("local/evidence").resolve())
            or args.replay_clip.stat().st_size != 60 * 640 * 480 * 3 // 2
            or not args.with_control
            or args.fixed_scene
        ):
            parser.error("replay needs a private 60-frame clip and matched controls")
    if args.marker_dose and not args.with_control:
        parser.error("--marker-dose requires --with-control")
    if args.prime_queue and (
        args.bottleneck_kbps is None or not 900 <= args.prime_kbps <= args.bottleneck_kbps
    ):
        parser.error("--prime-kbps must be between 900 and the bottleneck")
    if not 12 <= args.keyframe_frames <= 120:
        parser.error("--keyframe-frames must be between 12 and 120")
    if not 350 <= args.pulse_kbps <= 1000:
        parser.error("--pulse-kbps must be within 350–1000")
    if args.short_baseline and not args.with_control:
        parser.error("--short-baseline requires --with-control")
    if args.fixed_scene and not args.with_control:
        parser.error("--fixed-scene requires --with-control")
    if args.prime_queue and not args.with_control:
        parser.error("--prime-queue requires --with-control")
    if args.with_control and not args.matched_causes:
        parser.error("--with-control requires --matched-causes")
    if args.matched_causes and (args.queue_controls or args.bottleneck_kbps is None):
        parser.error("--matched-causes requires a bottleneck and excludes --queue-controls")
    if (
        not 50 <= args.variable_mean_ms <= 400
        or not 1 <= args.variable_amplitude_ms <= min(75, args.variable_mean_ms)
        or not 220 <= args.variable_period_ms <= 650
        or math.tau * args.variable_amplitude_ms >= args.variable_period_ms
    ):
        parser.error("variable delay bounds must preserve nonnegative, ordered arrivals")
    if not 1 <= args.pairs <= 8:
        parser.error("--pairs must be within 1–8")
    if args.queue_controls and args.bottleneck_kbps is None:
        parser.error("--queue-controls requires --bottleneck-kbps")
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
    docker = shutil.which(args.docker)
    if not docker:
        parser.error("Docker executable unavailable")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}|b95f6599b115", args.image_id):
        parser.error("use a full sha256 image ID or the historical pinned image")
    chromium = shutil.which(args.chromium) if args.chromium else None
    if args.chromium and not chromium:
        parser.error("Chromium executable unavailable")
    image, kind, lock = (
        subprocess.check_output(  # noqa: S603
            [
                docker,
                "image",
                "inspect",
                args.image_id,
                "--format",
                '{{.Id}} {{index .Config.Labels "com.pixelated.runtime.kind"}} '
                '{{index .Config.Labels "com.pixelated.runtime.lock_sha256"}}',
            ],
            text=True,
        )
        .strip()
        .split(" ", 2)
    )
    if args.image_id != "b95f6599b115":
        producer = Path(os.environ.get("N11_PRODUCER_ROOT", PRODUCER))
        expected = hashlib.sha256(
            (producer / "engine/runtime/native-runtime.lock.json").read_bytes()
        ).hexdigest()
        if lock != expected:
            raise ValueError("native image lock differs from pinned producer")
    if kind != "native_linux" or not image.removeprefix("sha256:").startswith(
        args.image_id.removeprefix("sha256:")
    ):
        raise ValueError("unexpected native image identity")
    script = prepare(
        root / "producer",
        capacity,
        queue_controls=args.queue_controls,
        matched_causes=args.matched_causes,
        prime_queue=args.prime_queue,
        fixed_scene=args.fixed_scene,
        pulse_kbps=args.pulse_kbps,
        prime_kbps=args.prime_kbps,
        keyframe_frames=args.keyframe_frames,
        variable_period_ms=args.variable_period_ms,
        marker_dose=args.marker_dose,
        replay_clip=args.replay_clip,
        replay_marker_frame=args.replay_marker_frame,
        trace_sender_frames=args.trace_sender_frames,
        startup_seconds=args.startup_seconds,
    )
    delay = args.variable_mean_ms if args.matched_causes else VARIABLE_DELAY_MS
    amp = args.variable_amplitude_ms if args.matched_causes else VARIABLE_AMPLITUDE_MS
    shutil.copyfile(script.parent / "relay.cjs", root / "relay.cjs")
    schedule = (
        tuple(("queue", sham) for sham in CONTROL_ORDER)
        if args.queue_controls
        else tuple((arm, False) for arm in ARMS)
    )
    if args.matched_causes:
        schedule = tuple(
            (arm, False)
            for i in range(args.pairs)
            for arm in (("queue", "variable") if i % 2 == 0 else ("variable", "queue"))
        )
    if args.with_control:
        schedule = tuple(
            case
            for i in range(args.pairs)
            for case in (
                (("queue", False), ("variable", False), ("queue", True))
                if i % 2 == 0
                else (("queue", True), ("variable", False), ("queue", False))
            )
        )
    save(
        root / "plan.json",
        dict(
            arms=schedule,
            image_id=image,
            with_control=args.with_control,
            prime_queue=args.prime_queue,
            replay_sha256=hashlib.sha256(args.replay_clip.read_bytes()).hexdigest()
            if args.replay_clip
            else None,
            video_source="game-replay"
            if args.replay_clip
            else "zone-plate-640x480"
            if args.fixed_scene
            else "game",
            baseline_sampler_spacing_ms=300 if args.short_baseline else None,
            prime_rate_kbps=args.prime_kbps if args.prime_queue else None,
            keyframe_frames=args.keyframe_frames,
            replay_marker_frame=args.replay_marker_frame if args.replay_clip else None,
            trace_sender_frames=args.trace_sender_frames,
            prime_queue_target_ms=[150, 260] if args.prime_queue else None,
            warmup_ms=1500 if args.with_control else 0,
            sham_bitrate_kbps=SHAM_BITRATES if args.queue_controls or args.with_control else None,
            control_video_queue_only=args.queue_controls,
            control_sampler_spacing_ms=600 if args.queue_controls else None,
            control_min_start_backlog_ms=60,
            control_max_gate_backlog_ms=280,
            control_max_start_difference_ms=150,
            bottleneck_kbps=capacity,
            matched_causes=args.matched_causes,
            variable_mean_ms=delay,
            variable_amplitude_ms=amp,
            variable_period_ms=args.variable_period_ms if args.matched_causes else 175,
            bitrate_kbps=(1500, args.pulse_kbps, 1500),
            fps=30,
            dose_window_ms=650 if args.marker_dose else None,
            min_video_reduction_percent=10,
            queue_reduction_of_interest_ms=3,
            browser_rtt_tolerance_ms=8,
            browser_jitter_tolerance_ms=4,
        ),
    )
    if args.stage_only:
        for module in (
            script,
            script.parent / "relay.cjs",
            script.parent / "bridge.mjs",
            script.parent.parent / "n10/browser/nativeBrowserAcceptance.mjs",
        ):
            subprocess.run([node, "--check", str(module)], check=True)  # noqa: S603
        save(root / "staging.json", {"status": "staged", "trials_started": 0})
        return 0
    results = []
    for i, (arm, sham) in enumerate(schedule):
        role = "sham" if sham else "pulse"
        case = root / f"{i}-{arm}-{role}"
        case.mkdir()
        item = dict(slot=i, arm=arm, role=role)
        try:
            with (case / "log").open("x") as log:
                subprocess.run(  # noqa: S603
                    [node, str(script), str(case), image],
                    stdout=log,
                    stderr=log,
                    check=True,
                    timeout=65 + args.startup_seconds,
                    env={
                        **os.environ,
                        "TMPDIR": str(case),
                        "N11_CHROMIUM": chromium or "",
                        "N11_DOCKER": str(Path(docker).resolve()),
                        "N11_DELAY_ARM": arm,
                        "N11_SHORT_BASELINE": "1" if args.short_baseline else "0",
                        "N11_TRACE_SENDER_FRAMES": "1" if args.trace_sender_frames else "0",
                        "N11_PRIME_QUEUE": "1" if args.prime_queue else "0",
                        "N11_MATCHED_CONTROL": "1" if args.with_control else "0",
                        "N11_PULSE_KBPS": str(args.pulse_kbps),
                        "N11_BITRATE_SHAM": "1" if sham else "0",
                        "N11_FIXED_MS": str(delay),
                        "N11_AMP_MS": str(amp),
                    },
                )
            item.update(
                summarize(
                    case, arm, sham=sham, pulse_kbps=args.pulse_kbps, marker_dose=args.marker_dose
                )
            )
        except Exception as exc:
            item["error"] = str(exc) or type(exc).__name__
        results.append(item)
        save(case / "result.json", item)
        print(item, flush=True)
    if args.with_control:
        sets = [compare_control_set(results[i : i + 3]) for i in range(0, len(results), 3)]
        save(root / "report.json", dict(results=results, control_sets=sets))
        return int(any("error" in row for row in results))
    matched_pairs = []
    for one, two in zip(results[::2], results[1::2], strict=True):
        if args.queue_controls:
            pulse, sham_row = sorted((one, two), key=lambda row: row["role"])
            p = pulse.get("phases", {}).get("relief", {})
            q = sham_row.get("phases", {}).get("relief", {})
            comparable = bool(p and q)
            if comparable:
                comparable = (
                    min(p["pre_intervention_backlog_ms"], q["pre_intervention_backlog_ms"]) >= 60
                    and abs(p["pre_intervention_backlog_ms"] - q["pre_intervention_backlog_ms"])
                    <= 150
                )
            effect = None
            if comparable:
                effect = (p["pre_intervention_backlog_ms"] - p["backlog_end_ms"]) - (
                    q["pre_intervention_backlog_ms"] - q["backlog_end_ms"]
                )
            matched_pairs.append(
                dict(
                    slots=[pulse["slot"], sham_row["slot"]],
                    matched=comparable,
                    extra_backlog_drained_ms=effect,
                )
            )
            continue
        b1 = one.get("phases", {}).get("degraded", {})
        b2 = two.get("phases", {}).get("degraded", {})
        matched = all(
            b1.get(k) is not None and b2.get(k) is not None and abs(b1[k] - b2[k]) <= tolerance
            for k, tolerance in (("roundTripTimeMs", 8), ("jitterMs", 4))
        )
        dose_verified = all(row.get("video_reduction_percent", 0) >= 10 for row in (one, two))
        effects = {
            row["arm"]: round(
                row["phases"]["degraded"]["jitterMs"] - row["phases"]["relief"]["jitterMs"], 2
            )
            for row in (one, two)
            if row.get("phases", {}).get("degraded", {}).get("jitterMs") is not None
            and row["phases"]["relief"]["jitterMs"] is not None
        }
        matched_pairs.append(
            dict(
                slots=[one["slot"], two["slot"]],
                matched=matched,
                dose_verified=dose_verified,
                browser_jitter_reduction_ms=effects if matched and dose_verified else None,
            )
        )
    save(root / "report.json", dict(results=results, pairs=matched_pairs))
    return int(any("error" in row for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
