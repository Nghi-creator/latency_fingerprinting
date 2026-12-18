# Passive sender-stage comparison

`match-passive-stages QUERY --model LOCKED_PROFILES` accepts a JSON object with
only `passive_vector`: two median durations in milliseconds, in this order:

1. The game's first draw operation to frame publication.
2. A captured buffer's arrival at the capture observation point to encoder input.

The two durations are collected in the controlled sender fixture. This command
does not acquire timings itself. It does not take a test label, injected delay,
frame marker, or active probe trace. The profile's `features` order must match
the command's feature names. The `profiles` object supplies calibration centers
for `game`, `capture` and `normal`; `scale` supplies two positive scales.

The shared passive distance is the mean of scaled absolute feature gaps, not
Euclidean distance. This policy requires both timings, then accepts a winner only
if its distance is at most `max_fit_distance` and its lead over the runner-up is
at least `min_runner_up_gap`. Otherwise `accepted` is null. Freeze the model
and limits before collecting held-out runs. Both passive experiment commands use
the same 0.4 fit limit and 0.2 runner-up margin with no distance clipping.
They consume different feature schemas.

The general `match-profiles` and `evaluate-profiles` commands default to profile
policy 1.2.0. Once evidence and profiles qualify, they score any nonempty
intersection of shared supported features, with no 17-of-22 or 75% matching
gate. They retain the 0.4 fit limit, 0.2 runner-up margin, and profile
normalization. No shared measurements or no competing label still yields
unknown. N6 evidence and N7 profile eligibility are unchanged.
Use `show-passive-profile-policy` to export the current policy. Explicit
historical policies 1.0.0 and 1.1.0 retain their original coverage gates.

An experiment-only timing vector is not a general matcher input. Evidence must
meet the general matcher's measurement and coverage contract before a result can
be reported as a general matcher validation.
