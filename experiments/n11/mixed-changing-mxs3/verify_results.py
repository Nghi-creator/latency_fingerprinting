"""Check the published ledger; does not replay private telemetry or refit a model."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from itertools import permutations
from pathlib import Path

CONDITIONS = ("no_injected_fault", "owned_identity_delay", "owned_cpu_pressure")
QUERIES = (
    "control_no_injected_fault",
    "mixed_delay_pressure",
    "delay_to_pressure",
    "pressure_to_delay",
    "mixed_delay_pressure",
    "control_owned_identity_delay",
    "pressure_to_delay",
    "delay_to_pressure",
    "pressure_to_delay",
    "delay_to_pressure",
    "mixed_delay_pressure",
    "control_owned_cpu_pressure",
)
FILES = {
    "README.md",
    "protocol.json",
    "calibration.json",
    "outcomes.json",
    "verification.json",
    "provenance.json",
    "history.json",
    "verify_results.py",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    require(type(value) is str and re.fullmatch(r"sha256:[a-f0-9]{64}", value), "artifact hash")


def verify(directory: Path) -> dict:
    directory = Path(directory)

    def load(name):
        return json.loads((directory / (name + ".json")).read_text())

    checksums = load("checksums")
    require(checksums["schema_version"] == "sha256-file-manifest-v1", "checksum schema")
    require(set(checksums["files"]) == FILES, "published file inventory")
    for name, expected in checksums["files"].items():
        digest(expected)
        require(
            "sha256:" + hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected,
            "checksum mismatch: " + name,
        )
    p, cal, outcomes = load("protocol"), load("calibration"), load("outcomes")
    v, provenance, history = load("verification"), load("provenance"), load("history")
    require(
        p["study_id"] == "mxs3"
        and p["session_components"] == 1
        and p["independent_support_groups"] == 0,
        "same-session scope",
    )
    require(
        (p["maximum_acquisitions"], p["training_acquisitions"], p["query_acquisitions"])
        == (30, 18, 12),
        "planned denominator",
    )
    require(
        all(
            p[k] is False
            for k in ("retries", "resume", "old_fit_reuse", "threshold_tuning_on_queries")
        ),
        "study rules",
    )
    expected = []
    training_blocks = set()
    for i, order in enumerate(permutations(CONDITIONS), 1):
        block = f"cal-{i:02d}"
        training_blocks.add(block)
        for condition in order:
            expected.append(
                dict(
                    acquisition_id=f"n11-raw-mxs3-cal-{len(expected) + 1:03d}",
                    role="training",
                    block_id=block,
                    recipe="control_" + condition,
                    condition=condition,
                )
            )
    for i, recipe in enumerate(QUERIES, 1):
        expected.append(
            dict(
                acquisition_id=f"n11-raw-mxs3-qry-{i:03d}",
                role="query",
                block_id=f"query-{(i - 1) // 4 + 1:02d}",
                recipe=recipe,
            )
        )
    require(p["cases"] == expected, "exact ordered allocation")
    require(
        cal["state"] == "candidate_calibration_available" and not cal["reason_codes"],
        "calibration availability",
    )
    require(cal["evaluation_acquisitions_started_at_freeze"] == 0, "fit freeze order")
    require(cal["certificate_count"] == 18 and len(cal["folds"]) == 6, "certificate counts")
    require({f["held_out_block_id"] for f in cal["folds"]} == training_blocks, "fold coverage")
    for fold in cal["folds"]:
        require(
            len(fold["training_block_ids"]) == 5
            and set(fold["training_block_ids"]) == training_blocks - {fold["held_out_block_id"]},
            "held-out split",
        )
        certs = fold["certificates"]
        require(
            fold["complete_and_correct"] is True
            and len(certs) == 3
            and {c["condition"] for c in certs} == set(CONDITIONS)
            and all(c["uniquely_correct"] is True for c in certs),
            "fold certificates",
        )
    for key, sources in (
        ("method_content_hash", [p, cal, provenance]),
        ("frozen_fit_sha256", [cal, v, provenance]),
        ("source_manifest_sha256", [p, v, provenance]),
        ("original_protocol_sha256", [p, provenance]),
        ("image_sha256", [p, provenance]),
    ):
        values = [s[key] for s in sources]
        for value in values:
            digest(value)
        require(len(set(values)) == 1, "inconsistent " + key)
    queries = outcomes["queries"]
    require(len(queries) == 12, "query denominator")
    tallies = {k: Counter() for k in ("matched_controls", "mixtures", "changing")}
    correct = incorrect = 0
    predictions = Counter()
    for slot, q in zip(expected[18:], queries, strict=True):
        require(
            (q["acquisition_id"], q["block_id"], q["declared_recipe"])
            == (slot["acquisition_id"], slot["block_id"], slot["recipe"]),
            "query membership",
        )
        for k in (
            "original_prediction_sha256",
            "original_acquisition_sha256",
            "original_raw_export_sha256",
        ):
            digest(q[k])
        require(
            type(q["reason_codes"]) is list
            and all(type(x) is str and x for x in q["reason_codes"]),
            "reason codes",
        )
        changing = slot["recipe"] in {"delay_to_pressure", "pressure_to_delay"}
        if changing:
            group = "changing"
            require(
                q["state"] == q["projection_state"] == "rejected_changing_pair"
                and q["predicted_condition"] is None
                and q["numerical_comparison_performed"] is False
                and q["reason_codes"] == ["changing_pair_not_stable"],
                "structural rejection",
            )
        else:
            group = "mixtures" if slot["recipe"] == "mixed_delay_pressure" else "matched_controls"
            require(
                q["projection_state"] == "descriptive_phase_rates_available"
                and q["numerical_comparison_performed"] is True,
                "numerical comparison",
            )
            if q["state"] == "abstain":
                require(q["predicted_condition"] is None and q["reason_codes"], "abstention")
            else:
                require(
                    q["state"] == "candidate_condition_prediction"
                    and q["predicted_condition"] in CONDITIONS
                    and not q["reason_codes"],
                    "prediction",
                )
                if group == "mixtures":
                    predictions[q["predicted_condition"]] += 1
                else:
                    truth = slot["recipe"].removeprefix("control_")
                    correct += q["predicted_condition"] == truth
                    incorrect += q["predicted_condition"] != truth
        tallies[group][q["state"]] += 1
    summary = outcomes["summary"]
    require(
        summary["planned_queries"] == 12
        and summary["independent_support_groups"] == 0
        and summary["empirical_acceptance"] is False
        and summary["acquisition_authority"] is False,
        "summary scope",
    )
    for group, count in (("matched_controls", 3), ("mixtures", 3), ("changing", 6)):
        g = summary["groups"][group]
        require(
            g["planned"] == count
            and g["statuses"] == {"verified": count}
            and g["outcomes"] == dict(tallies[group]),
            "group denominator or outcomes",
        )
    controls, mixtures = summary["groups"]["matched_controls"], summary["groups"]["mixtures"]
    require((controls["correct"], controls["incorrect"]) == (correct, incorrect), "control tally")
    require(
        mixtures["predicted_conditions"] == dict(predictions)
        and mixtures["single_condition_accuracy"] == "not_defined_for_mixtures",
        "mixture interpretation",
    )
    require(
        (
            v["verified_acquisitions"],
            v["training_verified"],
            v["evaluation_verified"],
            v["failed_acquisitions"],
            v["unstarted"],
        )
        == (30, 18, 12, 0, 0),
        "verified counts",
    )
    require(
        v["fit_bytes_identical"] is True
        and v["prediction_bytes_identical"] == 12
        and v["originals_unchanged"] is True,
        "reported private replay",
    )
    require(v["excluded_after_closure"] == p["excluded_prior_ids"] + 30, "exclusion ledger")
    require(len(v["cases"]) == 30, "receipt inventory")
    for slot, receipt in zip(expected, v["cases"], strict=True):
        require(
            (receipt["acquisition_id"], receipt["role"]) == (slot["acquisition_id"], slot["role"]),
            "receipt membership",
        )
        require(
            type(receipt["receiver_reports"]) is int
            and 2 <= receipt["receiver_reports"] <= 256
            and receipt["terminal_sequence"] == receipt["receiver_reports"] - 1,
            "receiver prefix count",
        )
        require(
            receipt["scene_closed"] is True
            and receipt["workers_closed"] is True
            and receipt["active_peers"] == receipt["camera_exit_code"] == 0,
            "case cleanup",
        )
        require(
            set(receipt["original_sha256"])
            == {"acquisition.json", "plan.json", "raw-export.json", "exclusions.json"},
            "original inventory",
        )
        for value in receipt["original_sha256"].values():
            digest(value)
        if slot["role"] == "query":
            q = queries[int(slot["acquisition_id"][-3:]) - 1]
            require(
                receipt["prediction_sha256"] == q["original_prediction_sha256"]
                and receipt["original_sha256"]["acquisition.json"]
                == q["original_acquisition_sha256"]
                and receipt["original_sha256"]["raw-export.json"]
                == q["original_raw_export_sha256"],
                "query receipt identity",
            )
    require(sum(c["receiver_reports"] for c in v["cases"]) == v["receiver_reports"], "receiver sum")
    require(
        v["all_terminal_receiver_sequences_exact"] is True
        and v["all_30_scenes_workers_closed"] is True
        and v["all_camera_exit_codes_zero"] is True
        and v["active_peers"] == 0
        and v["running_containers_at_final_check"] == [],
        "final cleanup",
    )
    require(
        v["empirical_acceptance"] is False and v["full_raw_replay_publicly_available"] is False,
        "public assurance limits",
    )
    require(history["pooling_allowed"] is False, "history pooling")
    require(
        [c["cohort_id"] for c in history["cohorts"]]
        == [*(f"mxp{i}" for i in range(1, 8)), "mxs1", "mxs2"],
        "predecessor inventory",
    )
    for c in history["cohorts"]:
        require(
            c["verified_acquisitions"]
            + c["failed_or_uncertain_acquisitions"]
            + c["unstarted_acquisitions"]
            == c["planned_acquisitions"],
            "history denominator",
        )
        digest(c["original_terminal_sha256"])
    return dict(
        scope="published ledger and checksum consistency; no private raw replay",
        files_verified=len(FILES),
        acquisitions=30,
        queries=12,
        controls_correct=correct,
        controls_incorrect=incorrect,
        mixtures=dict(tallies["mixtures"]),
        changing=dict(tallies["changing"]),
    )


if __name__ == "__main__":
    print(json.dumps(verify(Path(__file__).resolve().parent), indent=2))
