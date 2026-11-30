"""Check the public transfer ledger; does not replay private native telemetry."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from itertools import permutations
from pathlib import Path

CONDITIONS = ("no_injected_fault", "owned_identity_delay", "owned_cpu_pressure")
FILES = {
    "README.md",
    "protocol.json",
    "outcomes.json",
    "verification.json",
    "provenance.json",
    "history.json",
    "verify_results.py",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(value):
    require(type(value) is str and re.fullmatch(r"sha256:[a-f0-9]{64}", value), "artifact hash")


def verify(directory):
    directory = Path(directory)

    def load(name):
        return json.loads((directory / (name + ".json")).read_text())

    inventory = load("checksums")
    require(
        inventory["schema_version"] == "sha256-file-manifest-v1"
        and set(inventory["files"]) == FILES,
        "public file inventory",
    )
    for name, expected in inventory["files"].items():
        digest(expected)
        require(
            "sha256:" + hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected,
            "checksum mismatch: " + name,
        )
    p, outcomes, v = load("protocol"), load("outcomes"), load("verification")
    provenance, history = load("provenance"), load("history")
    require(
        p["maximum_queries"] == 18 and p["sessions"] == 3 and p["blocks_per_session"] == 2,
        "allocation size",
    )
    require(
        all(
            p[k] is False
            for k in (
                "new_training",
                "threshold_tuning",
                "retry_allowed",
                "resume_allowed",
                "empirical_acceptance",
            )
        ),
        "frozen rules",
    )
    require(p["independent_support_groups"] == 0 and p["hosts"] == 1, "support scope")
    expected = []
    for index, order in enumerate(permutations(CONDITIONS)):
        for condition in order:
            expected.append(
                dict(
                    acquisition_id=f"n11-raw-pxt1-qry-{len(expected) + 1:03d}",
                    session_id=f"pxt1-session-{index // 2 + 1:02d}",
                    block_id=f"pxt1-block-{index + 1:02d}",
                    declared_fixture_condition=condition,
                )
            )
    require(p["cases"] == expected, "complete ordered allocation")
    for key, objects in (
        ("frozen_fit_sha256", [p, v, provenance]),
        ("source_manifest_sha256", [p, v, provenance]),
        ("transfer_method_hash", [p, provenance]),
    ):
        values = [obj[key] for obj in objects]
        for value in values:
            digest(value)
        require(len(set(values)) == 1, "inconsistent " + key)
    require(
        p["frozen_fit_sha256"] == provenance["baseline_frozen_fit_sha256"], "baseline fit identity"
    )
    require(
        v["baseline_training_replayed"] == 18 and v["new_training_captures"] == 0,
        "no new fitting allocation",
    )
    require(len(outcomes["queries"]) == len(v["cases"]) == 18, "query denominator")
    total = Counter()
    by_session = {f"pxt1-session-{i:02d}": Counter() for i in range(1, 4)}
    by_condition = {condition: Counter() for condition in CONDITIONS}
    for slot, q, receipt in zip(expected, outcomes["queries"], v["cases"], strict=True):
        require(all(q[k] == value for k, value in slot.items()), "query membership")
        require(
            q["status"] == "verified" and q["numerical_comparison_performed"] is True,
            "verified numerical query",
        )
        require(
            type(q["reason_codes"]) is list
            and all(type(x) is str and x for x in q["reason_codes"]),
            "reason codes",
        )
        if q["state"] == "abstain":
            require(q["predicted_condition"] is None and q["reason_codes"], "explicit abstention")
            result = "abstain"
        else:
            require(
                q["state"] == "candidate_condition_prediction"
                and not q["reason_codes"]
                and q["predicted_condition"] in CONDITIONS,
                "prediction",
            )
            result = (
                "correct"
                if q["predicted_condition"] == slot["declared_fixture_condition"]
                else "incorrect"
            )
        require(q["outcome"] == result, "outcome differs from prediction")
        total[result] += 1
        by_session[slot["session_id"]][result] += 1
        by_condition[slot["declared_fixture_condition"]][result] += 1
        digest(q["original_prediction_sha256"])
        require(
            receipt["acquisition_id"] == slot["acquisition_id"]
            and receipt["prediction_sha256"] == q["original_prediction_sha256"],
            "receipt identity",
        )
        require(
            set(receipt["original_sha256"])
            == {"acquisition.json", "plan.json", "raw-export.json", "exclusions.json"},
            "original inventory",
        )
        for value in receipt["original_sha256"].values():
            digest(value)
        require(
            type(receipt["receiver_reports"]) is int
            and 2 <= receipt["receiver_reports"] <= 256
            and receipt["terminal_sequence"] == receipt["receiver_reports"] - 1,
            "receiver prefix",
        )
        require(
            receipt["scene_closed"] is True
            and receipt["workers_closed"] is True
            and receipt["active_peers"] == receipt["camera_exit_code"] == 0,
            "case cleanup",
        )

    def counts(counter):
        return {key: counter[key] for key in ("correct", "abstain", "incorrect")}

    require(outcomes["total"] == counts(total), "total tally")
    require(
        outcomes["by_session"] == {k: counts(c) for k, c in by_session.items()}, "session tallies"
    )
    require(
        outcomes["by_condition"] == {k: counts(c) for k, c in by_condition.items()},
        "condition tallies",
    )
    require(len(p["session_boundaries"]) == 3, "three boundary records")
    prior_end = 0
    for index, boundary in enumerate(p["session_boundaries"], 1):
        require(boundary["session_id"] == f"pxt1-session-{index:02d}", "boundary membership")
        values = [
            boundary[k]
            for k in (
                "previous_collection_end_offset_us",
                "sleep_offset_us",
                "user_wake_offset_us",
                "collection_start_offset_us",
                "collection_end_offset_us",
            )
        ]
        require(
            all(type(value) is int for value in values)
            and values[0] == prior_end
            and values[0] < values[1] < values[2] <= values[3] < values[4],
            "recorded host boundary order",
        )
        prior_end = values[-1]
        digest(boundary["original_session_record_sha256"])
        digest(boundary["original_boundary_review_sha256"])
    require(
        v["verified_queries"] == 18 and v["failed_acquisitions"] == v["unstarted_queries"] == 0,
        "terminal denominator",
    )
    require(
        v["original_fit_unchanged"] is True
        and v["prediction_bytes_identical"] == 18
        and v["all_originals_unchanged"] is True,
        "reported private replay",
    )
    require(v["receiver_reports"] == sum(c["receiver_reports"] for c in v["cases"]), "receiver sum")
    require(
        v["running_containers_at_final_check"] == [] and v["all_scenes_workers_closed"] is True,
        "final cleanup",
    )
    require(v["excluded_after_closure"] == p["excluded_prior_ids"] + 18, "closed exclusions")
    require(
        v["independent_support_groups"] == 0
        and v["empirical_acceptance"] is False
        and v["full_raw_replay_publicly_available"] is False,
        "assurance limits",
    )
    require(history["pooling_allowed"] is False, "historical pooling")
    for cohort in history["earlier_transfer_cohorts"]:
        require(
            cohort["verified"] + cohort["failed_or_uncertain"] + cohort["unstarted"]
            == cohort["planned_queries"],
            "historical denominator",
        )
    return dict(
        scope="public ledger/checksums only; no private raw replay",
        verified_queries=18,
        **counts(total),
        by_session={k: counts(c) for k, c in by_session.items()},
    )


if __name__ == "__main__":
    print(json.dumps(verify(Path(__file__).resolve().parent), indent=2))
