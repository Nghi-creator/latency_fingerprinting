"""After scoring, report declared recipe groups without inventing mixture correctness."""

from collections import Counter


def summarize_outcomes(cases):
    """Use all planned rows, including failed/unstarted; never feeds labels to scoring."""
    queries = [c for c in cases if c["role"] == "query"]
    groups = {}
    for name, predicate in (
        ("matched_controls", lambda r: r.startswith("control_")),
        ("mixtures", lambda r: r == "mixed_delay_pressure"),
        ("changing", lambda r: "_to_" in r),
    ):
        rows = [c for c in queries if predicate(c["recipe"])]
        states = Counter(
            c.get("decision_state", "missing_decision")
            if c["status"] == "verified"
            else c["status"]
            for c in rows
        )
        group = dict(
            planned=len(rows),
            statuses=dict(Counter(c["status"] for c in rows)),
            outcomes=dict(states),
        )
        if name == "matched_controls":
            predictions = [
                c
                for c in rows
                if c["status"] == "verified"
                and c.get("decision_state") == "candidate_condition_prediction"
            ]
            group["correct"] = sum(c["predicted_condition"] == c["recipe"][8:] for c in predictions)
            group["incorrect"] = len(predictions) - group["correct"]
        elif name == "mixtures":
            group["predicted_conditions"] = dict(
                Counter(
                    c["predicted_condition"]
                    for c in rows
                    if c["status"] == "verified"
                    and c.get("decision_state") == "candidate_condition_prediction"
                )
            )
            group["single_condition_accuracy"] = "not_defined_for_mixtures"
        groups[name] = group
    return dict(
        planned_queries=len(queries),
        groups=groups,
        independent_support_groups=0,
        empirical_acceptance=False,
        acquisition_authority=False,
    )
