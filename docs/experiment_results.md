# Latency Fingerprinting — experiment results

**Research checkpoint: 28 December 2026.** The passive cross-layer latency diagnostic method is frozen for the seven initially selected conditions. The retained matcher correctly diagnosed 27 of 28 evaluation captures, made no incorrect diagnoses, and abstained once. The central result is the cross-layer comparison: the full fingerprint obtained 27/28, versus 19/28 for the strongest single-layer alternative, under the same matching rule. The mathematical method comparison is a secondary experiment and does not establish superiority of one classifier.

## 1. Experimental setup

Pixelated Studio is the controlled edge-cloud gaming testbed. One independent capture, rather than each measurement window, is the experimental unit. Each capture contains 15 seconds of warm-up followed by 60 seconds of recording in six consecutive non-overlapping 10-second windows. Each fingerprint uses a single median summary per feature from those six windows; rate quantities are time-weighted within a window before the run-level median.

The seven conditions are normal playback, client delay before draw, fixed relay delay, variable path delay, sender queue buildup, host frame production slowdown, and capture/pre-encode delay. Normal playback is a peer class rather than a fault. Condition names, fault settings, timing witnesses, order and run metadata are labels/provenance only, never classifier inputs.

### Scoring metrics (13)

- Host (4): game CPU, game process resident memory (RSS), camera CPU, Node CPU.
- Encoder (2): encoder queue level and dropped-frame rate.
- Network/transport (3): RTT, jitter, packet-loss rate.
- Client (4): decode time, jitter-buffer delay, dropped-frame rate, received bitrate.

All supported metrics use the passive data pipeline; additional diagnostic telemetry is retained for audit but is excluded from scoring. Exact metric identifiers:

- `client.decode_time_mean_ms`
- `client.frames_dropped_rate_fps`
- `client.jitter_buffer_delay_mean_ms`
- `client.received_bitrate_kbps`
- `encoder.frames_dropped_rate_fps`
- `encoder.queue_level_buffers`
- `host.camera_cpu_percent`
- `host.game_cpu_percent`
- `host.node_cpu_percent`
- `transport.jitter_ms`
- `transport.packets_lost_rate_per_s`
- `transport.round_trip_time_ms`
- `host.game_rss_mib`

## 2. Calibration and evaluation data

| Cohort | Runs | Use |
|---|---:|---|
| Initial calibration | 35 (5 per condition) | Training |
| Earlier 12-metric held-out development set | 21 (3 per condition) | Evaluated historically, subsequently adopted into calibration |
| Separate RAM pilot | 7 (1 per condition) | Evaluated historically, subsequently adopted into calibration |
| Evening 13-metric development set | 21 (3 per condition) | Evaluated historically, subsequently adopted into calibration |
| **Final frozen calibration** | **84 (12 per condition)** | Training only |
| Independent evaluation, three sweeps | 21 (3 per condition) | Frozen-model comparison |
| Additional predeclared method-selection sweep | 7 (1 per condition) | Compare same five frozen methods |
| **Combined evaluation** | **28 (4 per condition)** | Descriptive method selection and paired feature ablation |

The 84 training and 28 evaluation runs are disjoint (112 distinct captures). The three development cohorts were evaluated with earlier configurations before being repurposed as training; those historical scores must not be counted as independent evidence for the final model. All final evaluation receipts and archives passed the hash/release checks and the strict six-window ingestion checks. Failed launch attempts were not counted as captures. Original qualification-only markers remain unchanged; the final 28 are controlled qualification captures.

### Historical development results

Counts are correct / incorrect / abstained.

| Experiment | Runs | Outcome |
|---|---:|---:|
| Initial 12-metric held-out, fit ceiling 4 | 21 | 3 / 1 / 17 |
| Same development set, fit ceiling 10 | 21 | 9 / 4 / 8 |
| RAM pilot, 12-metric centroid | 7 | 4 / 2 / 1 |
| RAM pilot, 13-metric centroid | 7 | 7 / 0 / 0 |
| RAM pilot, 13-metric nearest complete exemplar | 7 | 6 / 1 / 0 |
| Evening 13-metric nearest exemplar, before expanded calibration | 21 | 17 / 4 / 0 |
| Frozen 84-run model, first independent evaluation | 21 | 20 / 0 / 1 |
| Frozen 84-run model, additional independent selection sweep | 7 | 7 / 0 / 0 |

Development calibration grew from 35 to 56 to 77 to 84 independent runs, incorporating the development captures rather than discarding them. Game RSS was recorded in earlier telemetry and promoted to a scoring metric. The shared positive-MAD scale for game RSS remained very small (approximately 0.0075 MiB at 35, 0.0125 at 56, 0.010 at 77 and 84). Added exemplars improved coverage; the scale alone did not explain the eventual performance.

## 3. Retained matching method

For each metric, divide the absolute difference between the observed run and a reference run by the shared median-positive within-condition MAD determined from calibration only. If a scale is zero, use 0 for an exact match and 1 otherwise. Average the equally weighted normalized differences across the selected features. For each condition, keep the nearest complete reference run, not a separate best match per coordinate. The condition with the lowest distance is the provisional winner; accept it only if the winning distance is at most 10 and the distinct runner-up condition's distance exceeds the winner by at least 0.15. Otherwise abstain. No rule or calibration was adjusted between the 21-run evaluation and the additional 7-run sweep.

Frozen implementation tested at commit `4153b4a5cb61a7395e11e3d35e54e911102e2c7f`, merged via PR #60 at `9d311ef99c5d44f37f95e9f1d581dd454cf8f8d7`.

## 4. Comparison of mathematical methods

All five use the same 13 features and 84 training runs. The fixed-threshold tree, standardized nearest neighbor and Gaussian naive Bayes were fitted using training-only blocked validation, with no tuning on final evaluation records. The class-median variant is an internal representation ablation retaining the same scales and gates, rather than an independent external diagnostic system. The first 21-run outcomes were compared and a single additional 7-run sweep was collected, without refitting.

Counts in each cell are correct / incorrect / abstained. Accuracy includes abstentions as unsuccessful.

| Method | Initial 21 | Additional 7 | Combined 28 | Accuracy |
|---|---:|---:|---:|---:|
| Current nearest whole-run fingerprint matcher | 20/0/1 | 7/0/0 | 27/0/1 | 96.43% |
| Fixed-threshold decision tree | 21/0/0 | 6/1/0 | 27/1/0 | 96.43% |
| Standardized 1-nearest neighbor | 20/1/0 | 7/0/0 | 27/1/0 | 96.43% |
| Gaussian naive Bayes | 20/1/0 | 7/0/0 | 27/1/0 | 96.43% |
| Class-median fingerprint variant (internal ablation) | 21/0/0 | 6/0/1 | 27/0/1 | 96.43% |

The initial tree and class-median results were perfect, but neither retained a lead on the second cohort. The tree misclassified capture/pre-encode delay on that cohort; class median abstained on normal playback. All five tied at 27/28. The current matcher and class-median variant made no wrong diagnoses (27/27 accepted calls correct, 96.43% coverage); the three other methods each made one error with full coverage.

**Decision:** retain the current matcher. It had no observed accuracy disadvantage, made no wrong calls, abstained on an ambiguous observation and requires no further implementation changes. The study demonstrates that different mathematical rules can operate on the same fingerprints, not that any tested classifier is universally best or statistically equivalent. The fingerprint and cross-layer measurement method is the central research contribution.

## 5. Cross-layer versus partial telemetry (main hypothesis)

To isolate the contribution of telemetry, all subsets use the same retained matcher, calibration exemplars and scales. The only scoring change is the selected feature set and corresponding count in the average; the gates remain fixed. The same 28 evaluation captures are scored for every subset. Feature sets were specified before computing their results, after full-input results were known. Ungated nearest-class accuracy is also reported (exact ties abstain) to check whether the difference is merely due to the rejection thresholds.

| Telemetry | Metrics | Correct | Incorrect | Abstain | Accuracy | Ungated correct |
|---|---:|---:|---:|---:|---:|---:|
| All layers | 13 | 27 | 0 | 1 | 96.43% | 27/28 |
| Host only | 4 | 19 | 3 | 6 | 67.86% | 20/28 |
| Game process only | 2 | 16 | 4 | 8 | 57.14% | 18/28 |
| Encoder only | 2 | 0 | 0 | 28 | 0.00% | 0/28 |
| Network only | 3 | 14 | 0 | 14 | 50.00% | 14/28 |
| Client only | 4 | 13 | 5 | 10 | 46.43% | 17/28 |

The complete fingerprint yields eight additional correct diagnoses relative to the strongest single-layer gated baseline, host-only (28.6 percentage points). Network-only cannot distinguish normal playback, client delay before draw or capture/pre-encode delay in these runs, though it correctly identifies all sender-queue and variable-path runs. Host-only misses every sender-queue run. The two sources therefore provide complementary evidence. All 28 encoder-only observations were ambiguous under the available two metrics. Removing rejection gates does not close the gap: the strongest ungated single-layer subset is host-only, 20/28.

**Finding:** passive cross-layer telemetry is helpful in distinguishing the seven selected controlled cloud-gaming conditions in this testbed. The results support the study hypothesis without requiring the claim that the underlying classifier is novel or best.

## 6. Limitations

- The 28-run data set, single testbed, fixed workload and repeated capture order restrict statistical and external validity. The additional sweep was used for method selection; the combined results are descriptive, not an independent validation of the selected method.
- The producer's qualification-only flags and exact browser-anchor timing caveat remain. Fixed recording coverage and passive ingestion passed, but exact-anchor/monotonicity provenance is not established.
- Incidental RAM and CPU state may correlate with controlled labels. We cannot infer causal localization, all 13 features being necessary, robustness to unseen faults, or superiority to other classifiers or differently tuned single-layer methods.
- The single-layer comparison controls the matching rule and gates rather than separately optimizing classifiers for reduced features. The ungated sensitivity check strengthens the descriptive finding but is not proof of a universal advantage.

## 7. Evidence and reproducibility

The detailed reports, frozen protocols, calibration inventory, model and machine-readable predictions are maintained locally in the ignored `local/data/` directory. They are not production source or public raw data. The following relative references resolve in the research checkout containing the private experiment outputs:

- [Final calibration inventory and model](../local/data/calibration-expanded-84-20261227/)
- [Historical 12-metric evaluation](../local/data/heldout-20261227/heldout-results.json), [RAM pilot](../local/data/ram-pilot-20261227/pilot-results.json), [evening evaluation](../local/data/frozen-evaluation-20261227-evening/results.json)
- [Final independent 21-run matcher evaluation](../local/data/frozen-evaluation-84-20261228/results.json)
- [Initial baseline study, citations and protocol](../local/data/final-baseline-study-20261228/REPORT.md)
- [28-run method-selection report](../local/data/final-method-selection-20261228/REPORT.md) and [combined predictions](../local/data/final-method-selection-20261228/combined-predictions.csv)
- [Cross-layer telemetry evaluation](../local/data/cross-layer-ablation-20261228/REPORT.md), [feature grouping protocol](../local/data/cross-layer-ablation-20261228/protocol.json), [numerical results](../local/data/cross-layer-ablation-20261228/results.json), and [confusion matrices](../local/data/cross-layer-ablation-20261228/confusion.csv)

Frozen calibration model SHA-256: `667d05130f65c0a12bc341390ee2e0b912a2c0247caa1c6292d28e059c8c1a2c`.

The current matcher and seven-condition scope remain unchanged. Future expansion to a new condition or evaluation across other hosts/workloads should be documented separately rather than overwriting these results.
