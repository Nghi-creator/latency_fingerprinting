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
2. Reserve five independent training runs and three final-test runs for each
   condition. See the [collection plan](experiments/README.md) for the 35 + 21
   slots, provenance requirements and the pre-fit check. Current JSON contracts
   are in [schemas](schemas/).
3. Inspect the dataset, fit profiles on training groups and score separate
   held-out runs. For an already assembled dataset:

```sh
python experiments/plan.py --check-dataset DATASET
latency-fingerprint inspect-calibration --directory DATASET --output report.json
latency-fingerprint show-passive-profile-policy > profile-policy.json
latency-fingerprint build-profiles --directory DATASET --policy profile-policy.json --output snapshot.json
latency-fingerprint match-profiles --directory DATASET --snapshot snapshot.json --query-entry-id ENTRY --require-all-scoring --output match.json
latency-fingerprint evaluate-profiles --directory DATASET --snapshot snapshot.json --mode final_test --require-all-scoring --output evaluation.json
```

The training policy comes from `show-passive-profile-policy`. Use
`show-passive-match-policy` for the separate policy consumed by the optional
`--policy` argument of the matching and evaluation commands. Profile policy 2.3.0
requires thirteen scoring features. Re-export policy and rebuild snapshots when upgrading;
preserve prior results and use fresh output paths.

Match policy 2.5.0 requires a best distance at most 10.0 and an absolute
runner-up gap of at least 0.15 (second distance minus best). Equality passes both.
There is no novelty veto. The thirteen scoring metrics include game process RSS.

Every run retains all 22 measurement slots. Each named scoring metric must
be supported, complete and valued in every window. Reports list missing scoring
metrics in policy order. The total measured count is descriptive. Missing
diagnostic values cannot disqualify a run or replace a missing scoring value.
Source integrity, window validity, provenance and independence still apply.
Each of the 13 named scoring metrics needs at least five contributing independent
groups and 80% availability. A valid zero MAD remains supported. The snapshot's
active count and coverage describe supported measurements across all 22.
Neither gates profile eligibility. Diagnostic variability never enters distance.

For each scoring metric, share the median of strictly positive raw MADs across
compatible prequalified profiles. If all MADs are zero, exact agreement contributes
zero and disagreement contributes one. Distances average all thirteen terms equally.
For each compatible condition, compare the query with every independent training
group's complete median vector and retain the smallest whole-vector distance.
The stored condition median and raw MAD remain available for scale calculation.
Ties among training groups use their identifier; the runner-up is a different
condition, not another run of the winning condition. Results identify the
selected training group. The nearest-group alternative remains provisional.
Missing measurements still prevent a partial score. The strict flag refuses incomplete
scoring. Game RSS is provisional: its repeatability was observed in a fixed-order
testbed; broader conditions need independent validation.

Use `latency-fingerprint --help` and each command's `--help` for the current inputs.
The passive pipeline has software-test verification; the historical research
results are not empirical validation of the current seven-condition method.

## Repository

- [src](src/latency_fingerprinting/): active measurement, calibration, profiles and matching
- [schemas](schemas/): exported current data contracts
- [tests](tests/) and [fixtures](fixtures/): current regression coverage
- [experiments](experiments/): current-method recorded evidence, as it is collected
- [docs](docs/): current architecture and historical design references
- [legacy](legacy/): previous experiments, method history and preserved findings

Run `python -m pytest` for the active tests. Archived methods are not installed or
imported by the current pipeline.


### Fixed 60-second passive acquisition

Use `inspect-pixelated-run` to inspect the recording event and per-source counts.
The `fixed_recording_coverage` section checks timing and availability.
Require `fixed_run_ingestible: true` for the strict measurement check. This also
validates packet evidence, completion and all scoring summaries. Exact-anchor
fields apply only to the older exact-window adapter. For normal playback use
`baseline`, and for each fault use `degraded`.

```sh
latency-fingerprint inspect-pixelated-run --bundle capture.tar --context context.json \
  --phase baseline --output preflight.json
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
