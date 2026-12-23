# Passive queue fingerprinting

The primary N11 diagnostic path matches **queueing versus variable path delay** from normal receiver telemetry. It does not lower the encoder bitrate, change the frame rate, touch the network, or import the experiment archive. It is an offline diagnostic tool for these two known candidate causes, not a detector for every possible fault.

## Inputs and output

Use one JSON file per independent capture. Provide a `browser_samples` array of browser observations. Recognized measurements are RTT, RTP jitter, jitter-buffer delay, available receive bitrate, decode time and FPS. An optional `video_frame_timing` array with `receiveTimeMs` and `rtpTimestamp` lets the matcher estimate the spread of frame arrival offsets. Use the same passive observation protocol for calibration and testing. In particular, the archived model
used the 650 ms immediately before the replay marker for frame-arrival timing.
A model fit on one window should not be used to silently score another window. Do not supply injector state, ground truth in the observation, or samples taken after any intervention.

- `fit-passive-queue --queue q1.json --queue q2.json --variable v1.json --variable v2.json` writes a model to stdout. Use at least two independent, verified examples per cause and keep evaluation clips separate.
- `match-passive-queue observation.json --model passive-model.json` returns `first` (the closest label), `accepted` (the label or `null`), and `margin` (difference between normalized distances). Interpret a null `accepted` as unknown. At least four usable features, including RTT and jitter, are required. A frozen model from the archived evaluation is also readable.

Distances take the mean of capped, normalized absolute differences to per-cause calibration centers. An accepted result is not a causal guarantee. Compare correct, wrong and unknown outcomes on independent runs before making deployment claims.

The [probe closeout](../../experiments/n11/archived_probes/README.md) documents the results, exclusions, and why the probe and two-device Wi-Fi test are no longer planned.
