"""Independent passive evidence boundaries, without archived producers."""

import json

import pytest

from latency_fingerprinting.calibration import CalibrationDataset, inspect_calibration_dataset
from latency_fingerprinting.calibration.passive_run import PassiveRun
from tests.calibration.cases import canonical, seal_dataset
from tests.calibration.test_passive_run_calibration import passive_dataset, run_payload


@pytest.mark.parametrize(
    "mutation", ["missing", "duplicate", "reverse", "phase", "clock", "context"]
)
def test_passive_run_rejects_invalid_window_sequences(mutation):
    raw = run_payload("test-run").model_dump(mode="json")
    windows = raw["windows"]
    if mutation == "missing":
        windows.pop()
    elif mutation == "duplicate":
        windows[1]["window_id"] = windows[0]["window_id"]
    elif mutation == "reverse":
        windows[1], windows[2] = windows[2], windows[1]
    elif mutation == "phase":
        windows[1]["phase"] = "baseline"
    elif mutation == "clock":
        windows[1]["clock"]["domain_id"] = "other"
    else:
        windows[1]["context"]["node_id"] = "other"
    with pytest.raises(ValueError):
        PassiveRun.model_validate(raw)


@pytest.mark.parametrize("mutation", ["hash", "size", "dangling", "old_kind", "review", "unknown"])
def test_dataset_rejects_corrupt_inventory(tmp_path, mutation):
    path = passive_dataset(tmp_path / "dataset")
    manifest = path / "calibration-dataset.json"
    raw = json.loads(manifest.read_text())
    if mutation == "hash":
        raw["artifacts"][0]["sha256"] = "sha256:" + "0" * 64
    elif mutation == "size":
        raw["artifacts"][0]["bytes"] += 1
    elif mutation == "dangling":
        raw["entries"][0]["source_bindings"][0]["source_id"] = "missing"
    elif mutation == "old_kind":
        raw["artifacts"][0]["kind"] = "analytical_response"
    elif mutation == "review":
        raw["entries"][0]["label_review_id"] = raw["entries"][1]["label_review_id"]
    else:
        raw["entries"][0]["label"] = "unregistered-condition"
    manifest.write_bytes(canonical(seal_dataset(raw)))
    with pytest.raises(ValueError):
        inspect_calibration_dataset(path)


def test_dataset_hash_is_not_optional(tmp_path):
    path = passive_dataset(tmp_path / "dataset")
    raw = json.loads((path / "calibration-dataset.json").read_text())
    raw["sources"][0]["session_id"] = "changed"
    with pytest.raises(ValueError, match="content identity"):
        CalibrationDataset.model_validate(raw)


def test_independence_group_cannot_cross_training_and_heldout(tmp_path):
    path = passive_dataset(tmp_path / "dataset", heldout=True)
    manifest = path / "calibration-dataset.json"
    raw = json.loads(manifest.read_text())
    raw["sources"][5]["session_id"] = raw["sources"][0]["session_id"]
    manifest.write_bytes(canonical(seal_dataset(raw)))
    with pytest.raises(ValueError):
        inspect_calibration_dataset(path)
