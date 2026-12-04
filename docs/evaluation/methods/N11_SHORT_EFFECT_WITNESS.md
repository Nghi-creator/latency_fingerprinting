# Short owned-effect engineering witness

`n11-owned-short-effect-witness-1.0.0` is a separately versioned off/on/off method.
The fixed order is control,one-worker CPU pressure,50000µs pre-encoder pacing,
control. It preserves the earlier coexistence/healthy methods and legacy N5/N6
requirements. It is an engineering go/no-go,with no fitting or diagnosis labels.

```sh
latency-fingerprint inspect-short-effect-case --report /absolute/raw.json \
  --output /absolute/case-inspection.json
latency-fingerprint inspect-short-effect-study --directory /absolute/acquisition \
  --output /absolute/study-inspection.json
```

Input/output custody is bounded and read-only,with atomic output. Raw reports and
plan/review/index/per-case files cannot be overwritten by their inspection. Study
inspection re-reads hash-bound raw cases,checks their planned order,exact context
and distinct generations,and retains all four planned slots including failures and
unstarted suffixes. Incomplete studies have no qualified comparison. Stored case
inspection files are not scientific inputs.

Both workers must retain the existing source/capture/namespace/trace ownership,
actual bracketed encoded reads and three native/browser windows. The source is
30FPS throughout,with no cadence action or journal. A generation-bound sidecar
records explicit idle/active/stopped mechanism state and the6s/11s transitions.
Acknowledgements must arrive within500ms and settle at least500ms before the
degraded/recovery window. State observations are at most300ms old;consecutive
host read endpoints at most500ms apart. Each phase requires four distinct state
reads and existing>=1.5s conservative native read support plus>=30 exact same-frame
stage pairs per peer. Missing off state is rejected;it is not filled with zero.

Decisions use exact rational native-rate bounds;display floats do not select an
outcome. Let baseline,during,recovery rate intervals be B,D,R. Decline bounds are
`[1-D_hi/B_lo,1-D_lo/B_hi]`;recovery bounds are `[R_lo/B_hi,R_hi/B_lo]`.
A zero baseline leaves these ratios unavailable. Read brackets are measurement
bounds,not statistical confidence intervals. All sibling data remain visible and
are never substituted for an unavailable target.

Both controls require baseline lower rate>=27FPS,decline upper bound<5% and recovery
lower ratio>=95%. If either valid control is unstable,both effect comparisons are
`unavailable_control`. They are not retried. For each fault,require baseline>=27,
recovery>=95%,own decline lower bound>=5%,and excess-decline lower bound>=5percentage
points relative to the larger control-decline upper bound. The reported excess
interval subtracts both corresponding extremes of the maximum-control interval.

CPU additionally requires one exact owned worker with nondecreasing physically
bounded CPU clocks and a conservative degraded-window CPU lower bound>=50% of ONE
core. Zero measured CPU remains a valid negative;missing active CPU or an impossible
counter is rejected. Idle/removed CPU is explicitly null/inapplicable. Pacing
requires50000µs activation,all recovered idle readbacks,median degraded local stage
interval>=40ms and>=40ms above baseline,and recovery median<=baseline+10ms. Fault
ownership cleanup remains independent of the absent cadence journal.

A completed comparison returns `engineered_effect_supported` or `valid_negative`.
It always keeps `impairment_qualified=false`, `scientific_acceptance=false` and
`live_authority=false`. Four correlated cases do not create independent groups,
control exact workload content,establish population confidence,show physical
capture latency or demonstrate added information beyond passive observation.

These2.5s windows do not meet legacy N5's>=30s phases or automatically supply its
export/source binding,N2 inputs or confirmed N6 label review. The supported claim
is the named owned engineering effect under this source/context. A valid negative
CPU result calls for deferring that claim on this source,not automatically changing
load,allocation,game complexity or thresholds. Any next method or collection needs
its own reviewed question and scope.
