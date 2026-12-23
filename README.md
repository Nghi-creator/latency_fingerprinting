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
