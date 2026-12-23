"""Bounded no-follow reading of standalone validated stage trace JSON."""

import os
from pathlib import Path

from ..adapters.pixelated_bundle_io import _open_bundle
from ..json_io import MAX_CONTRACT_JSON_BYTES, decode_bounded_json, read_bounded_file
from .browser import StageTraceRecordV2, parse_trace_record
from .trace import StageTraceRecord


def read_trace_record(path: Path) -> StageTraceRecord | StageTraceRecordV2:
    try:
        descriptor = _open_bundle(Path(path))
        try:
            with os.fdopen(descriptor, "rb", closefd=False) as source:
                payload = read_bounded_file(source, MAX_CONTRACT_JSON_BYTES)
        finally:
            os.close(descriptor)
        return parse_trace_record(decode_bounded_json(payload))
    except (OSError, ValueError):
        raise ValueError("invalid_trace_record") from None
