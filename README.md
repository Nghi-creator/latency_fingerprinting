# Latency Fingerprinting

Python research core for diagnosing latency in edge-cloud gaming from passive
Pixelated telemetry. The current method compares an independent measurement run
against calibrated profiles for normal playback and six candidate slowdown
conditions. It does not execute probes or change the streaming configuration.
Scores measure similarity, not probabilities or causal proof.

## Install

Python 3.11 or newer.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

## Current workflow

1. Collect passive Pixelated observations in six consecutive 10-second windows
   per independent run, following the protocol in [config](src/latency_fingerprinting/config/).
2. Assemble a calibration dataset with labeled run artifacts and independent
   training and held-out groups. Current JSON contracts are in [schemas](schemas/).
3. Inspect the dataset, fit profiles on training groups and score separate
   held-out runs. For an already assembled dataset:

```sh
latency-fingerprint inspect-calibration --directory DATASET --output report.json
latency-fingerprint show-passive-profile-policy > profile-policy.json
latency-fingerprint build-profiles --directory DATASET --policy profile-policy.json --output snapshot.json
latency-fingerprint match-profiles --directory DATASET --snapshot snapshot.json --query-entry-id ENTRY --output match.json
latency-fingerprint evaluate-profiles --directory DATASET --snapshot snapshot.json --mode final_test --output evaluation.json
```

Before assembling a dataset, inspect the exact sample anchors and source availability
from a native TAR (this does not qualify a run or generate observations):

```sh
latency-fingerprint inspect-pixelated-run --bundle RUN.tar --context CONTEXT.json \
  --phase baseline --comparison-case-id CASE_ID --output preflight.json
```

If the producer records for 60 seconds but the observed samples lack the exact
seven required boundary timestamps, ingestion of six consecutive windows is not
possible under the current strict contract. Do not round, pad or invent data.

Use `latency-fingerprint --help` and each command's `--help` for the current inputs.
The passive pipeline has software-test verification; the historical research
results are not empirical validation of the current seven-condition method.

## Repository

- [src](src/latency_fingerprinting/): active measurement, calibration, profiles and matching
- [schemas](schemas/): exported current data contracts
- [tests](tests/) and [fixtures](fixtures/): current regression coverage
- [experiments](experiments/): current-method recorded evidence, as it is collected
- [docs](docs/): architecture material pending the planned revision
- [legacy](legacy/): previous experiments, method history and preserved findings

Run `python -m pytest` for the active tests. Archived methods are not installed or
imported by the current pipeline.


### Fixed 60-second passive acquisition

Use `inspect-pixelated-run` to inspect the recording event and per-source counts.
The `fixed_recording_coverage` result is the live acquisition policy; the exact-anchor
fields are retained only for the older exact-window adapter.

```sh
latency-fingerprint ingest-pixelated-run --bundle capture.tar --context context.json \
  --phase baseline --output passive-run.json
```

The current run and inspection commands read the retained comparison identity directly
from the validated native manifest. Supplying an explicit comparison ID still verifies it
for older callers. A separate manually entered ID is no longer needed.

Method 1.3.0 uses the native recording-start event, six half-open 10-second
windows, 9–11 valid rows per source per window, at least 60 per source in the
full run and no inter-sample or run-edge gap exceeding 1.5 seconds. Captured UTC
times remain unchanged; elapsed coordinates are derived from the common event
start. Each measurement summary records the actual observed source span;
counter rates use actual interval durations, never pretend those intervals span
the entire nominal window, and do not count intervals crossing cut lines.
Incomplete scoring metrics, unavailable source rows and invalid producer
captures are rejected. The completion event may follow the fixed end while the
last in-flight read is drained, but no samples outside the minute enter the run.
Registry 2.1.0 changes only the RTP estimated packet-loss rate and audit total. RFC 3550 section 6.4.1 defines cumulative loss as expected minus received, including late arrivals; it is not monotonic. Within each observed source span, sum signed adjacent differences and take max(0, net change) before calculating the rate. This preserves recovery corrections as signed audit intervals, retains source gaps and rejects ordinary counter resets. Prior derived observations must be re-ingested from their original TAR under the same registry before comparison. This is a net estimated loss metric, not a direct count of packets dropped by the relay.

This is a distinct versioned measurement method, not interchangeable with
exact-anchor or source-local whole-phase observations.
