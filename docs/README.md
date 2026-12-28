# Passive diagnosis architecture

The collector and analyzer have different responsibilities. Pixelated selects
one controlled condition, checks the actuator and saves the unmodified TAR,
witness files and release receipt. The offline analyzer has no runtime control
channel. It compares the observed signature of one independent playback run
against profiles. A provisional match expresses similarity and cannot establish
that an actuator caused a symptom.

1. Review the case, image, actuator witnesses, release receipt and capture
   identity separately. Never feed those labels or physical witnesses into
   the distance calculation. Qualification and synthetic outputs stay separate.
2. Follow the [CLI procedure](../README.md#fixed-60-second-passive-acquisition).
   Check recording events and three source clocks, then validate same-stream
   packet continuity before splitting rows into six half-open windows. Within
   each window all thirteen scoring metrics must be complete. Extra diagnostic
   measurements remain available for audit.
3. Keep the six windows together. A run contributes a median per feature.
   Reconstruct independence groups from session, run, source hash, derivation
   and declared operator links. Do not split a connected group across roles.
   Require external review of labels and independence. See the
   [planned dataset check](../experiments/README.md).
4. Fit training groups within a compatibility partition. Keep different
   testbeds, browser modes and incompatible methods in separate groups.
   Freeze the split and profile revision before final-test scoring. Check
   the common feature inventory and retain abstentions and exclusions.

## Experiment results

See [experiment results](experiment_results.md) for the frozen seven-condition
study, cohort roles, method comparison, cross-layer ablation and limitations.
The completed qualification evidence uses 84 calibration and 28 evaluation
captures. The top-level README and original 35 + 21 collection-plan checker
remain as frozen, hash-bound procedure references; that plan does not
describe or validate the larger completed cohort. Earlier archived studies
are not validation of the current method, and the controlled qualification
results do not establish generalization.

## Earlier designs and evidence

- [Architecture](architecture.md) and [diagram](diagrams/latency-fingerprinting-architecture.png): historical design references only.
- [Historical research and design documents](../legacy/docs/pre-passive/): previous methods, experiment write-ups, measurement rules, and their limitations.
- [Recorded experimental evidence](../legacy/experiments/pre-passive/): earlier recorded studies and the failed probe approach.

Independent arithmetic and metric expectations used by active tests are retained under
`tests/data/design_vectors/`. The active source and current schemas are the authority
for current behavior for the passive method.
