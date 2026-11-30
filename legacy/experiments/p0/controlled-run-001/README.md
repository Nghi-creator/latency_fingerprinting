# Controlled run 001

**Status:** Complete controlled-real P0 feasibility record
**Evidence class:** Controlled-real feasibility evidence  
**Comparison case:** `controlled-run-001`

This experiment exercises the complete Pixelated-to-matcher path. It does not
establish diagnosis accuracy, recovery benefit, or generalization. An
`unknown` match remains a valid result when the real evidence is weak or
ambiguous.

## Fixed factors to record before capture

Do not begin recording until every item below has one stable, anonymized value:

- legal test workload/game ID and repeatable input procedure;
- Pixelated Studio version and source revision;
- anonymized node ID and node class;
- engine operating system and runtime class;
- browser/client class;
- localhost or LAN route and network type;
- VP8 encoder implementation and nominal `balanced` profile;
- recording duration and warm-up duration;
- pressure worker count and duration;
- known background-load or network confounders.

Put these values into a contract-valid `context.json`. Do not include a user
name, hostname, absolute path, session credential, share URL, ROM, or device
serial. Both paired windows must use the same context file.

## Frozen P0 procedure

Use one workload, browser, client, route, input procedure, warm-up period and
recording duration for all three captures. Sixty seconds after a fixed warm-up
is the default when no better duration has been pre-registered.

1. Start Docker Desktop and Pixelated Studio, then start the engine and verify
   its health indicator.
2. Select the fixed legal test workload and the `balanced` stream profile:
   60 FPS, 1400 kbps, VP8 `cpu-used=6`, maximum quantizer 48.
3. With no experiment load running, perform the fixed warm-up, record telemetry
   for the fixed duration, and export the research bundle as the healthy run.
4. Start `experiments/bounded_cpu_pressure.py` from the repository root in a
   separate terminal. Record its start output and do not change the worker
   count during the paired runs.
5. Keep the `balanced` profile, repeat the identical warm-up/input procedure,
   record for the same duration, and export the degraded bundle.
6. While the same pressure process remains active, select the `performance`
   profile and allow the stream restart to settle. Repeat the identical
   warm-up/input procedure and duration, then export the relief bundle.
7. Stop or allow the bounded pressure process to expire. Restore `balanced`,
   verify engine and stream health, and record the restoration evidence.
8. Move the private exports into the ignored paths below. Do not commit them.

The relief is a composite `stream_profile_relief` probe because it changes FPS,
bitrate and VP8 encoder settings together:

| Setting | Degraded | Relief |
| --- | ---: | ---: |
| `streamProfileId` | `balanced` | `performance` |
| `fps` | 60 | 30 |
| `bitrateKbps` | 1400 | 700 |
| VP8 `cpu-used` | 6 | 8 |
| VP8 maximum quantizer | 48 | 56 |

No response may be attributed to only one of those controls.

## Private input layout

```text
legacy/experiments/p0/controlled-run-001/raw/full_data/
├── healthy.tar
├── degraded.tar
└── relief.tar
```

The accepted bundles are ingested into sanitized, model-valid observation
windows at:

```text
legacy/experiments/p0/controlled-run-001/
├── healthy/window.json
├── degraded/window.json
└── relief/window.json
```

The repository ignore rules exclude `raw/` and TAR archives. Derived windows,
the observation, result, sanitized manifest and checksums may be committed only
after confirming that they contain no personal or secret data.

`restoration-evidence.json` records the operator-observed cleanup and runtime
health check after the controlled procedure. It deliberately does not claim a
post-restoration recovery window: the observation was recorded separately from
the TAR telemetry and is evidence of procedural restoration only.

From the repository root, record or verify the accepted TAR checksums without
exposing their raw path:

```bash
python experiments/record_bundle_checksums.py \
  legacy/experiments/p0/controlled-run-001 --write
python experiments/record_bundle_checksums.py \
  legacy/experiments/p0/controlled-run-001 --check
```

## Processing commands

After capture, create `context.json` and ingest each bundle:

```bash
python -m latency_fingerprinting ingest-pixelated raw/full_data/healthy.tar \
  --phase baseline \
  --comparison-case-id controlled-run-001 \
  --context context.json > healthy/window.json

python -m latency_fingerprinting ingest-pixelated raw/full_data/degraded.tar \
  --phase degraded \
  --comparison-case-id controlled-run-001 \
  --context context.json > degraded/window.json

python -m latency_fingerprinting ingest-pixelated raw/full_data/relief.tar \
  --phase relief \
  --comparison-case-id controlled-run-001 \
  --context context.json > relief/window.json
```

Create `probe.json` from the observed effective-setting difference, using
`applicationMethod: paired_run`, `executionStatus: executed`, the actual run
order, and the verified restoration state. Then run:

```bash
python -m latency_fingerprinting build-response \
  --degraded degraded/window.json \
  --relief relief/window.json \
  --probe probe.json > observation.json

python -m latency_fingerprinting match observation.json \
  --fingerprints ../../../legacy/fixtures/p0/reference_cases > match-result.json

python -m latency_fingerprinting validate observation.json
python -m latency_fingerprinting validate match-result.json
```

## Observed P0 outcome

The real observation completed the same ingestion, response, normalization and
matching path as the synthetic software examples. The matcher returned a valid
`unknown` result with `unknownReason: incompatible_context`: none of the three
stored synthetic fingerprints uses the real run's
`pixelated-localhost-libretro-vp8-p0` compatibility group.

This is the required conservative outcome. It demonstrates that the controlled
real record can traverse P0 and that incompatible references are rejected. It
does not establish a bottleneck label, diagnosis accuracy, recovery benefit or
generalization.

## Seed fingerprint for an independent repeat

`fingerprint.json` freezes this run's normalized response as an unvalidated
`controlled_real` seed labeled `host_encoder_pressure`. The label records the
known bounded pressure injected by the experiment; it was not inferred by the
matcher. Feature weights are equal provisional defaults and are not calibrated.

Regenerate or verify the deterministic artifact with:

```bash
python record_seed_fingerprint.py --write
python record_seed_fingerprint.py --check
```

Use only a separately captured run, such as `controlled-run-002`, as the query.
Matching run 001 against a fingerprint derived from run 001 would be circular
and is not repeatability evidence.

## Evidence checklist

- [x] Fixed factors and procedure recorded in `context.json`.
- [x] Healthy bundle captured without experiment pressure.
- [x] Degraded bundle captured under bounded pressure with `balanced`.
- [x] Relief bundle captured under the same pressure with `performance`.
- [x] Pressure stopped and stream profile restored to `balanced`.
- [x] Runtime health verified after restoration and recorded in
      `restoration-evidence.json`.
- [x] Bundle checksums recorded in sanitized `manifest.json`.
- [x] All three bundles ingested into model-valid observation windows.
- [x] Executed composite profile change recorded and validated in `probe.json`.
- [x] Real response built and validated in `observation.json`.
- [x] Real matcher output validated in `match-result.json`.
- [x] Result described only as feasibility evidence.
- [x] Run 001 frozen as an unvalidated controlled-real seed fingerprint for an
      independent repeat experiment.
