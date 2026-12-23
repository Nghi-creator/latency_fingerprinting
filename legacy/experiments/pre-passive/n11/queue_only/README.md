# N11 queue overflow engineering comparison

Run from the latency_fingerprinting root on macOS with the installed Python
environment, Node with TypeScript support, Playwright Chromium and Docker Desktop
already running. The sibling Pixelated-Studio-Edition checkout must be clean at
`cce55ba3883e406edfc452db094c79f759a6b1c0` with dependencies installed and the
engine built. The cached native fixture image must resolve locally from
`b95f6599b115`. No image pull or browser install is performed.

```sh
.venv/bin/python -m experiments.n11.queue_only
```

Each invocation allocates a private `local/evidence/queue-*` directory. Keep
the entire directory, including failures. A new invocation starts a separate
schedule. The first two slots supply clean and overflow N3 references. The
next four query overflow, clean, overflow and clean. A failed reference stops
the schedule. Failed queries remain unavailable and distinct from abstentions.
No case is retried. Exit status zero means execution completed, even if all
decisions were unknown. Read `report.json` and each query's `match.json`.

## Media and measurement

The staged producer runs the owned seeded Frozen Bubble fixture, native VP8
worker, headless Chromium and paired 30→24→30 FPS controller. Both arms use
a maximum keyframe distance of 12 frames to bound decode stalls following loss.
This is a distinct engineering profile. The ordinary producer uses 120.
The recorder remains off. The collector retains telemetry and source files,
never media payloads.

The disposable relay runs inside the same unprivileged fixture container.
Signaling and the UDP forward are published only on loopback. The page
does not send browser ICE candidates. It replaces the camera's container-local
UDP host candidate with the loopback relay endpoint. The relay connects back
only to that camera port on its own container address. No host queue, router,
Wi-Fi, privileged container or background load is involved.

Only the selected inbound video SSRC enters a FIFO. Audio, RTCP, ICE and
other packets bypass the FIFO. Each queued datagram occupies a slot through
service. The timer requests one millisecond per started 1,000 bytes, a nominal
8 Mbit/s ceiling subject to scheduling. Clean capacity is 512 packets. In
overflow, capacity falls to two for the first 350 ms requested at each phase
checkpoint, then returns to 512. Full queues reject new arrivals. There is no
random loss or eviction of queued packets.

`queue.jsonl` brackets each collection with the selected ICE pair, change
counter, video SSRC, received packets and relay counters. Require stable
selection, media progress, conservation of offered packets, no counter resets,
zero clean drops throughout, and positive overflow deltas in every phase.
The brackets include checkpoint overhead. These are relay drops, not an
estimate of all end-to-end loss or evidence of radio loss.

The producer checks the native journal and restoration before exporting the
three source-local bundles. The adapter validates recovery and derives the
N2 pair and unchanged N3 response. Only the reference builder receives training
labels. The existing v2 matcher receives the query response, fixed feature
policy and two fingerprints. The runner compares truth after scoring.
A top rank is descriptive only when the matcher abstains. One correlated
session with one reference per arm cannot establish diagnostic accuracy.

## Original condition modules

The [scenario modules](../experiment_scenarios/) define the original
`no_injected_fault`, `owned_identity_delay` (34,000 µs) and
`owned_cpu_pressure` (two workers) controls separately from the queue relay.
The original Pixelated checkout and commands remain unchanged. To inspect
the modular version without acquiring anything, run
`.venv/bin/python -m experiments.n11.stage_conditions`. In the printed private
producer copy, the existing conditionObservation.mjs and resource condition
commands consume those modules through their original closed protocol.
Native ownership, pressure cleanup, pacing, capture and export remain with
Pixelated. Use fresh plans for that copy because source hashes change.
Use the original pinned sources to verify historical plans.

## Queueing delay vs. fixed forward-path delay

From the repository root, with the same local Docker, Chromium and producer prerequisites:

```sh
.venv/bin/python -m experiments.n11.experiment_scenarios.queue_vs_fixed_delay
```

This separate pilot runs the actual Pixelated fixture through a disposable
loopback relay. One arm queues camera-to-browser traffic while the emulated
link is temporarily busy; the other adds a constant wait in that direction.
The reverse direction is unchanged. A calibration run sets the fixed delay
before references and held-out runs. The runner checks that the selected media
path stays stable, packets progress with zero relay drops, and mean relay delay
stays within the predefined tolerance. It reports first rank separately from an
accepted diagnosis. Approximate matching of relay delay does not imply matched
browser round-trip time, and this is not a live long-distance route or Wi-Fi test.

Outputs are private under `local/evidence/queue-delay-*`. Keep calibration,
references, held-out results and failed attempts separate. Do not commit captures.

## Queueing versus variable travel time

The variable arm adds a time-varying delay independent of the amount of
traffic, without a queue. It approximates varying travel time, not real
routing changes. The queue arm emulates brief periods when a local link is
busy, with a forward-path delay floor. Both are contained on loopback.

```sh
# Passive-only calibration and six fresh comparisons.
.venv/bin/python -m experiments.n11.experiment_scenarios.queue_vs_variable_delay

# FPS feasibility: paired 30 -> 24 -> 30 captures, two runs per arm.
.venv/bin/python -m experiments.n11.archived_probes.queue_vs_variable_delay_fps
```

Keep the calibrated arm settings and scoring references fixed before judging
the passive comparisons. Require browser median RTT within 8 ms and median
jitter within 4 ms for a matched pair. Retain and report exclusions. The FPS
check measures offered video bytes per second at the relay, verifies the
profile change and restoration, and reports relay delay separately. A change
in FPS is not necessarily a change in bytes sent. This is a feasibility
check, not a diagnosis comparison. The private evidence stays in
`local/evidence/queue-variable-*`.

The standalone bitrate check changes the real VP8 encoder target in the
disposable fixture only, holding FPS at 30:

```sh
.venv/bin/python -m experiments.n11.archived_probes.queue_vs_variable_delay_bitrate
```

It measures 1,500 → 750 → 1,500 kb/s, verifies the target and FPS in each
phase, and measures the offered video bytes and relay delay over each
window. The queue and the preset variable delay use the same settings
as the FPS check. Delays and actual traffic are reported separately; a
smaller target alone is not evidence that the queue drained. This fixture
control does not change the production probe interface.

To replace the periodically closed link with a continuously served FIFO:

```sh
.venv/bin/python -m experiments.n11.archived_probes.queue_vs_variable_delay_bitrate \
  --bottleneck-kbps 1450
```

The forward arm serializes packets at the requested capacity, then adds the
same 50 ms travel time. Queued service time is logged separately from travel
time, at the start and end of each phase. The variable-delay arm is unchanged.
A run that exceeds the 950 ms queued-service bound fails rather than counting
drops as queue relief. A calibration capacity is not a diagnostic result:
verify actual traffic, a real backlog, and whether it drains. Use the RTT and
jitter gates before claiming a matched diagnostic comparison.

To compare the bitrate pulse with the same traffic-driven queue left alone:

```sh
.venv/bin/python -m experiments.n11.archived_probes.queue_vs_variable_delay_bitrate \
  --bottleneck-kbps 1450 --queue-controls
```

The six runs alternate 1,500 → 750 → 1,500 kb/s pulses with unchanged
1,500 kb/s controls. Both keep 30 FPS, use the same shortened measurement
windows, and queue video only. WebRTC control traffic bypasses that queue in
both arms. Before applying the pulse or leaving bitrate unchanged, require
a measured backlog between 60 and 280 ms. Score change from that pre-action
reading to the end of the middle window; compare pairs only when their
starting backlogs are within 150 ms. Retain failed runs. This checks natural
drain against the probe, not diagnosis across different network causes.

To compare the bitrate pulse across delay causes on the same control path:

```sh
.venv/bin/python -m experiments.n11.archived_probes.queue_vs_variable_delay_bitrate \
  --bottleneck-kbps 1450 --matched-causes
```

Both arms give control traffic 50 ms of forward travel. Video packets either
share the capacity-limited FIFO or follow a preset, traffic-independent
350 ms delay cycle. The queue arm requires a measured backlog before the
cut. Each pair must start within 8 ms RTT and 4 ms jitter and both arms must
reduce video traffic by at least 10% before the report includes the browser
jitter response. Matching those two fields does not match every passive
signal. Relay delay and backlog verify the fixture; neither is an observable
input to a browser-only diagnosis. Leave unmatched pairs in the record.

The bitrate runner also records frame timing available to the player.
When Chromium exposes a frame's RTP timestamp and receive or display time,
the report compares late-phase medians relative to the start of that run.
This removes the fixed sender/receiver clock offset; it does not measure
absolute one-way latency. VP8 RTP uses a 90 kHz clock (RFC 7741). Missing
timestamps remain missing. Check pre-probe features separately and validate
the timing response on fresh runs before treating it as a diagnosis.

For matched replication with an unchanged-bitrate queue control, add
`--with-control` to `--matched-causes`. Each set runs one queue pulse, one
variable-delay pulse, and one unchanged queue. All three receive the same
1.5-second stream warmup before shaping. The unchanged queue must also match
the pulse queue's starting browser RTT/jitter and start within 150 ms of its
measured pre-intervention backlog. Only label a set eligible if both active
arms reduce offered video by at least 10% and all three yield frame-arrival
measurements. Report the unchanged queue's direction even when it drains.

For repeatable starting queues, also pass `--prime-queue`. This briefly serves
video at 1050 kb/s before the measured baseline to build 150–260 ms of video
backlog in both queue arms. It restores the specified bottleneck capacity
before logging the baseline and never changes it during the observed
phases. The preset-delay arm starts shaping before its baseline as well.
The original bitrate dose, RTT/jitter, and pre-intervention backlog gates
still apply. This is fixture setup, not part of the probe.

Frame timing is sampled continuously through the backlog gate. For the
three-arm comparison, use the final 650 ms before the pulse or sham marker
as the pre-intervention frame window. This avoids treating an earlier
baseline window as if it ended at the marker, since the queue can grow or
drain during the wait. A missing pre-marker signal disqualifies the set.

Add `--fixed-scene` to the three-arm run to swap live gameplay for the same
640×480 animated [GStreamer zone-plate test pattern](https://gstreamer.freedesktop.org/documentation/videotestsrc/).
Only the staged video source changes: the real encoder, WebRTC, relay, FPS,
and bitrate verification remain. This is a controlled synthetic workload,
not a substitute for validating a successful probe on gameplay. Check the
actual byte-rate dose rather than assuming that repeated visuals guarantee
identical encoded traffic.

If the unchanged queue gets too large during baseline collection,
`--short-baseline` applies 300 ms rather than 600 ms sampling intervals
before the marker in all three arms. Relief and recovery still use the
original intervals. The same matching and dose gates apply.

### Full-flow gameplay evaluation

The research-only pulse verifies the encoder at 1500 → 750 → 1500 kb/s
without changing its 30 FPS setting. The browser records cut and restore
requests and acknowledgements. On errors the harness requests restoration
in its cleanup path; a four-second encoder-side lease also restores the
original target if the controller disappears. The container is disposable.
A cut that does not reduce offered bytes by 10% does not qualify as a probe.

Use the live gameplay source, not `--fixed-scene`, for held-out runs:

```sh
.venv/bin/python -B -m experiments.n11.archived_probes.queue_vs_variable_delay_bitrate \
  --bottleneck-kbps 1450 --matched-causes --variable-mean-ms 195 \
  --variable-amplitude-ms 50 --with-control --prime-queue --short-baseline --pairs 4
```

Freeze a separate gameplay calibration report before starting held-out runs.
The offline evaluator reads private `local/evidence/` capture directories:

```sh
.venv/bin/python -B -m experiments.n11.archived_probes.evaluate_bitrate_probe \
  calibrate --model "$private_dir/frozen.json" "$calibration_capture"
.venv/bin/python -B -m experiments.n11.archived_probes.evaluate_bitrate_probe \
  score --model "$private_dir/frozen.json" --out "$private_dir/score.json" "$heldout_capture"
```

Calibration and held-out directories must be disjoint. The passive nearest
centroid uses browser RTT, jitter, receiver buffer delay, receive bitrate
estimate, decoding time, frame rate, and pre-marker frame-arrival spread
where available. The probe-assisted case starts with the same passive
decision. When the cut and restore are acknowledged and the dose qualifies,
an arrival improvement of at least 75 ms votes for queueing, and a change
within 20 ms in either direction votes for preset travel delay; other
responses fall back to the passive decision. Those response thresholds
were set from the earlier controlled scene, before this gameplay run.
Relay truth and backlog are used for eligibility and scoring labels only,
never as classifier inputs. Report ranking and accepted diagnoses
separately, and keep ineligible sets in the record.

The default pulse target remains 750 kb/s. For a separate dose calibration,
`--pulse-kbps` can select a target from 350 to 1000 kb/s. The relay's offered
bytes, not the encoder setting alone, determine whether a run delivered a
dose. Use a distinct calibration directory; freeze the chosen settings
before collecting new held-out runs.

Calibrate queue service from the offered gameplay rate rather than the
encoder target. `--prime-kbps` controls the temporary pre-baseline link
rate; `--keyframe-frames` applies the same keyframe interval in all arms.
For the preset video-only delay, `--variable-period-ms` pairs with the
amplitude. The runner only allows a waveform whose delay is nonnegative
and whose slope cannot reorder traffic. These knobs are fixture setup, not
diagnostic inputs. Leave the matching and dose gates fixed in held-out runs.

`--marker-dose` uses the same 650 ms offered-video byte window immediately
before the intervention and near the end of relief. It avoids depending on
whether traffic returns to its old rate at recovery; restoration of the
encoder setting is still required and verified separately. Both dose values
are retained, but only the configured one is used for eligibility. A missing
marker-aligned rate cannot qualify. Do not recompute eligibility for old
held-out trials under the new protocol.

### Audit the unchanged-bitrate control

For each matched set, report the probe's frame-arrival improvement **minus**
the unchanged queue's improvement, and **minus** the variable-delay arm's
improvement. Positive differences favor the probe. Large drops in offered
traffic can happen even with the control's encoder setting unchanged;
report these rather than dropping otherwise eligible sets. The audit
preserves the runner's frozen eligibility and reports signed contrasts
and descriptive medians, not diagnosis accuracy or statistical proof.

```sh
python -m experiments.n11.archived_probes.audit_bitrate_controls \
  local/evidence/<capture>/report.json
```

### Failed fixture startup

If the native fixture fails before browser samples arrive, inspect the failed
trial's private `failed-capture.json` and `failure-detail.log` (when the
producer supplied multiline diagnostics). The latter retains the final 32 KiB
of the native diagnostic message, including the camera or container output that
the one-line result omits. Keep it local; it is not part of the scored report.
Check whether the camera reached readiness before recalibrating the queue or
repeating a full set. A startup failure is not a probe result.

## Archived bitrate trials with a replayed gameplay clip

For historical reproduction only; not part of passive diagnosis.

The bitrate scenario accepts an explicit Docker CLI, Chromium executable, and
immutable local native image ID. Set `N11_PRODUCER_ROOT` to a clean, built copy
of the pinned producer if the sibling checkout is on another revision. Use
the image built from that revision's native Dockerfile and lock file.

To capture one private 60-frame clip, set `image` to the full local image ID
and run the following from the latency repository. This starts the producer's
seeded, scripted Frozen-Bubble level inside a disposable container. The
capture reads the virtual display allocated by that game instance.

```sh
umask 077
mkdir -p local/evidence
clip=local/evidence/frozen-bubble-60.i420
(set -C
 docker run -i --rm --pull never --network none --read-only --cap-drop ALL \
   --security-opt no-new-privileges --tmpfs /tmp:rw,nosuid,nodev,size=96m \
   --tmpfs /home/pixelated:uid=10001,gid=10001 \
   --env PYTHONPATH=/app:/usr/local/lib/pixelated-python \
   --entrypoint python3 "$image" - \
   <experiments/n11/queue_only/record_game_clip.py >"$clip")
```

Pass `--replay-clip "$clip" --image-id "$image" --docker /path/to/docker
--chromium /path/to/chromium` to
`python -m experiments.n11.archived_probes.queue_vs_variable_delay_bitrate`
with the matched-control and marker-dose options. All arms replay the same
clip at 30 FPS. The relay gates marker requests on frame 30 of the cycle by default.
Use `--replay-marker-frame` only when a separate unchanged-bitrate calibration
justifies another shared frame. Freeze it for every arm before scored trials.
The marker request and encoder acknowledgement occur at distinct times.
The evaluator checks the clip digest against the frozen calibration.

For an offline check of encoder response, stream the same clip into the VP8
trace runner. It applies the bitrate change at a fixed frame, reads the prior
target back after restoration, and measures compressed frame sizes. It computes
FIFO and sinusoidal travel times from the frame trace. Browser RTT, jitter,
packet delivery, and receiver frame timing require a live trial.

```sh
trace=experiments/n11/archived_probes/replay_encoder_trace.py
docker run -i --rm --pull never --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --tmpfs /tmp --env XDG_CACHE_HOME=/tmp \
  --entrypoint python3 "$image" -c "$(cat "$trace")" \
  --offset 0 --capacity 1500 <"$clip"
```

On a host with Python GStreamer bindings and the VP8 plugin, the same experiment
entrypoint can save the offline receipt under private evidence.

```sh
python -m experiments.n11.archived_probes.queue_vs_variable_delay_bitrate trace \
  --clip "$clip" --offset 0 --capacity-kbps 1450 --gst-python /usr/bin/python3
```

Use `--stage-only` on the live command to verify image and source pins and the
generated JavaScript. A staging receipt records zero started trials. The
`--startup-seconds` option extends the camera-ready wait to at most 60 seconds
for slow container creation.

### Audit sender and receiver clocks

On an owned local replay, add `--trace-sender-frames` to capture bounded RTP
marker timestamps at the sender queue output. Pair the same RTP frames with
the browser's receive and display times using
`python -m experiments.n11.archived_probes.audit_bitrate_endpoint_timing CAPTURE --out PRIVATE_JSON`.
This estimates a *change* in sender-to-browser arrival time, not an absolute
one-way delay. The separate receive-to-display change can also occur without a
bitrate cut, so compare it with an unchanged-bitrate control. Missing frame
matches leave the estimate unavailable. The classifier does not consume this
trace or any relay measurements. Keep the trace and audit output private.
