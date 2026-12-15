"""Describe matched pulse-versus-control effects without changing frozen trial eligibility."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

ROLES = (("queue", "pulse"), ("variable", "pulse"), ("queue", "sham"))
EFFECT_KEYS = ("queue_pulse", "variable_pulse", "queue_unchanged")


def finite(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def audit(captures):
    comparisons, paired = [], []
    excluded = Counter()
    names = set()
    for name, report in captures:
        if name in names:
            raise ValueError(f"duplicate capture: {name}")
        names.add(name)
        by_slot = {r["slot"]: r for r in report["results"]}
        if len(by_slot) != len(report["results"]):
            raise ValueError(f"duplicate result slot: {name}")
        seen = set()
        for item in report["control_sets"]:
            slots = item["slots"]
            if len(slots) != 3 or len(set(slots)) != 3 or seen.intersection(slots):
                raise ValueError(f"invalid or repeated control-set slots: {name}")
            seen.update(slots)
            rows = [by_slot[i] for i in slots]
            if tuple((r["arm"], r["role"]) for r in rows) != ROLES:
                raise ValueError(f"unexpected control-set arm order: {name}")
            qualify = item["eligible"] is True
            values = item.get("frame_arrival_reduction_ms") or {}
            queue, variable, sham = (finite(values.get(key)) for key in EFFECT_KEYS)
            measured = all(v is not None for v in (queue, variable, sham))
            doses = [finite(r.get("video_reduction_percent")) for r in rows]
            relative_sham = round(queue - sham, 6) if qualify and measured else None
            relative_variable = round(queue - variable, 6) if qualify and measured else None
            relative_worst = (
                min(relative_sham, relative_variable) if relative_sham is not None else None
            )
            if not qualify:
                flags = [
                    key
                    for key in ("cause_match", "dose_verified", "control_match")
                    if item.get(key) is False
                ]
                excluded.update(flags or ["timing_or_unspecified"])
            row = {
                "capture": name,
                "slots": slots,
                "eligible": qualify,
                "complete_measurements": measured,
                "queue_pulse_reduction_ms": queue,
                "variable_pulse_reduction_ms": variable,
                "unchanged_queue_reduction_ms": sham,
                "queue_dose_percent": doses[0],
                "variable_dose_percent": doses[1],
                "unchanged_queue_rate_change_percent": doses[2],
                "unchanged_queue_rate_drop_at_least_10_percent": (
                    doses[2] >= 10 if doses[2] is not None else None
                ),
                "beyond_unchanged_queue_ms": relative_sham,
                "beyond_variable_delay_ms": relative_variable,
                "beyond_better_control_ms": relative_worst,
            }
            comparisons.append(row)
            if qualify and measured:
                paired.append(row)

    def center(key):
        return median(r[key] for r in paired) if paired else None

    return {
        "attempted_sets": len(comparisons),
        "qualified_sets": sum(r["eligible"] for r in comparisons),
        "paired_effect_sets": len(paired),
        "qualified_sets_with_natural_rate_drop": sum(
            r["eligible"] and r["unchanged_queue_rate_drop_at_least_10_percent"] is True
            for r in comparisons
        ),
        "pulse_better_than_both_controls": sum(r["beyond_better_control_ms"] > 0 for r in paired),
        "median_beyond_unchanged_queue_ms": center("beyond_unchanged_queue_ms"),
        "median_beyond_variable_delay_ms": center("beyond_variable_delay_ms"),
        "median_beyond_better_control_ms": center("beyond_better_control_ms"),
        "nonexclusive_exclusion_reasons": dict(excluded),
        "comparisons": comparisons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path, help="runner report.json files")
    args = parser.parse_args()
    captures = []
    seen = set()
    for path in args.reports:
        path = path.resolve(strict=True)
        if path in seen:
            raise ValueError(f"duplicate capture: {path.parent.name}")
        seen.add(path)
        captures.append((path.parent.name, json.loads(path.read_text())))
    print(json.dumps(audit(captures), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
