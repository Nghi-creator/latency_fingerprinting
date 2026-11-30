# Physical challenge replay

Run from the core repository after installing its Python dependencies and the
producer's Node dependencies:

```sh
.venv/bin/python -m experiments.n11.physical_challenges.qualify \
  --case-directory "$CASE_DIRECTORY" --producer "$PRODUCER_REPOSITORY" \
  --output "$NEW_REPORT_PATH"
```

This reads the original acquisition, plan, raw export and exclusion files. It
replays custody, commands/references, delivery and measurement windows, verifies
both frozen and current producer source files, and invokes the actual producer
media-v2 inspector on temporary copies of the same original bytes. The producer
also recomputes its complete source inventory and native software identity before
and after media inspection. Sources and originals are checked again afterward.
Saved inspection reports are not accepted as replay results.

A case containing `failure.json` cannot be promoted by successful component
checks. CLI failures produce a new failure report and a nonzero exit status;
existing reports are never overwritten. No browser, container, pressure helper,
acquisition, calibration or prediction is launched.

`source_components_consistent` describes internal evidence consistency. Check the
separate projection state: constant variants may have descriptive phase rates,
valid insufficient measurements remain unavailable, and changing variants are
rejected from stable-pair projection. All reports retain false native
qualification, dose, N2, scoring and empirical authority. A new matched-source
calibration and prospective protocol are required for any later numerical study.

For an explicitly invented cross-repository software check:

```sh
.venv/bin/python -m experiments.n11.physical_challenges.check_qualification \
  --producer "$PRODUCER_REPOSITORY" --output-directory "$NEW_FIXTURE_DIRECTORY"
```

It uses producer test doubles for clocks/processes and invented telemetry. It
creates six synthetic cases and frozen source copies, then runs every replay
gate. Its identifiers are software vectors, not allocated research acquisitions.
It makes no claim about physical dose or live media behavior. Keep this output
separate from native pilot and study evidence.

## Bounded native engineering pilot

The v2 `prepare_pilot` freezes a successor review subject for four ordered cases: the matched
no-injection control, simultaneous delay/pressure, delay-to-pressure and
pressure-to-delay. It requires a reviewed, terminal predecessor and its exact
carried-forward exclusion ledger, a fresh pilot identity, an idle Docker runtime
and the exact cached Linux/arm64 image. Every predecessor slot is excluded,
including its unstarted suffix; its authorization does not approve the successor.
Preparation starts no container and creates no acquisition attempt.

For a new engineering pilot after a closed study, use `--prior-study-directory`
instead of `--prior-pilot-directory` and supply that study's complete next ledger.
Its failed and unstarted slots remain excluded; the pilot does not reopen it.

```sh
.venv/bin/python -m experiments.n11.physical_challenges.prepare_pilot \
  --producer "$PRODUCER_REPOSITORY" --docker "$DOCKER_BINARY" \
  --image "$CACHED_IMAGE_DIGEST" --exclusions "$EXCLUSION_LEDGER" \
  --pilot-id "$NEW_PILOT_ID" --prior-pilot-directory "$CLOSED_PILOT_DIRECTORY" \
  --output-directory "$NEW_PILOT_DIRECTORY"
```

The review subject pins all core execution sources, frozen/current producer
sources, interpreter/tool/browser executables, package lock files and Python
distribution metadata. This is a recorded environment and file freeze, not
independent runtime authentication. Collection requires a separate exact review
receipt bound to the original `pilot.json` bytes and the four-case scope.

Git revisions are part of that identity even when commits contain identical file
trees. Preparation requires consistent revisions across plans and rechecks both
checkouts before publishing. Execution checks both revisions before creating an
attempt marker and before/after each case. A later commit requires a new review
subject; it does not permit rewriting a frozen plan.

After that review, launch `experiments.n11.physical_challenges.pilot` through the
existing `experiments/run_study_job.py` durable supervisor with the declared
900-second whole-job limit. Each case has a 120-second outer process watchdog;
the existing 42-second container, 20-second condition, 40-second child failsafe
and original cadence/read limits remain unchanged. Source/dependency/runtime
checks run before and after each case. No image pull or rebuild is performed.

Every case must reconstruct all measurement windows and reach its expected
descriptive or changing-pair rejection state. Pressure-active phases must show
positive CPU progress for both owned workers within the declared allocation.
The existing 50% one-core plus throttling indicator is descriptive; it does not
establish media degradation. This pilot performs no fitting or recognition.

An exclusive pilot attempt marker prevents retry/resume. Durable progress is
saved before acquisition and after verification. Any failure or interruption
closes the remaining suffix; an abrupt termination without a terminal result
leaves an uncertain attempted case, never implicit success. Preserve original
captures and all unstarted cases. A new source or pilot requires a new review.
Historical v1 preparations retain their fixed identity sets and frozen code.
The v2 runner additionally verifies the predecessor's original approval, attempt,
terminal result and complete exclusion chain before collection. Closed slots
cannot be recycled, and a running or incomplete predecessor cannot seed a successor.

## Prospective matched-control experiment

`prepare_study` prepares a separate 30-acquisition review subject after a completed
four-case engineering pilot. It replays that pilot from its originals and requires
the same producer/image plus the exact carried exclusion ledger. It collects no
data. Proposed calibration is six complete blocks of the three `control_` recipes,
covering all six orders. Twelve later cases contain three matched single-condition
controls, three mixtures and three of each condition change.

```sh
.venv/bin/python -m experiments.n11.physical_challenges.prepare_study \
  --producer "$PRODUCER_REPOSITORY" --docker "$DOCKER_BINARY" \
  --image "$CACHED_IMAGE_DIGEST" --exclusions "$EXCLUSION_LEDGER" \
  --study-id "$NEW_STUDY_ID" --session-id "$CORRELATED_SESSION_ID" \
  --prior-pilot-directory "$COMPLETED_PILOT_DIRECTORY" \
  --output-directory "$NEW_STUDY_DIRECTORY"
```

For a successor to a closed prospective study, also supply
`--prior-study-directory "$CLOSED_STUDY_DIRECTORY"` and that study's exact next
exclusion ledger. The completed engineering pilot still supplies producer/image
evidence; the closed study supplies the latest lineage. Preparation verifies its
original approval, attempt, protocol, terminal case sequence and all thirty carried
IDs, including unstarted slots. A running, incomplete or altered predecessor is
rejected. This creates fresh plans; it cannot resume or replace old evidence.

The new `n11-physical-challenge-condition-candidate-v1` reuses the unchanged exact
shared-window separation, radius and gap arithmetic under a separate source and
method identity. Only matching new single-condition control recipes may train it;
old fits, engineering acquisitions and mixtures cannot enter that allocation.
All eighteen leave-one-block-out certificates must pass. Zero variation does not
require a MAD divisor. Calibration is frozen before any query acquisition; failed
calibration leaves all twelve queries unstarted. Scoring rebuilds calibration and
checks the original training file bytes. Its API takes no query condition label.

Mixtures receive numerical predictions or abstentions without a single-condition
accuracy target. Changing pairs have structural rejection and no distances, not
computed abstentions. Valid measurement unavailability stays separate. Unexpected
source/session/context/reuse rejection stops the remaining study after retaining
its decision prefix. The outcome summary uses all planned query rows and reports
control correctness only after scoring; mixture correctness is undefined.

Execution through `study` requires a new exact review receipt bound to original
`study.json` bytes and its thirty-case scope. Use the existing durable supervisor
with the declared 5,400-second whole-job cap. Acquisition remains bounded to 120
seconds per process and the unchanged 42-second container/20-second condition/
40-second child/5-second action limits. Every source or acquisition failure stops
the remaining run list, with no retries, replacement or resume. Individual
numerical abstentions and structural changing rejections remain recorded outcomes.
The declared single correlated host session establishes zero independent groups.

Read-only fitting and scoring can be reproduced with `processor --study ...
--producer ...`; query reproduction additionally requires `--query`, `--block`
and `--session`. This replays source files and cannot launch collection. Component,
candidate and summary authority flags remain false; a reviewed fixture experiment
does not establish general fault diagnosis or broad N11 acceptance.

## Frozen-fit transfer to later host sessions

`transfer prepare` creates a separate eighteen-query proposal from a completed
physical-challenge study. It replays only the original eighteen training captures
and exactly matches the frozen calibration. All original numerical source files
and the complete producer source must still match. New additive transfer code
does not recalibrate, retune or ingest baseline held-out outcomes. A changed
producer requires a separately qualified baseline instead of rebinding an old fit.

```sh
.venv/bin/python -m experiments.n11.physical_challenges.transfer prepare \
  --study "$COMPLETED_STUDY_JSON" --producer "$PRODUCER_REPOSITORY" \
  --docker "$DOCKER_BINARY" --identifier "$FRESH_TRANSFER_ID" \
  --output-directory "$NEW_PROPOSAL_DIRECTORY"
```

The fixed allocation is three genuinely later documented host sessions, two
complete three-control blocks each, covering all six condition orders. All prior
closed IDs are excluded. Queries use the separate
`n11-physical-challenge-cross-session-candidate-v1`; its exact interval arithmetic,
radius and gap come from the unchanged frozen physical-control fit. Source/runtime,
training/prior-query reuse, session, record and ordered-prefix checks precede
numerical comparison. Rejected inputs and unavailable measurements are distinct
from numerical abstentions. A valid abstention is retained, never retried.

`transfer inspect --proposal PATH --expected-sha256 HASH` replays the baseline and
checks frozen/current files without acquiring. `transfer score` additionally takes
`--session-record`, `--session-hash`, `--case`, ordered `--prior-prediction` files
and an exclusive `--output`. Query truth is not a scoring input. Original allocated
plan bytes and full source/media custody must pass before scoring.

Collection uses `transfer_run` for **one session only**, through the existing
durable supervisor with a 1,200-second whole-session cap. It requires exact
eighteen-query consent bound to `transfer.json`, a complete session record and a
separate `reviewed_actual_host_boundary` receipt binding that record, proposal and
hashed observation files. Preparation and a template do not authorize acquisition.
The observation/review establishes recorded consistency, not independently
authenticated session identity. A new chat or container is not a host boundary.
Do not put invented times or descriptions into an executable session record.

Each session collects at most six cases with the unchanged 120-second process,
42-second container, 20-second condition, 40-second child and 5-second action caps.
Session attempts are exclusive. Completion waits for a real later boundary before
another session; the runner never sleeps/reboots the host or loops across sessions.
Any source/acquisition failure closes the entire remaining eighteen-slot suffix,
including later sessions, without replacement, retry or resume. Interrupted
attempts remain uncertain and cannot seed the next session. Original predictions,
progress and closed exclusions remain durable. Compare descriptive correct,
abstain and incorrect counts by later session; no performance threshold is fitted
from those queries. Three recorded sessions on one host still claim zero established
independent support groups and no broad diagnostic acceptance.
