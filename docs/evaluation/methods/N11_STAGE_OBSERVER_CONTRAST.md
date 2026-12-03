# Stage-observer contrast diagnostic

`n11-stage-observer-contrast-1.0.0` inspects four unchanged-cadence engineering
cases in OFF/ON, ON/OFF order. Only the N4 stage recorder and its five probes vary;
native counter reads and receiver observations stay enabled in both arms.
This is a separate diagnostic, not a relaxed compatibility gate.

```sh
latency-fingerprint inspect-stage-observer-case \
  --report /absolute/slot-1.json --output /absolute/slot-1-inspection.json
latency-fingerprint inspect-stage-observer-study \
  --directory /absolute/study-output --output /absolute/study-summary.json
```

The [producer procedure](../../../../Pixelated-Studio-Edition/docs/research/n11/stage-observer-contrast.md)
defines the explicit opt-in and fixed schedule. The case inspector verifies the
actual worker receipts, source generations, time namespace, stage-probe count,
unchanged settings, zero requests/reservations, raw read brackets and cleanup.
OFF requires a closed disabled receipt with zero stage probes and no trace. ON
requires the unchanged typed N4 trace, nominal collection and window evidence.
OFF's stage measurements remain unavailable; they never become zero delays.
Low ON pair counts are reported as insufficient support, not a stage acceptance.
Positive native progress with no ON window stage evidence is rejected.

The common native/browser health checks retain their original criteria. A valid
low-FPS/freeze outcome is `state=available`, `shared_health=not_met`, and remains
in the diagnostic. Missing or contradictory evidence raises an error. Complete
measured zero counter differences remain zero; a zero baseline makes normalized
decline unavailable. The old `inspect-cadence-compatibility` entry point retains
its mandatory stage evidence and acceptance semantics.

For each viewer, exact conservative encoded-counter read bounds determine
baseline and late rates. Decline bounds are `[1-Lhi/Blo, 1-Llo/Bhi]`; each case
uses the predeclared maximum across its two viewers. Each pair reports ON minus
OFF with conservative interval subtraction. Exact rational numerators and
denominators use decimal strings to preserve cross-language precision; floats
are presentation only. These intervals represent read-bracket uncertainty,
not statistical confidence. No favorable peer, phase or pair is selected later.

Study inspection binds plan/review/index bytes, order, exclusions, per-case raw
hashes and source context; it recomputes every available case instead of trusting
stored inspections. Reused worker generations and context drift are rejected.
Partial ledgers retain all four planned slots. Complete pairs are reported even
if the other pair is unavailable. Direction is descriptive; it is not a fit,
accuracy score, N6 label, independence claim or production qualification.

Raw native samples retain per-process CPU/RSS for secondary analysis. Browser
clocks remain separate. Stage OFF does not disable the shared observations, so
a null contrast cannot exclude overhead common to both arms. Both APIs fix
`live_authority=false` and `scientific_acceptance=false`. CLI inputs are bounded
and no-follow; protected raw inputs and existing outputs survive failed checks.
