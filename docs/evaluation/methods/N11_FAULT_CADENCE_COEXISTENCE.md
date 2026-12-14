# Owned fault/action coexistence

`n11-owned-fault-cadence-binding-v1` is a fixture engineering method. It asks whether
an owned pressure/pacing mechanism remains observed while the existing N10 cadence
operation and restoration complete. It does not qualify fault effects, establish
relief benefit, assign N6 truth or change healthy compatibility requirements.

```sh
latency-fingerprint inspect-fault-cadence --report /absolute/raw.json \
  --output /absolute/inspection.json
```

The raw report must retain the v2 unchanged/action schedule, both workers' native
read observations and exact generation/namespace-bound stage traces, browser
windows/continuity, action result/budget, complete worker and host cleanup, and one
`n11_fault_cadence_result` sidecar. The original schedule/settings/ownership and
five-second request/seven-second reservation remain mandatory. The normal healthy
and observer-contrast entry points keep their original meanings and reject this
fault envelope. The fault inspector is read-only, bounded and uses atomic output;
an invalid input cannot overwrite the raw report or an existing output.

The sidecar binds to the same host monotonic origin and Linux time namespace as
the stage receipts. It retains12–192 bounded mechanism reads in original order,
with read intervals, an observed timestamp no more than300ms old, and consecutive
read endpoints at most500ms apart. No browser/native clock alignment is inferred.
All three windows require at least four distinct mechanism observation timestamps,
coverage from before the window start through at least300ms before its end, and a
generation-bound phase witness within the window or250ms before its start.
These are bounded sampled observations, not proof of uninterrupted hidden state.

Pressure requires exactly one active owned worker, nondecreasing CPU counters,
positive observed CPU advancement within every window, phase witness counters
bracketed by adjacent retained CPU reads and independently clean fault ownership.
A clean cadence journal cannot substitute for the fault lease. Pacing requires
50000µs readback, no expiry/failure, monotone state sequence with unchanged cached
reads, exact worker acknowledgement of all phases and verified restoration on
both the affected worker and its idle sibling. Missing evidence is rejected.

The inspector returns `state=available`, `coexistence=verified` only with at least
30 exact same-frame stage pairs per peer/window; otherwise coexistence reports
`insufficient_stage_support`. It preserves `health_screen=met|not_met` separately:
valid low rates/freezes remain visible. Faults stay active through cadence
restoration and are removed afterward, so the restored window is not a post-fault
recovery-effect measurement. Local stage delay is not physical capture latency.

Every result fixes `impairment_qualified=false`, `scientific_acceptance=false` and
`live_authority=false`. No N5 duration/effect threshold is weakened or transferred.
Fresh source-specific fault qualification and any diagnostic study need separate
scope, evidence and prospective collection decisions. Four correlated engineering
cases cannot supply independent support groups or finish N11.
