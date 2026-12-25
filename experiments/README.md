# Experiments

Reserved for the current independent passive-run methodology and its future
recorded evidence. No new empirical run has been added by this cleanup.

The [historical experiment archive](../legacy/experiments/pre-passive/) preserves
the earlier N5 and N11 recorded evidence, including probe limitations, together
with its original reports, checksum manifests and reproduction procedures.
The [original P0 runs](../legacy/experiments/p0/) remain separate.

Historical results describe their original methods and must not be represented as
validation of the current seven-condition passive matcher. Historical procedures
may require restoring the old checkout; they are not part of the active workflow.

## Independent collection plan

Run `python experiments/plan.py` with the package installed to print an empty
schedule. Reserve 35 training and 21 final-test acquisitions per compatible
testbed, five and three respectively per condition. Freeze the training profile
before opening the held-out data. Each slot needs a new start, session, lease,
run ID, original TAR, matching actuator witnesses, release receipt and label
review. Six windows together form one run. Check source hashes and independence
groups across both splits. Keep a separate attempt log including failures and
explicit replacements. Never promote qualification sweeps or synthetic fixtures.

Record the exact producer, runtime image, browser mode, device and network
configuration for each attempt. Use distinct compatibility groups for different
testbeds and incompatible acquisition methods. Check the resulting partitions
before fitting. A split partition lacking enough independent runs is incomplete.
Do not relabel it to pool data. Fixed-run ingestion requires packet stream ID
and received totals on every browser row. Historical bundles lacking those
witnesses remain available to the general measurement reader.

Before fitting, run `python experiments/plan.py --check-dataset DATASET`.
It calls linked calibration inspection and requires one eligible, distinct
independence group per planned slot in one compatibility partition, controlled
fixed-recording provenance and a phase consistent with the reviewed label.
On success it prints the dataset content hash. Record it together with the split
ID and supply both through `--expected-dataset-content-hash` and
`--expected-split-id` for downstream commands. Keep the original attempt ledger
separate. A declared provenance value alone cannot establish physical reality.
The checker cannot authenticate external witnesses or detect a falsely labeled
fixture. Never use it as permission to promote qualification runs.
