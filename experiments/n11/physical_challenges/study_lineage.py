"""Carry the original approval, terminal state and complete closed study ID ledger."""

import re
from pathlib import Path

from experiments.n11.physical_challenges.processor import load_study, read
from experiments.n11.physical_challenges.qualify import read_regular, sha
from latency_fingerprinting.json_io import strict_json_loads

KIND = "closed_physical_challenge_study_v1"
ERROR = "closed approved study and complete carried exclusion ledger required"


def prior_study_exclusion_chain(prior_directory, exclusion_bytes):
    try:
        prior = Path(prior_directory).resolve()
        original = read_regular(prior / "study.json", 8 * 1024 * 1024)
        p, protocol = load_study(prior / "study.json")
        auth = read(prior / "authorization.json", 65536)
        attempt = read(prior / "study.attempt.json", 65536)
        terminal_raw = read_regular(prior / "study-result.json", 1024 * 1024)
        terminal = strict_json_loads(terminal_raw.decode())
        base_raw = read_regular(prior / "exclusions.json", 1024 * 1024)
        base = strict_json_loads(base_raw.decode())["excluded_case_ids"]
        carried = strict_json_loads(exclusion_bytes.decode())
        ids = [c["acquisition_id"] for c in p["cases"]]
        require = (
            p["scope"] == "thirty_case_physical_challenge_study_only"
            and p["maximum_acquisitions"] == 30
            and p["retry_allowed"] is False
            and p["stop_on_failure"] is True
            and auth.get("state") == "approved"
            and auth.get("study_sha256") == sha(original)
            and auth.get("scope") == p["scope"]
            and auth.get("maximum_acquisitions") == 30
            and auth.get("retry_allowed") is False
            and attempt["study_content_hash"] == p["content_hash"]
            and terminal["method"] == p["method"]
            and terminal["study_content_hash"] == p["content_hash"]
            and terminal["state"]
            in ("failed_closed", "calibration_unavailable_closed", "completed")
            and len(terminal["cases"]) == len(ids) == len(set(ids)) == 30
            and p["exclusions_sha256"] == sha(base_raw)
            and len(base) == len(set(base)) == p["excluded_prior_ids"]
            and base == protocol["excluded_case_ids"]
            and not set(base) & set(ids)
            and carried.get("retry_allowed") is False
            and carried["excluded_case_ids"] == sorted(set(base) | set(ids))
            and read_regular(prior / "exclusions-next.json", 1024 * 1024) == exclusion_bytes
        )
        if not require:
            raise ValueError(ERROR)
        states = []
        for planned, row in zip(p["cases"], terminal["cases"], strict=True):
            if any(row[k] != planned[k] for k in ("acquisition_id", "role", "block_id", "recipe")):
                raise ValueError(ERROR)
            states.append(
                {"verified": "v", "failed_or_uncertain": "f", "unstarted": "u"}[row["status"]]
            )
        sequence = "".join(states)
        if re.fullmatch("v*f?u*", sequence) is None:
            raise ValueError(ERROR)
        if terminal["state"] == "completed" and (
            sequence != "v" * 30 or terminal["failure"] is not None
        ):
            raise ValueError(ERROR)
        if terminal["state"] == "calibration_unavailable_closed" and (
            sequence != "v" * 18 + "u" * 12 or terminal["failure"] is not None
        ):
            raise ValueError(ERROR)
        if terminal["state"] == "failed_closed" and not isinstance(terminal["failure"], str):
            raise ValueError(ERROR)
        return dict(
            kind=KIND,
            prior_directory=str(prior),
            prior_study_sha256=sha(original),
            prior_terminal_sha256=sha(terminal_raw),
            exclusions_sha256=sha(exclusion_bytes),
            excluded_prior_ids=len(carried["excluded_case_ids"]),
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError(ERROR) from None
