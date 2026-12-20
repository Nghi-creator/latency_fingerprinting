# Latency Fingerprinting

A Python research core for diagnosing latency from passive telemetry. Pixelated
Studio Edition is the telemetry producer and testbed. The primary workflow
compares recorded browser observations to calibrated fingerprints and can
abstain when the evidence is too close. It does not change bitrate, frame rate,
or the network. Scores are similarities, not probabilities or causal proof.

Earlier perturbation-response contracts and evidence readers remain available to
reproduce historical work. The active offline evaluation runners are separate in the
[probe archive](experiments/n11/archived_probes/README.md), not part of the
installed matcher or the primary workflow.

## Install

Python 3.11 or newer is required.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

## Quick start

Fit separate passive examples, then score a held-out browser observation:

```sh
latency-fingerprint fit-passive-queue \
  --queue queue-1.json --queue queue-2.json \
  --variable delay-1.json --variable delay-2.json > passive-model.json
latency-fingerprint match-passive-queue baseline.json --model passive-model.json
```

Input is one JSON object per observation with ordinary `browser_samples` and
optional `video_frame_timing`. See the [passive matcher guide](docs/analysis/PASSIVE_QUEUE_MATCHING.md).

To reproduce earlier paired evidence offline:

```sh
latency-fingerprint validate fixtures/observation-v2/synthetic-pair.json
latency-fingerprint build-response-v2 \
  --observation fixtures/observation-v2/synthetic-pair.json \
  --policy docs/analysis/N3_FEATURE_POLICY_SPEC.json
```

See the [v2 command guide](docs/analysis/N3_COMMANDS.md) for reference creation
and matching, and the [legacy guide](legacy/README.md) for P0 commands and inputs.

Output is command-specific: the validation and matching examples above emit
JSON to stdout; calibration, profile and passive-gate commands write artifacts
through required `--output` paths. Diagnostics go to stderr. Use
`latency-fingerprint --help` and the command guides for exact output behavior.

## Interim research results

The [frozen-fit later-session experiment](experiments/n11/physical-transfer-pxt1/README.md)
completed all 18 queries: **13 correct, 5 abstentions, 0 incorrect**. It reused the
unchanged mxs3 fit across three same-day sleep/wake resumptions on one host/boot.
The scoped transfer experiment is complete; independently validated support and
broad diagnosis acceptance remain open.

The [mixed/changing fixture experiment](experiments/n11/mixed-changing-mxs3/README.md)
completed all 30 captures: calibration passed, the three held-out controls were
correct, mixtures yielded two CPU-pressure predictions and one abstention, and
six changing pairs structurally rejected before numerical comparison. The bundle
retains all twelve query outcomes, earlier failures and public consistency checks.
This is one correlated session; later-session transfer is reported separately above. Mixture
decisions and structural rejections do not establish general fault diagnosis.

The [completed offline fixture study](experiments/n11/receiver-ack-baseline-v1/README.md)
records 36 acquisitions and 18 held-out decisions: **15 correct, 3 abstentions,
0 incorrect**. It is a single correlated host session, with raw evidence retained
privately and broader evaluation acceptance still open. The sanitized bundle includes
all query outcomes, limitations, relevant earlier failures and a public verifier.

## Documentation

Start with the [documentation index](docs/README.md) and
[architecture](docs/ARCHITECTURE.md).

- [Legacy P0 guide](legacy/README.md) indexes the maintained compatibility path,
  original contracts, fixtures and recorded experiments.
- [Metric registry](docs/measurement/CANONICAL_REGISTRY.md) and
  [observation-v2 adoption](docs/measurement/OBSERVATION_V2_ADOPTION.md) describe
  versioned raw measurement semantics.
- [Analytical v2 contract](docs/analysis/N3_ANALYTICAL_CONTRACT.md) and
  [commands](docs/analysis/N3_COMMANDS.md) describe explicit feature policies,
  response construction and separate v2 matching.
- [Stage traces](docs/observability/N4_TRACE_CONTRACT.md) describe bounded host and
  browser instrumentation, clocks, loss and same-lifetime timing reconstruction.
- [Scenario contracts](docs/scenarios/N5_EXPERIMENT_CONTRACT.md) and
  [campaign workflow](docs/scenarios/N5_CAMPAIGN_WORKFLOW.md) describe experiment
  bundles and detached effect/cleanup verification.
- [Calibration inspection](docs/calibration/N6_INSPECTION.md) verifies linked
  source evidence, labels, independent splits and retained eligibility decisions.
- [Robust profiles](docs/profiles/N7_COMMANDS.md) fit labelled training
  responses with explicit immutable lifecycle revisions.
- [Profile matching and evaluation](docs/profile_matching/N8_COMMANDS.md) compare
  held-out evidence and evaluate whole-source-group refits.
- [Passive gating](docs/passive_gating/N9_COMMANDS.md) fits healthy FPS baselines
  and replays degradation, recovery, stale evidence and bounded probe proposals.
- [Fixture inventory and maintenance](fixtures/README.md) explains the regression
  families, release pins and why complete retained outcomes are stored.
- [Recorded experiments](experiments/README.md) retains current evidence;
  original P0 runs and their processing guide are indexed under `legacy/`.
- [Offline study evaluation](docs/evaluation/study/N11_OFFLINE_EVALUATION.md) links
  verified sources and retains planned failures, with
  [exact-anchor windows](docs/evaluation/measurement/N11_RAW_WINDOWS.md) for same-source replay.
- [Live-probe evidence](docs/live_probes/N10_MODELS.md) validates immutable offline
  declarations and reconstructs counter/setting observations while retaining
  unqualified capability and unverified receiver continuity.

P0 and v2 are separate contracts and matching paths. Existing cumulative means and
proxies are not direct stage latency measurements. The core does not run live
probes or autonomous recovery, and the supplied experiments do not establish
cause discrimination, recovery benefit or cross-context generalization.

The original implementation and artifacts live under [legacy/](legacy/README.md).
Public P0 imports and commands remain compatible; current/shared contracts stay
in the main package.

## Development checks

```sh
python -m pytest --cov=latency_fingerprinting --cov-branch --cov-fail-under=85
ruff check .
ruff format --check .
latency-fingerprint export-schemas --output schemas --check
```

The [testing guide](docs/measurement/QUALITY_GATES.md) covers fixture reproduction,
registry checks, packaging and cross-repository integration.
