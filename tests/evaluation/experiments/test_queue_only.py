import pytest

from experiments.n11.queue_only import verify_phase


def test_overflow_requires_drops_on_selected_video_flow_inside_phase():
    start = dict(
        port=5000,
        pair="selected",
        ssrc=42,
        received=10,
        offered=20,
        sent=17,
        drops=3,
        depth=0,
        changes=1,
    )
    end = dict(start, received=20, offered=30, sent=27)
    with pytest.raises(ValueError):
        verify_phase("overflow", 5000, start, end)
    assert verify_phase("clean", 5000, start, end) == 0
    end.update(drops=4, offered=31)
    assert verify_phase("overflow", 5000, start, end) == 1
    for change in (
        dict(port=5001),
        dict(ssrc=43),
        dict(changes=2),
        dict(sent=28),
        dict(received=10),
        dict(drops=2),
    ):
        with pytest.raises(ValueError):
            verify_phase("overflow", 5000, start, end | change)


def test_original_scenarios_keep_the_closed_native_recipes():
    from experiments.n11.experiment_scenarios import CONDITIONS, condition_variant

    assert CONDITIONS == ("no_injected_fault", "owned_identity_delay", "owned_cpu_pressure")
    assert [condition_variant(name) for name in CONDITIONS] == [
        {"delay_us": 0, "pressure_workers": 0},
        {"delay_us": 34000, "pressure_workers": 0},
        {"delay_us": 0, "pressure_workers": 2},
    ]
    with pytest.raises(ValueError):
        condition_variant("queue_overflow")
