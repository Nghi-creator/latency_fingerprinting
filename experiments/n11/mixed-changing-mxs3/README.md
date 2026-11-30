# N11 mixed/changing fixture experiment: mxs3

**Completed 30 November 2026.** All 30 planned acquisitions verified: 18 calibration
captures, followed by 12 held-out queries. All six calibration folds and eighteen
certificates passed; the fit was frozen before the first query. No acquisition
failed, no slot remained unstarted, and no case was retried or replaced.

| Held-out fixture recipe | Verified / planned | Recorded outcome |
| --- | ---: | --- |
| Matched single-condition controls | 3 / 3 | 3 correct, 0 incorrect |
| Simultaneous owned delay + CPU pressure | 3 / 3 | 2 CPU-pressure predictions, 1 abstention |
| Delay-to-pressure | 3 / 3 | 3 structural changing-pair rejections |
| Pressure-to-delay | 3 / 3 | 3 structural changing-pair rejections |

The mixture abstention exceeded its fitted condition radius and remains in the
planned denominator. Mixtures have no single-condition accuracy target: a CPU
prediction is descriptive, not proof that the method diagnosed both injections.
Changing pairs were rejected by their declared stability structure, before any
numerical comparison. This does not demonstrate blind change detection. These
different outcomes must not be combined into one accuracy or abstention rate.

## Design and recorded verification

The contained Frozen-Bubble/Linux source supplied six complete calibration blocks
of no injection, owned identity delay and owned CPU pressure, covering all six
orders. Later queries comprised three matched controls, three simultaneous mixtures
and six transitions. A mixture used actual simultaneous owned injections in one
source, not averaged traces. Queries did not supply a condition label to numerical
scoring. Thresholds were not tuned from query outcomes. Any acquisition/source
failure would have stopped the remaining suffix; unavailable calibration would
have left all twelve queries unstarted.

The changed producer had first passed a separate four-case native engineering
pilot. Its terminal receiver drain stops new browser reports, waits for the last
relay receipt and retains the exact native sequence before disconnecting. The
drain fits inside the existing observer/container budgets. The study used a fresh
source-matched fit; no earlier source's calibration was reused.

Private original-file replay reproduced the frozen calibration and all twelve
prediction files **byte for byte**. All 3,315 receiver reports had exact native
joins, including each terminal sequence. All thirty scenes/workers closed, camera
exit codes were zero, no peers remained, and the final Docker check was empty.
Frozen/current source, dependency and revision checks passed. Collection took
879.340 seconds. All 1,048 earlier reserved IDs were excluded; the closed ledger
contains 1,078 IDs. Earlier failures remain separate and unpooled.

This is **one correlated host session, zero independent support groups**. It
completes the scoped same-session mixed/changing fixture experiment. Cross-session
transfer and broader N11 acceptance remain open. It does not establish general
fault diagnosis, physical capture latency, media degradation caused by CPU pressure,
or probe utility. The owned identity delay is not a capture-latency measurement.

## Published files and verification

- [protocol.json](protocol.json): complete ordered allocation and stopping rules.
- [calibration.json](calibration.json): all six fold/certificate outcomes and frozen-fit identity.
- [outcomes.json](outcomes.json): every held-out decision, reason and original-file hashes.
- [verification.json](verification.json): sanitized original custody and private replay/cleanup summary.
- [provenance.json](provenance.json): source, revision, fit and private-archive identities; redaction boundaries.
- [history.json](history.json): all seven physical-challenge pilots and both attempted formal predecessors.
- [checksums.json](checksums.json): SHA-256 inventory of these files and the verifier.

From the repository root, with Python 3.11 or later and no dependencies:

```sh
python experiments/n11/mixed-changing-mxs3/verify_results.py
```

An absolute script path works from another directory. This checks file integrity,
ordered allocation, fold coverage, query membership, outcome tallies, reported
receipt identities and historical denominators. **It does not replay private raw
telemetry, refit calibration or independently verify the recorded native checks.**
Sanitized JSON views cannot reproduce the hashes of their private originals.
Checksums establish internal consistency, not authorship or authentic fault labels.
Raw telemetry, machine paths, network topology and runtime peer/process identities
are not included. Source revisions identify the recorded checkouts, including
their frozen uncommitted bytes through the source manifest; later commits or
current files must not be assumed to match that historical source.

## Earlier outcomes remain visible

The first formal cohort, mxs1, stopped during its first healthy reference window:
0 verified, 1 failed/uncertain, 29 unstarted. VPN routing was a plausible contributor
to ICE startup failure, not a proven initiating cause.

The second, mxs2, passed calibration and verified five queries before query six
failed strict receiver delivery: 110 browser/relay reports versus 109 native
receipts. Totals were 23 verified, 1 failed/uncertain, 6 unstarted. The missing
receipt was not trimmed away or inferred; the cohort and its old-source fit stayed
closed. A separately qualified terminal-drain repair preceded mxs3. See
[history.json](history.json) for engineering pilots and original terminal hashes.

The earlier [fixed-condition baseline](../receiver-ack-baseline-v1/README.md)
remains a separate result (15 correct, 3 abstentions, 0 incorrect across 18 held-out
queries). Neither its observations nor the earlier failed physical-challenge
cohorts are pooled with mxs3. The history here covers this source's development
lineage, not every earlier N11 experiment.
