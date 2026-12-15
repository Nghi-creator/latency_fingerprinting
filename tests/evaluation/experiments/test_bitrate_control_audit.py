import pytest

from experiments.n11.experiment_scenarios.audit_bitrate_controls import audit


def trial_report(*, eligible=True, queue=15.34, sham=3.94, variable=-46.68, sham_dose=69.29):
    return {
        "control_sets": [
            {
                "eligible": eligible,
                "slots": [0, 1, 2],
                "cause_match": eligible,
                "control_match": True,
                "dose_verified": True,
                "frame_arrival_reduction_ms": {
                    "queue_pulse": queue,
                    "queue_unchanged": sham,
                    "variable_pulse": variable,
                },
            }
        ],
        "results": [
            {"slot": 0, "arm": "queue", "role": "pulse", "video_reduction_percent": 78.38},
            {"slot": 1, "arm": "variable", "role": "pulse", "video_reduction_percent": 16.07},
            {"slot": 2, "arm": "queue", "role": "sham", "video_reduction_percent": sham_dose},
        ],
    }


def test_audit_reports_effect_above_sham_and_variable_without_requalifying():
    result = audit([("calibration", trial_report())])
    assert result["qualified_sets"] == 1
    row = result["comparisons"][0]
    assert row["beyond_unchanged_queue_ms"] == pytest.approx(11.4)
    assert row["beyond_variable_delay_ms"] == pytest.approx(62.02)
    assert row["unchanged_queue_rate_drop_at_least_10_percent"] is True
    assert result["qualified_sets_with_natural_rate_drop"] == 1
    assert result["median_beyond_unchanged_queue_ms"] == pytest.approx(11.4)


def test_audit_keeps_valid_negative_results_and_excludes_predeclared_mismatches():
    valid = trial_report(queue=13.8, sham=18.77)
    rejected = trial_report(eligible=False, queue=300)
    result = audit([("holdout-1", valid), ("holdout-2", rejected)])
    assert result["attempted_sets"] == 2
    assert result["qualified_sets"] == 1
    assert result["pulse_better_than_both_controls"] == 0
    assert result["median_beyond_unchanged_queue_ms"] == pytest.approx(-4.97)
    assert result["comparisons"][1]["beyond_unchanged_queue_ms"] is None


def test_audit_does_not_make_up_an_effect_for_missing_or_nonfinite_measurements():
    result = audit([("incomplete", trial_report(sham=float("nan"), sham_dose=None))])
    assert result["qualified_sets"] == 1
    assert not result["comparisons"][0]["complete_measurements"]
    assert result["paired_effect_sets"] == 0
    assert result["median_beyond_unchanged_queue_ms"] is None


def test_duplicate_captures_are_rejected():
    with pytest.raises(ValueError, match="duplicate capture"):
        audit([("same", trial_report()), ("same", trial_report())])
