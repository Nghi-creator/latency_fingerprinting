"""Print empty acquisition slots or check a reviewed dataset without fitting it."""

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

from latency_fingerprinting.calibration import inspect_calibration_dataset
from latency_fingerprinting.config import (
    CONDITION_IDS,
    CONTROL_ID,
    FIXED_CAPTURE_METHOD_VERSION,
    PASSIVE_PROTOCOL,
    PROFILE_GATES,
)


def slots():
    training = PROFILE_GATES["minimum_training_groups"]
    final = PASSIVE_PROTOCOL["heldout_runs_per_condition"]
    if (len(CONDITION_IDS), training, final) != (7, 5, 3):
        raise ValueError("review collection plan after protocol change")
    for role, count in (("training", training), ("final_test", final)):
        for index in range(count):
            for condition in CONDITION_IDS:
                yield f"{role}-{index + 1}-{condition}", role, condition


def check_groups(entries):
    if not all(entry.eligible for entry in entries):
        raise ValueError("ineligible or unreviewed evidence")
    if len({entry.partition_id for entry in entries}) != 1:
        raise ValueError("expected one compatibility partition")
    if len({entry.group_id for entry in entries}) != len(entries):
        raise ValueError("multiple entries share an independence group")
    expected = Counter((role, condition) for _, role, condition in slots())
    if Counter((entry.role, entry.label) for entry in entries) != expected:
        raise ValueError("expected five training and three final-test runs per condition")


def check_dataset(path):
    inspected = inspect_calibration_dataset(path)
    check_groups(inspected.report.entries)
    records = {item.artifact_id: item.record for item in inspected.artifacts}
    for entry in inspected.dataset.entries:
        window = records[entry.artifact_id].windows[0]
        if (
            window.capture_method.method_version != FIXED_CAPTURE_METHOD_VERSION
            or window.provenance.value != "controlled_real"
        ):
            raise ValueError("expected controlled fixed-recording runs")
        phase = "baseline" if entry.label == CONTROL_ID else "degraded"
        if window.phase.value != phase:
            raise ValueError("label and acquisition phase disagree")
    return inspected.dataset.content_hash


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-dataset", type=Path)
    args = parser.parse_args()
    if args.check_dataset:
        try:
            print(check_dataset(args.check_dataset))
        except ValueError as exc:
            parser.error(str(exc))
    else:
        writer = csv.writer(sys.stdout)
        writer.writerow(("planned_slot", "role", "condition"))
        writer.writerows(slots())
