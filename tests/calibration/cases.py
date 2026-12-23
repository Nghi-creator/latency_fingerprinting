"""Hand-authored evidence/count expectations; hashing uses only the standard library."""

import hashlib
import json

HASH = "sha256:" + "a" * 64
RELEASE = "passive-calibration-evidence-v2"


def canonical(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def group_id(names):
    return "group-" + digest({"source_ids": sorted(names)})


def seal_dataset(payload):
    split = payload["split"]
    split["split_id"] = "split-" + digest(
        {key: split[key] for key in ("mode", "protocol_sha256", "assignments")}
    )
    content = digest({k: v for k, v in payload.items() if k not in ("dataset_id", "content_hash")})
    payload.update(dataset_id="dataset-" + content, content_hash="sha256:" + content)
    return payload


def dataset():
    return {
        "schema_version": "calibration-dataset-v2",
        "method_release": RELEASE,
        "dataset_id": "dataset-" + "0" * 64,
        "content_hash": HASH,
        "artifacts": [],
        "sources": [],
        "derivations": [],
        "reviews": [],
        "entries": [],
        "split": {
            "split_id": "split-" + "0" * 64,
            "mode": "prospective",
            "protocol_sha256": HASH,
            "assignments": [],
            "freeze_review_id": None,
        },
    }


def seal_report(payload):
    payload["report_id"] = "calibration-report-" + digest(
        {k: v for k, v in payload.items() if k != "report_id"}
    )
    return payload
