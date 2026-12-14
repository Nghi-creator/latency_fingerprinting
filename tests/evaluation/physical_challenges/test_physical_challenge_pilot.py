"""Bounded pilot mechanics and owned-workload evidence, without native collection."""

import json
import subprocess
from copy import deepcopy

import pytest

from experiments.n11.physical_challenges.pilot import (
    RECIPES,
    _run_cases,
    inspect_pilot,
    owned_pressure_progress,
)
from tests.evaluation.protocols.test_physical_challenge_receipts import with_start_receipts


def acquisition(progress, recipe="mixed_delay_pressure"):
    t = with_start_receipts(recipe)
    a = json.loads(t["records"][-1]["ack_json"])
    if progress:
        for e in a["events"]:
            if e["kind"] == "phase_end":
                e["witness"]["pressure"]["cpu_ns"] = [1_000_000_000, 1_000_000_000]
    t["records"][-1]["ack_json"] = json.dumps(a)
    return json.dumps(
        dict(events=[dict(kind="n11_challenge_command_transcript", transcript=t)])
    ).encode()


def pilot():
    return dict(
        method="fixture",
        content_hash="sha256:" + "a" * 64,
        cases=[
            dict(recipe=r, acquisition_id=f"n11-raw-mxp1-eng-{i:03d}")
            for i, r in enumerate(RECIPES, 1)
        ],
    )


def test_active_workers_without_positive_cpu_progress_do_not_qualify():
    assert owned_pressure_progress(acquisition(False))["owned_injection_progress_verified"] is False
    assert owned_pressure_progress(acquisition(True))["owned_injection_progress_verified"] is True


def test_first_acquisition_failure_closes_suffix_and_blocks_resume(tmp_path):
    p = pilot()
    calls = []

    def acquire(c):
        calls.append(c["recipe"])
        raise ValueError("fixture failed")

    with pytest.raises(ValueError, match="fixture failed"):
        _run_cases(tmp_path, p, lambda: None, acquire, lambda d: None)
    result = json.loads((tmp_path / "pilot-result.json").read_bytes())
    assert result["state"] == "failed_closed"
    assert [r["status"] for r in result["cases"]] == [
        "failed_or_uncertain",
        "unstarted",
        "unstarted",
        "unstarted",
    ]
    assert len(calls) == 1
    with pytest.raises(FileExistsError):
        _run_cases(tmp_path, p, lambda: None, acquire, lambda d: None)
    assert len(calls) == 1


def test_verification_failure_preserves_attempt_and_durable_progress(tmp_path):
    p = pilot()
    cases = []

    def acquire(c):
        d = tmp_path / c["acquisition_id"]
        d.mkdir()
        (d / "acquisition.json").write_bytes(acquisition(False))
        cases.append(d)
        return d

    def qualify(d):
        return dict(
            measurements=dict(state="counter_windows_reconstructed"),
            projection=dict(state="descriptive_phase_rates_available"),
        )

    with pytest.raises(ValueError, match="CPU progress"):
        _run_cases(tmp_path, p, lambda: None, acquire, qualify)
    assert len(cases) == 1
    assert (cases[0] / "acquisition.json").exists()
    assert (
        json.loads((tmp_path / "pilot-progress.json").read_bytes())["cases"][0]["status"]
        == "failed_or_uncertain"
    )


def test_wrong_or_missing_exact_review_stops_before_tools_or_collection(tmp_path):
    p = pilot()
    p.update(
        maximum_acquisitions=4,
        retry_allowed=False,
        stop_on_failure=True,
        independent_support_groups=0,
    )
    p["method"] = "n11-physical-challenge-engineering-pilot-v2"
    p["pilot_id"] = "mxp1"
    from latency_fingerprinting.analytical.policy_release import payload_hash

    p["content_hash"] = payload_hash({k: v for k, v in p.items() if k != "content_hash"})
    file = tmp_path / "pilot.json"
    file.write_text(json.dumps(p))
    auth = tmp_path / "review.json"
    auth.write_text("{}")
    with pytest.raises(ValueError, match="exact pilot review"):
        inspect_pilot(file, auth)
    assert not (tmp_path / "pilot.attempt.json").exists()
    changed = deepcopy(p)
    changed["cases"].reverse()
    file.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="scope"):
        inspect_pilot(file, auth)


def test_bad_exclusions_stop_preparation_before_runtime_calls(tmp_path, monkeypatch):
    from experiments.n11.physical_challenges import prepare_pilot

    def forbidden(*args, **kwargs):
        raise AssertionError("runtime must not be called")

    monkeypatch.setattr(prepare_pilot.subprocess, "run", forbidden)
    excluded = tmp_path / "excluded.json"
    for ids in (
        [],
        ["n11-raw-duplicate"] * 960,
        ["n11-raw-mxp1-eng-001"] + [f"n11-raw-old-{i}" for i in range(963)],
    ):
        excluded.write_text(json.dumps(dict(excluded_case_ids=ids, retry_allowed=False)))
        with pytest.raises(ValueError, match="exclusion"):
            prepare_pilot.prepare(
                tmp_path,
                "sha256:" + "a" * 64,
                excluded,
                tmp_path / "must-not-exist",
                tmp_path / "docker",
                pilot_id="mxp1",
                prior_directory=tmp_path / "prior",
            )
        assert not (tmp_path / "must-not-exist").exists()


def test_inactive_pressure_is_not_reported_as_positive_cpu_progress():
    result = owned_pressure_progress(acquisition(False, "control_no_injected_fault"))
    assert result["owned_injection_progress_verified"] is True
    assert all(row["positive_owned_cpu_progress"] is None for row in result["phases"])


def test_successful_mock_pilot_stops_at_four_and_keeps_changing_rejections_distinct(tmp_path):
    p = pilot()
    calls = []

    def acquire(c):
        calls.append(c["recipe"])
        d = tmp_path / c["acquisition_id"]
        d.mkdir()
        (d / "acquisition.json").write_bytes(acquisition(True))
        return d

    def qualify(d):
        recipe = next(c["recipe"] for c in p["cases"] if c["acquisition_id"] == d.name)
        state = (
            "rejected_changing_pair" if "_to_" in recipe else "descriptive_phase_rates_available"
        )
        return dict(
            measurements=dict(state="counter_windows_reconstructed"), projection=dict(state=state)
        )

    _run_cases(tmp_path, p, lambda: None, acquire, qualify)
    result = json.loads((tmp_path / "pilot-result.json").read_bytes())
    assert calls == list(RECIPES)
    assert result["state"] == "completed"
    assert all(row["status"] == "verified" for row in result["cases"])
    assert [r["projection_state"] for r in result["cases"][-2:]] == ["rejected_changing_pair"] * 2
    assert result["empirical_acceptance"] is False


def test_successor_carries_every_closed_slot_and_does_not_reuse_authorization(tmp_path):
    from experiments.n11.physical_challenges.pilot import prior_exclusion_chain, sha
    from latency_fingerprinting.analytical.policy_release import payload_hash

    prior = tmp_path / "prior"
    prior.mkdir()
    original = [f"n11-raw-old-{i}" for i in range(960)]
    base = json.dumps(dict(excluded_case_ids=original, retry_allowed=False)).encode()
    (prior / "exclusions.json").write_bytes(base)
    p = pilot()
    p["method"] = "n11-physical-challenge-engineering-pilot-v1"
    p["exclusions_sha256"] = sha(base)
    p["content_hash"] = payload_hash({k: v for k, v in p.items() if k != "content_hash"})
    raw = json.dumps(p).encode()
    (prior / "pilot.json").write_bytes(raw)
    (prior / "pilot.attempt.json").write_text(
        json.dumps(dict(pilot_content_hash=p["content_hash"]))
    )
    terminal = dict(state="failed_closed", pilot_content_hash=p["content_hash"])
    (prior / "pilot-result.json").write_text(json.dumps(terminal))
    (prior / "authorization.json").write_text(
        json.dumps(
            dict(state="approved", pilot_sha256=sha(raw), scope="four_case_engineering_only")
        )
    )
    carried = json.dumps(
        dict(
            excluded_case_ids=sorted(original + [c["acquisition_id"] for c in p["cases"]]),
            retry_allowed=False,
        )
    ).encode()
    (prior / "exclusions-next.json").write_bytes(carried)
    result = prior_exclusion_chain(prior, carried)
    assert result["prior_pilot_sha256"] == sha(raw)
    assert result["excluded_prior_ids"] == 964
    changed = json.dumps(dict(excluded_case_ids=original, retry_allowed=False)).encode()
    with pytest.raises(ValueError):
        prior_exclusion_chain(prior, changed)
    terminal["state"] = "running"
    (prior / "pilot-result.json").write_text(json.dumps(terminal))
    with pytest.raises(ValueError):
        prior_exclusion_chain(prior, carried)


def test_revision_change_with_identical_files_stops_before_attempt(tmp_path):
    from experiments.n11.physical_challenges.pilot import sha
    from latency_fingerprinting.analytical.policy_release import payload_hash

    def git(*args):
        return subprocess.run(  # noqa: S603 - fixed local Git fixture arguments
            ["git", "-C", str(tmp_path), *args],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "-q")
    commit = (
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
    )
    git(*commit, "first")
    original = git("rev-parse", "HEAD")
    p = pilot()
    p.update(
        method="n11-physical-challenge-engineering-pilot-v2",
        pilot_id="mxp1",
        maximum_acquisitions=4,
        retry_allowed=False,
        stop_on_failure=True,
        independent_support_groups=0,
        core=str(tmp_path),
        producer=str(tmp_path),
        core_revision=original,
        producer_revision=original,
    )
    p["content_hash"] = payload_hash({k: v for k, v in p.items() if k != "content_hash"})
    file = tmp_path / "pilot.json"
    file.write_text(json.dumps(p))
    auth = tmp_path / "review.json"
    auth.write_text(
        json.dumps(
            dict(
                state="approved",
                scope="four_case_engineering_only",
                maximum_acquisitions=4,
                retry_allowed=False,
                pilot_sha256=sha(file.read_bytes()),
            )
        )
    )
    tree = git("rev-parse", "HEAD^{tree}")
    git(*commit, "same files, different revision")
    assert git("rev-parse", "HEAD^{tree}") == tree
    with pytest.raises(ValueError, match="changed core checkout revision"):
        inspect_pilot(file, auth)
    assert not (tmp_path / "pilot.attempt.json").exists()
    p["core_revision"] = git("rev-parse", "HEAD")
    p["content_hash"] = payload_hash({k: v for k, v in p.items() if k != "content_hash"})
    file.write_text(json.dumps(p))
    approved = json.loads(auth.read_text())
    approved["pilot_sha256"] = sha(file.read_bytes())
    auth.write_text(json.dumps(approved))
    with pytest.raises(ValueError, match="changed producer checkout revision"):
        inspect_pilot(file, auth)
    assert not (tmp_path / "pilot.attempt.json").exists()
