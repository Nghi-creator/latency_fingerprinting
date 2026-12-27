"""Artificial evidence: prove independent-run calibration and profile building via public APIs."""

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest

from latency_fingerprinting.calibration import inspect_calibration_dataset
from latency_fingerprinting.calibration.passive_run import PassiveRun
from latency_fingerprinting.config import CONDITION_IDS, CONTROL_ID
from latency_fingerprinting.profiles import build_profile_snapshot
from latency_fingerprinting.profiles.policy_release import passive_run_policy_payload
from tests.calibration.cases import HASH, canonical, dataset, group_id, seal_dataset
from tests.models.observation_cases import window_payload


def write(path, p, files):
    path.mkdir(exist_ok=True)
    for artifact in p["artifacts"]:
        raw = files[artifact["file_name"]]
        artifact.update(bytes=len(raw), sha256="sha256:" + hashlib.sha256(raw).hexdigest())
    seal_dataset(p)
    (path / "calibration-dataset.json").write_bytes(canonical(p))
    for name, raw in files.items():
        (path / name).write_bytes(raw)
    return path


def run_payload(name, offset=0, phase="degraded"):
    windows = []
    for i in range(6):
        w = window_payload(
            phase=phase,
            real=True,
            duration=10000,
            values=(0, offset + i + 60, 2 * (offset + i + 60)),
        )
        start = 15000 + i * 10000
        t = datetime(2026, 10, 6, tzinfo=UTC) + timedelta(milliseconds=start)
        w.update(run_id=name, window_id=f"{name}-{i}")
        w["source_artifact"]["content_hash"] = "sha256:" + hashlib.sha256(name.encode()).hexdigest()
        w["clock"].update(
            domain_id=name,
            elapsed_start_ms=start,
            elapsed_end_ms=start + 10000,
            started_at=t.isoformat(),
            ended_at=(t + timedelta(seconds=10)).isoformat(),
        )
        for metric in w["measurements"].values():
            s = metric["summary"]
            s["window_start_ms"] += start
            s["window_end_ms"] += start
            for interval in s["counter_intervals"]:
                interval["start_elapsed_ms"] += start
                interval["end_elapsed_ms"] += start
        windows.append(w)
    # JSON serialization via the real models so enum aliases are handled consistently.
    return PassiveRun.model_validate(
        dict(schema_version="passive-calibration-run-v1", windows=windows)
    )


def passive_dataset(path, *, heldout=False, heldout_offsets=None):
    p = dataset()
    p.update(
        schema_version="calibration-dataset-v2",
        method_release="passive-calibration-evidence-v2",
        artifacts=[],
        sources=[],
        entries=[],
        reviews=[],
    )
    p["split"].update(mode="prospective", freeze_review_id="freeze", assignments=[])
    files = {}
    for label_i, label in enumerate((CONTROL_ID, CONDITION_IDS[1])):
        for i in range(6 if heldout else 5):
            name = f"run-{label_i}-{i}"
            run = run_payload(
                name,
                (
                    (heldout_offsets or {}).get(label_i, 20 + 100 * label_i)
                    if i == 5
                    else 10 * i + 100 * label_i
                ),
                "baseline" if label == CONTROL_ID else "degraded",
            )
            w = run.windows[0]
            p["artifacts"].append(
                dict(
                    artifact_id=name,
                    kind="passive_run",
                    file_name=name + ".json",
                    sha256=HASH,
                    bytes=1,
                )
            )
            p["sources"].append(
                dict(
                    source_id=name,
                    acquisition_namespace="test",
                    run_id=name,
                    session_id=name,
                    independence_group=name,
                    source_type=w.source_artifact.source_type,
                    source_content_hash=w.source_artifact.content_hash,
                    bundle_schema_version=w.source_artifact.bundle_schema_version,
                    review_id="ind-" + name,
                )
            )
            p["entries"].append(
                dict(
                    entry_id=name,
                    input_kind="passive_run",
                    artifact_id=name,
                    source_bindings=[dict(source_id=name, run_id=name)],
                    label=label,
                    label_basis="external_confirmation",
                    label_review_id="label-" + name,
                )
            )
            for kind, ident in (
                ("independence", "ind-" + name),
                ("label_binding", "label-" + name),
            ):
                p["reviews"].append(
                    dict(
                        review_id=ident,
                        reviewer_id="artificial-reviewer",
                        kind=kind,
                        subject_ids=[name],
                        outcome="confirmed",
                        evidence_sha256=HASH,
                    )
                )
            p["split"]["assignments"].append(
                dict(group_id=group_id([name]), role="training" if i < 5 else "final_test")
            )
            files[name + ".json"] = canonical(run.model_dump(mode="json", by_alias=True))
    p["split"]["assignments"].sort(key=lambda a: a["group_id"])
    seal_dataset(p)
    p["reviews"].append(
        dict(
            review_id="freeze",
            reviewer_id="artificial-reviewer",
            kind="split_freeze",
            subject_ids=[p["split"]["split_id"]],
            outcome="confirmed",
            evidence_sha256=HASH,
        )
    )
    p["reviews"].sort(key=lambda r: r["review_id"])
    return write(path, p, files)


def test_passive_run_must_not_mix_acquisitions():
    raw = run_payload("run-1").model_dump(mode="json")
    raw["windows"][1]["run_id"] = "other"
    with pytest.raises(ValueError):
        PassiveRun.model_validate(raw)


@pytest.mark.parametrize("changed", ["comparison_case_id", "context", "effective_settings"])
def test_passive_run_rejects_cross_window_identity_and_typed_setting_drift(changed):
    raw = run_payload("run-identity").model_dump(mode="json")
    windows = raw["windows"]
    if changed == "comparison_case_id":
        windows[1]["comparison_case_id"] = "different-case"
    else:

        def settings(window):
            if changed == "context":
                return window["context"]["nominal_stream_profile"]
            return window["effective_settings"]

        for window in windows:
            settings(window)["nested"] = [{"value": True}]
        settings(windows[1])["nested"] = [{"value": 1}]
    with pytest.raises(ValueError, match="one unchanged acquisition"):
        PassiveRun.model_validate(raw)


def test_native_calibration_and_build_accept_normal_and_fault_runs(tmp_path):
    path = passive_dataset(tmp_path / "dataset")
    inspected = inspect_calibration_dataset(path)
    assert len(inspected.report.groups) == 10
    assert all(e.eligible for e in inspected.report.entries)
    assert len(inspected.report.partitions) == 1
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    assert {p.label for p in snapshot.profiles} == {CONTROL_ID, CONDITION_IDS[1]}
    assert all(len(p.training_group_ids) == 5 for p in snapshot.profiles)
    profiles = {p.label: p for p in snapshot.profiles}
    feature = "host.game_cpu_percent"
    assert profiles[CONTROL_ID].features[feature].center == 82.5
    assert profiles[CONDITION_IDS[1]].features[feature].center == 182.5
    assert profiles[CONTROL_ID].features[feature].dispersion == 10.0


def test_existing_cli_inspects_and_builds_passive_dataset(tmp_path):
    path = passive_dataset(tmp_path / "dataset")
    policy = tmp_path / "policy.json"
    policy.write_bytes(canonical(passive_run_policy_payload()))
    report = tmp_path / "report.json"
    snapshot = tmp_path / "snapshot.json"
    for command in (
        ["inspect-calibration", "--directory", str(path), "--output", str(report)],
        [
            "build-profiles",
            "--directory",
            str(path),
            "--policy",
            str(policy),
            "--output",
            str(snapshot),
        ],
    ):
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "latency_fingerprinting", *command],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
    assert json.loads(report.read_text())["schema_version"] == "calibration-report-v2"
    assert len(json.loads(snapshot.read_text())["profiles"]) == 2


@pytest.mark.parametrize("command", ["inspect-calibration", "build-profiles"])
def test_dataset_cli_will_not_replace_input_hardlink(tmp_path, command):
    from latency_fingerprinting.cli import main

    path = passive_dataset(tmp_path / "dataset")
    manifest = path / "calibration-dataset.json"
    dest = tmp_path / "input-alias.json"
    os.link(manifest, dest)
    before = manifest.read_bytes()
    args = [command, "--directory", str(path), "--output", str(dest)]
    if command == "build-profiles":
        policy = tmp_path / "policy.json"
        policy.write_bytes(canonical(passive_run_policy_payload()))
        args += ["--policy", str(policy)]
    assert main(args) == 1
    assert manifest.read_bytes() == before
    assert dest.read_bytes() == before


def test_inspection_rejects_output_directory_swapped_with_inspected_input(tmp_path, monkeypatch):
    from latency_fingerprinting import output
    from latency_fingerprinting.cli import main

    path = passive_dataset(tmp_path / "dataset")
    manifest = "calibration-dataset.json"
    before = (path / manifest).read_bytes()
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / manifest
    real_write = output.write_output

    def swapped(*args, **kwargs):
        destination.rename(tmp_path / "destination-old")
        path.rename(destination)
        return real_write(*args, **kwargs)

    monkeypatch.setattr(output, "write_output", swapped)
    assert main(["inspect-calibration", "--directory", str(path), "--output", str(target)]) == 1
    assert target.read_bytes() == before


def test_active_calibration_rejects_retired_paired_dataset(tmp_path):
    from latency_fingerprinting.calibration import CalibrationDataset

    with pytest.raises(ValueError):
        path = passive_dataset(tmp_path / "dataset")
        raw = json.loads((path / "calibration-dataset.json").read_text())
        raw.update(
            schema_version="calibration-dataset-v1", method_release="n6-calibration-evidence-v1"
        )
        CalibrationDataset.model_validate(seal_dataset(raw))


def test_active_calibration_rejects_mixed_or_legacy_artifacts(tmp_path):
    from latency_fingerprinting.calibration import CalibrationDataset

    path = passive_dataset(tmp_path / "dataset")
    raw = json.loads((path / "calibration-dataset.json").read_text())
    raw["artifacts"][0]["kind"] = "analytical_response"
    with pytest.raises(ValueError):
        CalibrationDataset.model_validate(seal_dataset(raw))


def scoring_coverage_dataset(path, monkeypatch):
    """Use valid missing summaries, including paired audit totals for counters."""
    from latency_fingerprinting.measurement.metric_registry import CANONICAL_METRIC_REGISTRY
    from latency_fingerprinting.profile_matching.policy_release import DIAGNOSTIC_FEATURES

    definitions = CANONICAL_METRIC_REGISTRY.definitions
    diagnostic_inputs = {
        (d.source, d.raw_fields) for d in definitions if d.name in DIAGNOSTIC_FEATURES
    }
    diagnostics = {d.name for d in definitions if (d.source, d.raw_fields) in diagnostic_inputs}
    original = window_payload

    def partial(**kwargs):
        window = original(**kwargs)
        # One missing window disqualifies that metric's run median.
        value = kwargs["values"][1]
        if value % 10:
            return window
        missing = original(**{**kwargs, "values": (None, None, None)})
        names = {"host.game_cpu_percent"} if value == 160 else diagnostics
        for name in names:
            window["measurements"][name] = missing["measurements"][name]
        return window

    monkeypatch.setattr(sys.modules[__name__], "window_payload", partial)
    return passive_dataset(path, heldout=True)


def test_only_named_scoring_metrics_determine_run_coverage(tmp_path, monkeypatch):
    from latency_fingerprinting.calibration.report import EntryInspection
    from latency_fingerprinting.profile_matching import match_profile_snapshot
    from latency_fingerprinting.profile_matching.policy_release import current_policy_payload

    path = scoring_coverage_dataset(tmp_path / "coverage", monkeypatch)
    report = inspect_calibration_dataset(path).report
    entries = {e.entry_id: e for e in report.entries}
    good, bad = entries["run-0-0"], entries["run-1-0"]
    assert good.eligible and good.eligible_feature_count == 12
    assert good.missing_scoring_features == ()
    for invalid in (["host.camera_rss_mib"], ["host.game_cpu_percent"] * 2):
        with pytest.raises(ValueError):
            EntryInspection.model_validate(
                {**bad.model_dump(), "missing_scoring_features": invalid}
            )
    assert not bad.eligible and bad.eligible_feature_count == 21
    assert bad.reason_codes == ("insufficient_passive_features",)
    assert bad.missing_scoring_features == ("host.game_cpu_percent",)
    with pytest.raises(ValueError):
        EntryInspection.model_validate({**bad.model_dump(), "missing_scoring_features": []})
    snapshot = build_profile_snapshot(path, passive_run_policy_payload())
    control = next(p for p in snapshot.profiles if p.label == CONTROL_ID)
    assert control.state == "provisional" and control.active_feature_count == 12
    assert len(control.features) == 22
    other = next(p for p in snapshot.profiles if p.label != CONTROL_ID)
    assert other.state == "rejected" and len(other.training_group_ids) == 4
    result = match_profile_snapshot(
        path, snapshot, current_policy_payload(), query_entry_id="run-0-5"
    )
    assert len(result.decision.common_feature_names) == 12
