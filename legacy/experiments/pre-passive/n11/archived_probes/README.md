# Archived N11 probes

**Decision (December 16, 2026):** Use passive fingerprint matching as the main diagnosis. Retain the FPS and bitrate interventions, scorers and audits for reproduction only. Do not schedule the two-device Wi-Fi experiment. These modules are outside the installed Python package and are not imported by the passive workflow. The primary comparison here was queueing versus variable path delay; the packet-loss screen compared overflow drops with independent synthetic loss, a different pair.

## What the experiments showed

| Evidence | Outcome and interpretation |
| --- | --- |
| FPS cut, 30 to 24 | Actual traffic changed by less than 2% in the pilot. Lower FPS alone did not reliably remove load from this fixture. |
| Bitrate cut, frame rate held at 30 | Actual video traffic fell and a traffic-driven queue drained under suitable conditions. A smaller queue did not always mean frames reached or displayed on the browser sooner. Configuration change, traffic change, queue relief, and correct diagnosis are separate outcomes. |
| Earlier gameplay transfer | On one additional scripted segment, two eligible comparisons yielded 2/4 correct with passive matching (two abstentions) and 4/4 with the original probe-assisted rule. The segments came from the same short game and may overlap; this is not broad validation. |
| Later diagnostic checks | A later clip showed large traffic reductions and queue drain without improved frame arrival. The original probe rule could override a correct passive answer. A stricter sender/browser timing rule used only on passive abstention rescued one case in an eligible repeat of another clip. The benefit did not transfer consistently across clips. |
| Latest valid held-out clip | Both matched comparisons passed the original 4 ms jitter gate. Passive and endpoint-probe fallback each scored 4/4; neither queue run crossed the preset probe-response threshold. One subsequent no-cut repeat on that same clip qualified and passive independently scored 2/2. This repeat measures repeatability, not generalization to an additional clip. |
| Packet loss feasibility | Two completed isolated comparisons independently verified congestion-overflow drops versus injected independent loss. Loss rates were about 6.9% vs 5.3% and 6.2% vs 7.9%; RTT matched within each pair. Jitter differed by 18 and 19 ms, so neither pair qualified and no classifier score was reported. The initial warm-up failure was retained separately, not scored. Synthetic loss is not real Wi-Fi evidence. |

The old passive pilot used a different feature set and setup: both cases were at 30 FPS, the matcher did not include per-frame arrival spread, and it sometimes mislabeled variable delay as queueing. The later passive matcher did include arrival spread. On the latest qualifying clip, queueing yielded roughly 313 ms of spread and 22 FPS, versus 104 ms and 28 FPS for variable delay. Because measurements and setup both changed, those results do not isolate the effect of adding an input.

**Conclusion:** No consistent added diagnostic value was demonstrated. Drop the probe from the main system and do not pursue the packet/Wi-Fi pair. Do not claim the probe never helps, that a failed matching gate is a classifier failure, or that passive matching generalizes to real Wi-Fi. The saved captures and exclusion records remain private and unchanged.

## Reproduction boundary

The archived runners are `queue_vs_variable_delay_fps.py` and
`queue_vs_variable_delay_bitrate.py`. The evaluator preserves the original
probe-assisted and fallback scorers; the control and endpoint audit modules read
saved evidence. Use the [historical runner guide](../queue_only/README.md) only
for deliberate reproductions in the isolated fixture. Running the passive CLI
does not run these files, collect video, or issue probe commands.
