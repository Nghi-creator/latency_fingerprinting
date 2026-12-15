"""Verify queue witnesses and reconstruct N11 phase telemetry."""

import json

from latency_fingerprinting.adapters import ingest_pixelated_source_local
from latency_fingerprinting.analytical.responses import derive_analytical_response
from latency_fingerprinting.models import ContextKey, ObservationRecordV2

from . import verify_phase

PHASES = ("degraded", "relief", "recovery")


def save(path, data):
    with path.open("x") as file:
        json.dump(data, file, indent=2)


def analyze(case, arm, identity, policy):
    lines = [json.loads(line) for line in (case / "queue.jsonl").read_text().splitlines()]
    endpoint, *rows = lines
    if [(r["phase"], r["edge"]) for r in rows] != [
        (p, e) for p in PHASES for e in ("start", "end")
    ]:
        raise ValueError("missing queue checkpoint")
    if any(
        r["pair"] != rows[0]["pair"]
        or r["ssrc"] != rows[0]["ssrc"]
        or r["changes"] != rows[0]["changes"]
        for r in rows
    ):
        raise ValueError("media path changed")
    for index, row in enumerate(rows):
        expected_capacity = 2 if arm == "overflow" and index % 2 == 0 else 512
        if row["video"] != row["ssrc"] or row["capacity"] != expected_capacity:
            raise ValueError("wrong queue configuration or video source")
        if index and any(
            row[k] < rows[index - 1][k] for k in ("offered", "sent", "drops", "received")
        ):
            raise ValueError("counter reset")
    drops = [verify_phase(arm, endpoint["port"], *rows[i : i + 2]) for i in (0, 2, 4)]
    if arm == "clean" and rows[-1]["drops"]:
        raise ValueError("control loss")
    save(case / "deltas.json", drops)
    receipt = json.loads((case / "control.json").read_bytes())
    if receipt["restoration"] != "verified_by_port" or receipt["ledger_state"] != "clean":
        raise ValueError("unverified restoration")
    degraded, relief, recovery = [
        ingest_pixelated_source_local(
            case / p / "bundle.tar",
            context=ContextKey.model_validate_json((case / p / "context.json").read_bytes()),
            phase=p,
            comparison_case_id=identity,
        )
        for p in PHASES
    ]
    if (
        not recovery.validity.is_valid
        or degraded.effective_settings != recovery.effective_settings
        or recovery.context != degraded.context
    ):
        raise ValueError("invalid recovery")
    pair = ObservationRecordV2.model_validate(
        dict(
            schema_version="observation-v2",
            contract_version="2.0.0",
            observation_id=identity,
            comparison_case_id=identity,
            degraded_window=degraded,
            relief_window=relief,
            intervention=dict(
                probe_id="n11-queue-cadence",
                probe_type="stream_profile_relief",
                probe_version="1.0.0",
                requested_settings=dict(fps=24, targetFps=24),
                observed_settings={k: relief.effective_settings[k] for k in ("fps", "targetFps")},
                intensity=0.2,
                application_method="paired_run",
                execution_status="executed",
                restoration_status="restored",
                degraded_window_id=degraded.window_id,
                relief_window_id=relief.window_id,
                paired_window_order=["degraded", "relief"],
                confounder_codes=[],
            ),
        )
    )
    response = derive_analytical_response(pair, policy)
    save(case / "response.json", response.model_dump(mode="json", by_alias=True))
    return drops, response
