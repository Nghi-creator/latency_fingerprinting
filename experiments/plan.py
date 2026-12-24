"""Print empty acquisition slots only. Never launch a capture or assign evidence."""

import csv
import sys

from latency_fingerprinting.config import read_config


def slots():
    cases = [item["id"] for item in read_config("conditions.json")["conditions"]]
    if len(set(cases)) != 7 or len(cases) != 7:
        raise ValueError("review collection plan after condition catalog change")
    for role, count in (("training", 5), ("final_test", 3)):
        for index in range(count):
            for condition in cases:
                yield f"{role}-{index + 1}-{condition}", role, condition


if __name__ == "__main__":
    writer = csv.writer(sys.stdout)
    writer.writerow(("planned_slot", "role", "condition"))
    writer.writerows(slots())
