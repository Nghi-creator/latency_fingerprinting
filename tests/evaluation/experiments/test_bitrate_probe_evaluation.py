from contextlib import nullcontext
from io import StringIO
from types import SimpleNamespace

from experiments.n11.experiment_scenarios.evaluate_bitrate_probe import (
    fit,
    passive_prediction,
    pre_probe_features,
    probe_fallback_prediction,
    probe_prediction,
)
from experiments.n11.experiment_scenarios.queue_vs_variable_delay_bitrate import WORKER_CONTROL


class Encoder:
    def __init__(self):
        self.target = 1_600_000

    def get_property(self, _key):
        return self.target

    def set_property(self, _key, target):
        self.target = target


def worker_fixture():
    state = SimpleNamespace(now=5.0, relief=False, recovery=False, receipt=StringIO())

    def isfile(path):
        return state.relief if path.endswith("relief.json") else state.recovery

    namespace = {
        "os": SimpleNamespace(path=SimpleNamespace(isfile=isfile)),
        "time": SimpleNamespace(
            monotonic=lambda: state.now, monotonic_ns=lambda: int(state.now * 1e9)
        ),
        "open": lambda *_: nullcontext(state.receipt),
    }
    exec("class Worker:\n    def poll(self):\n" + WORKER_CONTROL, namespace)  # noqa: S102
    worker = namespace["Worker"]()
    encoder = Encoder()
    worker.pipeline = SimpleNamespace(get_by_name=lambda _name: encoder)
    return worker, state, encoder


def test_bitrate_worker_restores_original_encoder_target_when_controller_recovers():
    worker, state, encoder = worker_fixture()
    state.relief = True
    worker.poll()
    assert encoder.target == 750_000
    state.recovery = True
    worker.poll()
    assert encoder.target == 1_600_000
    assert [line.split()[1:] for line in state.receipt.getvalue().splitlines()] == [
        ['1', '0', '750000'], ['1', '1', '1600000'],
    ]


def test_bitrate_worker_times_out_and_never_relatches_stale_relief_marker():
    worker, state, encoder = worker_fixture()
    state.relief = True
    worker.poll()
    assert encoder.target == 750_000
    state.now += 4.1
    for _ in range(2):
        worker.poll()
        assert encoder.target == 1_600_000


def test_missing_and_nonfinite_browser_data_are_not_filled_from_post_probe():
    raw = {
        "bitrate_phases": {
            "degraded": {
                "browser_samples": [
                    {"roundTripTimeMs": float("nan"), "jitterMs": "22"},
                    {"roundTripTimeMs": 48, "jitterMs": 22},
                ]
            },
            "relief": {
                "browser_samples": [
                    {"roundTripTimeMs": 99, "jitterMs": 16},
                    {"roundTripTimeMs": 99, "jitterMs": 16},
                ]
            },
        }
    }
    assert pre_probe_features(raw) == {}


def test_passive_nearest_center_and_probe_share_passive_fallback():
    q = {"roundTripTimeMs": 54, "jitterMs": 21, "fps": 24, "arrival_spread": 80}
    v = {"roundTripTimeMs": 52, "jitterMs": 17, "fps": 29, "arrival_spread": 25}
    model = fit([("queue", q), ("variable", v)] * 2)
    base = passive_prediction(q, model)
    assert base["accepted"] == "queue"
    assert passive_prediction({"roundTripTimeMs": 52}, model)["accepted"] is None
    assert probe_prediction(base, 3, 24, True, True)["accepted"] == "variable"
    assert probe_prediction(base, 98, 24, True, True)["accepted"] == "queue"
    for arrival, dose, ack, restored in [
        (3, 9, True, True),
        (3, 20, False, True),
        (3, 20, True, False),
        (float("nan"), 20, True, True),
        (3, None, True, True),
        (50, 20, True, True),
    ]:
        result = probe_prediction(base, arrival, dose, ack, restored)
        assert result == {**base, "probe_used": False}


def test_held_out_replay_requires_identical_calibration_clip(tmp_path, monkeypatch):
    import json

    import pytest

    from experiments.n11.experiment_scenarios.evaluate_bitrate_probe import evaluate

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "local/evidence/replay"
    root.mkdir(parents=True)
    (root / "report.json").write_text(json.dumps({"control_sets": [], "results": []}))
    (root / "plan.json").write_text(
        json.dumps({"video_source": "game-replay", "replay_sha256": "1" * 64})
    )
    model = {"video_source": "game-replay:" + "1" * 64, "calibration_runs": [], "model": {}}
    assert evaluate(model, [root])["scored_cases"] == 0
    for identity in ("game", "game-replay:" + "2" * 64):
        with pytest.raises(ValueError, match="differs"):
            evaluate({**model, "video_source": identity}, [root])


    distinct = {**model, "video_source": "game-replay:" + "2" * 64}
    assert evaluate(distinct, [root], cross_replay=True)["comparison_scope"] == "cross-replay"
    for invalid in (model, {**model, "video_source": "game"}):
        with pytest.raises(ValueError, match="distinct recorded"):
            evaluate(invalid, [root], cross_replay=True)
    with pytest.raises(ValueError, match="disjoint"):
        evaluate({**distinct, "calibration_runs": [root.name]}, [root], cross_replay=True)


def test_probe_fallback_preserves_accepted_passive_and_can_resolve_unknown():
    passive = {"first": "queue", "accepted": "queue", "margin": 0.6}
    override = probe_prediction(passive, 0, 30, True, True)
    assert override["accepted"] == "variable"
    assert probe_fallback_prediction(passive, override) == {**passive, "probe_used": False}

    unknown = {"first": "variable", "accepted": None, "margin": 0.3}
    assisted = probe_prediction(unknown, 100, 30, True, True)
    assert probe_fallback_prediction(unknown, assisted)["accepted"] == "queue"
    no_dose = probe_prediction(unknown, 100, 9, True, True)
    assert probe_fallback_prediction(unknown, no_dose)["accepted"] is None
