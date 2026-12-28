# Historical latency-fingerprinting architecture

This earlier intervention design is preserved for reference. Use the [passive pipeline](README.md) for current work. The historical package paths, schemas, CLI commands and bridges described below are not installed or supported by the current runtime; see the [archive guide](../legacy/README.md) for reproduction.

The project separates a Python offline research core from the Pixelated
TypeScript/Node, browser and camera runtime. Records and versioned bundles form
the integration boundary.

## Responsibilities

Pixelated owns telemetry collection, game/session lifecycle, Electron/Docker
orchestration, runtime settings, bounded scenario actions and artifact export.
The Python core owns contract validation, measurement aggregation, response
derivation, normalization, fingerprint repositories, matching and offline
experiment inspection.

The core analyzes recorded interventions; it does not execute them against a
live engine. Per-frame decisions belong in the capture/GStreamer process rather
than a slow external Python controller.

## Data flow

```text
Pixelated or synthetic source
  -> versioned raw bundle / observation windows
  -> validated source samples and registered aggregation
  -> comparable degraded + relief windows + intervention
  -> analytical response and explicit normalization policy
  -> compatible stored fingerprints
  -> interpretable match or unknown
```

P0 uses its frozen observation-v1 feature configuration. The additive v2 path
binds observation records to a canonical metric registry and an explicit approved
feature policy. Neither path silently changes the other's metric meanings.

## Measurement and matching layers

- `measurement/` defines the 31-output registry, gauge/counter aggregation and
  unavailable stage-timing declarations.
- `adapters/` validates Pixelated archives, CSVs, identity and clocks, then adopts
  source samples and observation records.
- `models/` contains shared foundations and current strict versioned records,
  and re-exports supported P0 models for public import compatibility. Generated JSON Schemas check shape;
  Python validators also enforce cross-field and numerical consistency.
- `legacy/src/latency_fingerprinting/probe/analytical/` contains the retired v2
  probe analyzer. Its historical import path and replay commands remain supported.
  The frozen policy required by calibration validation lives in
  `models/analytical_policy_release.py`; passive matching lives in `profile_matching/`.
- `legacy/src/latency_fingerprinting/probe/live_probes/` preserves the historical
  live-probe evidence models, inspection commands, and study replay. It retains
  its original import path for CLI and schema compatibility.
- `legacy/src/latency_fingerprinting/p0/` contains the original comparability,
  normalization, repository, pipeline and matcher. The main package's `p0/` holds
  only a source-checkout import bridge; wheels ship the implementation under its
  existing namespace. See the [legacy guide](../legacy/README.md).

P0 regression inputs live under `legacy/fixtures/p0/`, and its three generated schemas
live under `legacy/schemas/p0/`. The original recorded runs and their processing guide
live under `legacy/experiments/p0/`. Current fixture families and schemas retain their own
versioned contracts outside those directories. See the
[fixture inventory](../fixtures/README.md) and [schema inventory](../schemas/README.md).

P0 module imports use `latency_fingerprinting.p0`, such as
`latency_fingerprinting.p0.pipeline` and `latency_fingerprinting.p0.matching`.
The public `latency_fingerprinting.models` facade and
`latency_fingerprinting.adapters.ingest_pixelated_bundle` remain available.
Shared context identity, strict model primitives, generic normalization math,
JSON I/O and raw bundle validators remain outside P0 because current stages use
them too. Contract version numbers describe individual formats: a `v1` metric
registry or policy is not automatically a P0 implementation.

See the [registry](../legacy/docs/pre-passive/measurement/CANONICAL_REGISTRY.md),
[observation contract](../legacy/docs/pre-passive/measurement/OBSERVATION_V2_CONTRACT.md),
[analytical contract](../legacy/docs/pre-passive/analysis/N3_ANALYTICAL_CONTRACT.md) and
[matching guide](../legacy/docs/pre-passive/analysis/N3_MATCHING.md).

## Stage observability

Pixelated's opt-in host probes collect capture output, queue entry/exit and encoder
input/output. Browser collectors record presentation and callback endpoints.
This core validates trace bundles and reconstructs same-lifetime timing.

Pairs stay within one stream, epoch, clock and exact frame association. Independent
producer clocks are unsynchronized. Unsupported boundaries, missing endpoints,
negative durations, sampling and loss stay explicit. No export or core call runs
inside frame callbacks. N2 stage timing remains unavailable; standalone N4 traces
are not silently promoted into N3 features.

See the [trace contract](../legacy/docs/pre-passive/observability/N4_TRACE_CONTRACT.md),
[adoption guide](../legacy/docs/pre-passive/observability/N4_TRACE_ADOPTION.md) and
[timing reconstruction](../legacy/docs/pre-passive/observability/N4_TIMING_RECONSTRUCTION.md).

## Scenario experiments

The producer harness runs six-phase bounded experiments under a private ownership
lease. It captures counters and fresh phase recordings, applies supported CPU or
capture-pacing actions, and records cleanup outcomes. The detached inspector
verifies exact artifact membership, hashes, ownership and effect arithmetic.

An action starting does not establish a measured effect. Hashes and declared source
IDs do not prove scientific independence or causality. See the
[experiment contract](../legacy/docs/pre-passive/scenarios/N5_EXPERIMENT_CONTRACT.md),
[lifecycle](../legacy/docs/pre-passive/scenarios/N5_RUN_LIFECYCLE.md) and
[campaign workflow](../legacy/docs/pre-passive/scenarios/N5_CAMPAIGN_WORKFLOW.md).

## Calibration and profiles

N6 inspects linked evidence, connected source groups and frozen split assignments.
N7 fits training-only group medians and raw-MAD profiles, retaining exclusions and
explicit immutable lifecycle revisions. Supported profiles remain provisional.
See [calibration inspection](../legacy/docs/pre-passive/calibration/N6_INSPECTION.md) and
profile building (historical `docs/profiles/N7_COMMANDS.md` at commit `ac7d41f`).

The additive [N8 matching method](../legacy/docs/pre-passive/profile_matching/N8_MATCH_CONTRACT.md) specifies
offline label comparisons on a shared feature mask and whole-source-group refits
for evaluation. [Standalone N8 models](../legacy/docs/pre-passive/profile_matching/N8_MODELS.md) reconstruct
retained scoring/evaluation declarations. Linked N8 operations (historical `docs/profile_matching/N8_COMMANDS.md` at commit `ac7d41f`)
share one N6 inspection for fresh training verification and query extraction.
Existing point-fingerprint matching keeps its separate behavior.

The [N9 passive-gating design](../legacy/docs/pre-passive/passive_gating/N9_PASSIVE_CONTRACT.md) separates
healthy training-group FPS baselines from a single declared elapsed replay stream.
It implements persistence, recovery, explicit stale ticks and bounded offline probe
proposals. Current N2 elapsed time is wall-clock-derived and has no monotonic
guarantee. [Immutable N9 models and pure operations](../legacy/docs/pre-passive/passive_gating/N9_MODELS.md)
reconstruct retained N6/N2 declarations. Linked operations (historical `docs/passive_gating/N9_COMMANDS.md` at commit `ac7d41f`)
use one N6 inspection to rebuild the exact baseline and verify source-extracted
queries. Dedicated commands protect inputs and write private atomic output. The
frozen N9 corpus (historical `docs/passive_gating/N9_FIXTURES.md` at commit `ac7d41f`) verifies complete independent
results and original source bytes in both CI Python jobs and the installed wheel.
The [N10 forensic evidence root](../legacy/docs/pre-passive/live_probes/N10_MODELS.md) adds immutable,
content-bound declarations and pure counter/setting inspection. It retains partial
outcomes and unverified receiver/quality state without live authority.
Live producer control remains outside the implemented boundary. The
[N10 capability inventory](../legacy/docs/pre-passive/live_probes/N10_CAPABILITY_INVENTORY.md) separates
read-only target property metadata from live application/restoration proof.

## File and numeric boundaries

Public JSON readers reject duplicate keys, nonfinite numbers, excessive nesting,
invalid UTF-8 and oversized input. Bundle readers bound compressed/expanded bytes,
members and CSV rows, reject unsafe links and paths, and cross-check identity and
clock alignment. Fingerprint loading bounds directory depth and entry count.
Arithmetic is checked after derivation as well as at ingestion so finite inputs
cannot silently become infinite or unusable scores.

## Repository layout

```text
docs/                       Contracts, API guides and reusable workflows
src/latency_fingerprinting/  Models, adapters, measurement and analysis
schemas/                    Generated schemas and canonical registry
fixtures/                   Versioned synthetic inputs and expected results
experiments/                Sanitized recorded experiments and processing tools
tests/                      Unit, integration, reproduction and packaging checks
```

Python 3.11+ and Pydantic provide the offline model/analysis layer. The CLI uses
standard-library argparse. Runtime dependencies and development tools are declared
in `pyproject.toml`; virtual environments and private raw captures are ignored.

## Intended extensions and limits

![Target system architecture](diagrams/latency-fingerprinting-architecture.png)

The diagram includes intended diagnosis/control and deadline-scheduling extensions.
Live probe planning, autonomous corrective actions, outcome-based learning,
mixed-cause inference and calibrated probabilities are not implemented by the
current offline matcher. Match strength is an engineering similarity measure.
The camera currently applies stream profiles at launch; paired-run relief does
not imply safe live encoder mutation or rollback.
