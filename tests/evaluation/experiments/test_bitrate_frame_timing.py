from experiments.n11.experiment_scenarios.queue_vs_variable_delay_bitrate import (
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
