from experiments.n11.experiment_scenarios.queue_vs_variable_delay_bitrate import (
    compare_control_set,
    relative_frame_timing,
)


def frames(start, delay):
    return {
        "video_frame_timing": [
            {
                "atMs": start + i * 33 + delay,
                "rtpTimestamp": (2**32 - 3000 + (start + i * 33) * 90) % 2**32,
                "receiveTimeMs": start + i * 33 + delay + 7000,
            }
            for i in range(16)
        ],
    }


def test_relative_frame_timing_cancels_offset_and_handles_rtp_wrap():
    phases = {"degraded": frames(0, 200), "relief": frames(600, 60)}
    assert relative_frame_timing(phases, "receiveTimeMs") == {
        "degraded": 0,
        "relief": -140,
    }


def test_relative_frame_timing_does_not_fill_in_missing_player_timestamps():
    assert relative_frame_timing({"degraded": frames(0, 200)}, "displayTimeMs") == {}


def trial(slot, arm, role, *, rtt=52, jitter=18, dose=25, backlog=160, end=50):
    return {
        "slot": slot,
        "arm": arm,
        "role": role,
        "video_reduction_percent": dose,
        "phases": {
            "degraded": {
                "roundTripTimeMs": rtt,
                "jitterMs": jitter,
                "relative_video_arrival_ms": 150,
            },
            "relief": {
                "pre_intervention_backlog_ms": backlog,
                "relative_video_arrival_ms": end,
            },
        },
    }


def test_control_set_requires_dose_matching_and_three_available_signals():
    q = trial(0, "queue", "pulse")
    v = trial(1, "variable", "pulse", end=147)
    sham = trial(2, "queue", "sham", dose=0, end=155)
    result = compare_control_set([sham, q, v])
    assert result["eligible"]
    assert result["frame_arrival_reduction_ms"] == {
        "queue_pulse": 100,
        "variable_pulse": 3,
        "queue_unchanged": -5,
    }
    assert not compare_control_set([q, {**v, "video_reduction_percent": 9}, sham])["eligible"]
    assert not compare_control_set([q, v, trial(2, "queue", "sham", rtt=70)])["eligible"]
    assert not compare_control_set([q, v, trial(2, "queue", "sham", end=None)])["eligible"]


def test_control_set_uses_immediate_pre_marker_video_timing():
    q = trial(0, "queue", "pulse")
    v = trial(1, "variable", "pulse", end=147)
    sham = trial(2, "queue", "sham", dose=0, end=155)
    q["phases"]["relief"]["pre_marker_relative_video_arrival_ms"] = 300
    assert compare_control_set([q, v, sham])["frame_arrival_reduction_ms"]["queue_pulse"] == 250
    q["phases"]["relief"]["pre_marker_relative_video_arrival_ms"] = None
    assert not compare_control_set([q, v, sham])["eligible"]


def test_missing_marker_aligned_dose_cannot_qualify():
    q = trial(0, "queue", "pulse", dose=None)
    v = trial(1, "variable", "pulse", end=147)
    sham = trial(2, "queue", "sham", dose=0, end=155)
    result = compare_control_set([q, v, sham])
    assert not result["eligible"]
    assert not result["dose_verified"]
