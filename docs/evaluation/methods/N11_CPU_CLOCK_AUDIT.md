# Process CPU clock audit

`live_probes.cpu_clock_audit.audit_cpu_clock(rows)` inspects between two and192
chronologically separated reads. Each row contains three nonnegative integers:
`[monotonic_read_start_ns, monotonic_read_end_ns, process_cpu_ns]`. Values must be
exact within the existing53-bit research integer contract. Missing readings,
CPU-counter resets, reversed/overlapping reads and type coercions are rejected.

The caller establishes process ownership, clock identity and source provenance;
this function cannot establish those from numerical triples. It performs no I/O,
launches no processes and does not modify a witness inspection or source report.

The output retains every adjacent interval where process CPU advancement exceeds
the enclosing monotonic read bracket, including its exact excess. A discrepancy
is descriptive evidence about the proposed cross-clock bound. The audit does not
clamp the ratio at100%, fit a tolerance, replace missing CPU with zero or identify
a kernel/virtual-machine defect. A discrepancy-free result is not calibration.

`accounted_percent` contains exact rational endpoint-ratio bounds from the first
and last reads. These bound read timing only: they do not bound clock accuracy,
physical CPU occupancy or statistical uncertainty. `clock_accuracy_bound_ns` is
always null and `physical_utilization_qualified`, `scientific_acceptance` and
`live_authority` are always false. Measured zero advancement remains zero.

Linux distinguishes process CPU time (summed over its threads) from monotonic
elapsed time. Clock resolution is not a certified error bound between them. The
kernel also documents speed/accuracy tradeoffs in scheduler clocks. These facts
do not identify the clock implementation or establish a numeric error bound for
a particular host. See [clock_gettime](https://www.man7.org/linux/man-pages/man3/clock_gettime.3.html)
and [kernel timekeeping](https://www.kernel.org/doc/html/latest/timers/timekeeping.html).

The existing `n11-owned-short-effect-witness-1.0.0` keeps its original strict
predicate. This descriptive audit never reclassifies a rejected case or enables
collection. The separately versioned short-effect v2 method uses the accounted-CPU ratio and
retains this audit. It explicitly forgoes calibrated physical-utilization and
canonicalN5 claims. V1 retains its strict rejection, and neither method can infer
a physical clock-error bound from this diagnostic.
