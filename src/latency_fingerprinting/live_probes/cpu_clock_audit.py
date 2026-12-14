"""Descriptive cross-clock audit; no calibration, acceptance or error-bound inference."""

from fractions import Fraction


def audit_cpu_clock(rows):
    """Audit [monotonic read start, read end, process CPU] ns triples.

    Sample brackets bound when a read occurred, not the accuracy of either clock.
    Neither consistency nor observed discrepancies establish a clock-error bound.
    Ownership and counter provenance must be supplied independently by the caller.
    """
    if not isinstance(rows, list) or not 2 <= len(rows) <= 192:
        raise ValueError("bounded clock rows required")
    discrepancies = []
    previous = None
    for index, row in enumerate(rows):
        if (
            not isinstance(row, list)
            or len(row) != 3
            or any(type(v) is not int or not 0 <= v <= 2**53 - 1 for v in row)
            or row[0] > row[1]
        ):
            raise ValueError("nonnegative exact clock triples required")
        if previous is not None:
            if row[0] <= previous[1] or row[2] < previous[2]:
                raise ValueError("separated reads and monotone CPU clock required")
            cpu_delta = row[2] - previous[2]
            elapsed_upper = row[1] - previous[0]
            if cpu_delta > elapsed_upper:
                discrepancies.append(
                    dict(
                        interval=index,
                        cpu_delta_ns=cpu_delta,
                        elapsed_upper_ns=elapsed_upper,
                        excess_ns=cpu_delta - elapsed_upper,
                    )
                )
        previous = row
    first, last = rows[0], rows[-1]
    cpu_delta = last[2] - first[2]

    def exact(value):
        return dict(numerator=str(value.numerator), denominator=str(value.denominator))

    return dict(
        method="n11-process-cpu-clock-audit-1.0.0",
        state="discrepancy_observed" if discrepancies else "no_discrepancy_observed",
        sample_count=len(rows),
        adjacent_intervals=len(rows) - 1,
        discrepancies=discrepancies,
        accounted_percent=dict(
            lower=exact(Fraction(cpu_delta * 100, last[1] - first[0])),
            upper=exact(Fraction(cpu_delta * 100, last[0] - first[1])),
            scale="process_CPU_clock_per_monotonic_elapsed",
            bounds="read_brackets_only_not_clock_accuracy_or_statistical_confidence",
        ),
        clock_accuracy_bound_ns=None,
        physical_utilization_qualified=False,
        scientific_acceptance=False,
        live_authority=False,
    )
