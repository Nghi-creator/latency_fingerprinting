from experiments.n11.experiment_scenarios.audit_bitrate_endpoint_timing import (
    match_windows,
    replay_phase_comparison,
)


def test_frame_matching_cancels_clock_offset_and_separates_display_wait():
    sender = {i: 1_000_000_000 + i * 30_000_000 for i in range(20)}

    def rows(start, network, display):
        return [
            {
                "rtpTimestamp": i,
                "atMs": 10_000 + i * 30 + network + display,
                "receiveTimeMs": 10_000 + i * 30 + network,
                "displayTimeMs": 10_000 + i * 30 + network + display,
            }
            for i in range(start, start + 10)
        ]

    before = rows(0, 120, 30)
    relief = rows(10, 30, 55)
    result = match_windows(sender, before, relief)
    assert result["sender_to_receive_reduction_ms"] == 90
    assert result["receive_to_display_reduction_ms"] == -25

    result = match_windows(sender, before, relief[:7] + [relief[0]])
    assert result["relief"]["matched"] == 7
    assert result["sender_to_receive_reduction_ms"] is None


def test_replay_phase_comparison_matches_equivalent_frames_in_different_cycles():
    stamps = [i * 3000 for i in range(68)]
    sender = {t: 1_000_000_000 + i * 33_333_333 for i, t in enumerate(stamps)}
    before = [{"rtpTimestamp": t, "receiveTimeMs": sender[t] / 1e6 + 140} for t in stamps[:8]]
    after = [
        {"rtpTimestamp": t, "receiveTimeMs": sender[t] / 1e6 + 80} for t in reversed(stamps[-8:])
    ]
    result = replay_phase_comparison(sender, before, after)
    assert result == {"matched_clip_frames": 8, "median_reduction_ms": 60, "p90_reduction_ms": 60}
    assert replay_phase_comparison(sender, before, after[:7])["median_reduction_ms"] is None
