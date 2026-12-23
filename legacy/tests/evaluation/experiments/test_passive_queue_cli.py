import json
import sys

from latency_fingerprinting.cli import main


def test_fit_and_match_passive_without_probe(tmp_path, capsys):
    modules_before_test = set(sys.modules)

    def capture(name, fps, bitrate, jitter):
        path = tmp_path / name
        sample = {
            "roundTripTimeMs": 53,
            "jitterMs": jitter,
            "fps": fps,
            "availableIncomingBitrateKbps": bitrate,
        }
        path.write_text(json.dumps({"browser_samples": [sample, sample]}))
        return str(path)

    q1 = capture("q1", 22, 900, 18)
    q2 = capture("q2", 22, 920, 18)
    v1 = capture("v1", 28, 790, 16)
    v2 = capture("v2", 28, 800, 16)
    unseen = capture("held-out", 22, 910, 18)
    assert (
        main(
            ["fit-passive-queue", "--queue", q1, "--queue", q2, "--variable", v1, "--variable", v2]
        )
        == 0
    )
    model = tmp_path / "model.json"
    model.write_text(capsys.readouterr().out)
    assert main(["match-passive-queue", unseen, "--model", str(model)]) == 0
    assert json.loads(capsys.readouterr().out)["accepted"] == "queue"
    assert not any(
        name.startswith("experiments.n11.archived_probes")
        for name in set(sys.modules) - modules_before_test
    )


def test_passive_fit_rejects_reused_capture(tmp_path, capsys):
    path = tmp_path / "example.json"
    path.write_text("{}")
    p = str(path)
    assert main(["fit-passive-queue", "--queue", p, "--variable", p]) == 1
    assert "invalid_input_or_model" in capsys.readouterr().err
