"""Original-file matched-control fitting and query scoring; never starts collection."""

import argparse
import json
from pathlib import Path

from experiments.n11.physical_challenges.pilot import file_sha, owned_pressure_progress
from experiments.n11.physical_challenges.qualify import qualify_case, read_regular, sha
from latency_fingerprinting.analytical.policy_release import payload_hash
from latency_fingerprinting.evaluation.candidates.physical_challenge_candidate import (
    declare_physical_binding,
    fit_physical_candidate,
    score_physical_candidate,
)
from latency_fingerprinting.evaluation.protocols.physical_challenge_study import (
    inspect_physical_study,
)
from latency_fingerprinting.json_io import strict_json_loads


def read(path, limit=8 * 1024 * 1024):
    return strict_json_loads(read_regular(Path(path), limit).decode())


def load_study(file):
    file = Path(file).resolve()
    p = read(file)
    if p["method"] != "n11-physical-challenge-study-v1" or p["content_hash"] != payload_hash(
        {k: v for k, v in p.items() if k != "content_hash"}
    ):
        raise ValueError("changed study")
    protocol = read(file.parent / "protocol.json")
    inspect_physical_study(protocol)
    if (
        sha(read_regular(file.parent / "protocol.json", 4 * 1024 * 1024)) != p["protocol_sha256"]
        or [{k: v for k, v in c.items() if k != "plan_sha256"} for c in p["cases"]]
        != protocol["cases"]
        or protocol["source_manifest_hash"] != p["source_manifest_hash"]
        or protocol["image_sha256"] != p["image"]
    ):
        raise ValueError("study/protocol mismatch")
    return p, protocol


def inspect_case(directory, producer):
    report = qualify_case(directory, producer)
    progress = owned_pressure_progress(
        read_regular(Path(directory) / "acquisition.json", 4 * 1024 * 1024)
    )
    if not progress["owned_injection_progress_verified"]:
        raise ValueError("owned pressure progress unavailable")
    return dict(qualification=report, owned_progress=progress)


def build_calibration(study_file, producer):
    """Replay exactly the eighteen declared training originals; never open a query case."""
    root = Path(study_file).resolve().parent
    p, protocol = load_study(study_file)
    context = payload_hash(dict(study=p["content_hash"], protocol=protocol["content_hash"]))
    blocks, files = {}, {}
    for c in p["cases"][:18]:
        d = root / "cases" / c["acquisition_id"]
        q = inspect_case(d, producer)["qualification"]
        plan = read(d / "plan.json")
        if (
            file_sha(d / "plan.json") != c["plan_sha256"]
            or plan["acquisition_id"] != c["acquisition_id"]
            or plan["recipe"] != c["recipe"]
            or plan["source_manifest_hash"] != p["source_manifest_hash"]
            or plan["image"] != p["image"]
        ):
            raise ValueError("wrong training plan/source")
        source = read_regular(d / "acquisition.json", 4 * 1024 * 1024).decode()
        binding = declare_physical_binding(
            source,
            condition=c["condition"],
            context_hash=context,
            inspection_sha256=payload_hash(q),
        )
        blocks.setdefault(c["block_id"], {})[c["condition"]] = dict(source=source, binding=binding)
        for name, expected in q["original_sha256"].items():
            path = d / name
            if file_sha(path) != expected:
                raise ValueError("changed training originals")
            files[str(path)] = expected
    fit = fit_physical_candidate(blocks, session_id=protocol["session_id"])
    fitted = dict(
        blocks=blocks,
        calibration=fit,
        session_id=protocol["session_id"],
        context_hash=context,
        case_files=files,
        study_content_hash=p["content_hash"],
    )
    verify_training_files(fitted)
    return fitted


def verify_training_files(fitted):
    for path, expected in fitted["case_files"].items():
        if sha(read_regular(Path(path), 4 * 1024 * 1024)) != expected:
            raise ValueError("frozen training originals changed")


def score_source(fitted, source, *, block_id, session_id):
    """No plan, recipe, outcome truth or query label is an operand to numerical scoring."""
    verify_training_files(fitted)
    rebuilt = fit_physical_candidate(fitted["blocks"], session_id=fitted["session_id"])
    if payload_hash(rebuilt) != payload_hash(fitted["calibration"]):
        raise ValueError("frozen calibration changed")
    return score_physical_candidate(
        source,
        fitted["blocks"],
        session_id=fitted["session_id"],
        query_session_id=session_id,
        query_block_id=block_id,
        context_hash=fitted["context_hash"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--producer", type=Path, required=True)
    parser.add_argument("--query", type=Path)
    parser.add_argument("--block")
    parser.add_argument("--session")
    args = parser.parse_args()
    fit = build_calibration(args.study, args.producer)
    if args.query:
        if not args.block or not args.session:
            raise ValueError("explicit query context required")
        inspect_case(args.query, args.producer)
        result = score_source(
            fit,
            read_regular(args.query / "acquisition.json", 4 * 1024 * 1024).decode(),
            block_id=args.block,
            session_id=args.session,
        )
    else:
        result = fit["calibration"]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
