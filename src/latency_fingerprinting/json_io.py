"""Bounded JSON input and deterministic contract serialization helpers."""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

MAX_CONTRACT_JSON_BYTES = 10 * 1024 * 1024
MAX_JSON_NESTING_DEPTH = 128

ModelT = TypeVar("ModelT", bound=BaseModel)


def canonical_json(model: BaseModel) -> str:
    """Serialize a contract record as deterministic, newline-terminated JSON."""

    payload = model.model_dump(mode="json", by_alias=True)
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def canonical_payload_bytes(payload: dict) -> bytes:
    return (
        json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    ).encode("utf-8")


def payload_hash(payload: dict) -> str:
    return "sha256:" + hashlib.sha256(canonical_payload_bytes(payload)).hexdigest()


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_non_finite_constant(value: str) -> None:
    raise ValueError(f"JSON number must be finite, received {value}")


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"JSON number must be finite, received {value}")
    return number


def _reject_excessive_nesting(text: str) -> None:
    depth = 0
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character in "[{":
            depth += 1
            if depth > MAX_JSON_NESTING_DEPTH:
                raise ValueError(
                    f"JSON nesting exceeds the maximum depth of {MAX_JSON_NESTING_DEPTH}"
                )
        elif character in "]}":
            depth -= 1


def strict_json_loads(text: str) -> Any:
    """Decode standards-compliant JSON while rejecting ambiguous object keys."""

    _reject_excessive_nesting(text)
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_finite_constant,
            parse_float=_finite_float,
        )
    except RecursionError as error:
        raise ValueError("JSON nesting exceeds the decoder's safe limit") from error


def decode_bounded_json(data):
    """Read previously bounded JSON bytes or text using the artifact depth limit."""
    if isinstance(data, (bytes, bytearray)):
        if len(data) > MAX_CONTRACT_JSON_BYTES:
            raise ValueError("trace JSON exceeds byte limit")
        data = data.decode("utf-8")
    if not isinstance(data, str):
        raise ValueError("trace JSON must be text or UTF-8 bytes")
    if len(data.encode("utf-8")) > MAX_CONTRACT_JSON_BYTES:
        raise ValueError("trace JSON exceeds byte limit")
    depth, quoted, escaped = 0, False, False
    for char in data:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > 32:
                raise ValueError("trace JSON exceeds depth 32")
        elif char in "]}":
            depth -= 1
    return strict_json_loads(data)


def read_bounded_file(source, maximum):
    """Read bounded bytes from an already-open regular file."""
    metadata = os.fstat(source.fileno())
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum:
        raise ValueError("input must be a bounded regular file")
    payload = source.read(maximum + 1)
    if len(payload) > maximum:
        raise ValueError("input exceeds byte limit")
    return payload


def read_bounded_text(
    path: Path,
    *,
    maximum_bytes: int = MAX_CONTRACT_JSON_BYTES,
) -> str:
    """Read one UTF-8 file with a pre- and post-read size bound."""

    if maximum_bytes <= 0:
        raise ValueError("maximum_bytes must be greater than zero")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError("JSON input must be a regular file")
        if metadata.st_size > maximum_bytes:
            raise ValueError(
                f"JSON file is too large: {path} ({metadata.st_size} bytes; max {maximum_bytes})"
            )
        with os.fdopen(descriptor, "rb", closefd=False) as source:
            payload = source.read(maximum_bytes + 1)
    finally:
        os.close(descriptor)
    if len(payload) > maximum_bytes:
        raise ValueError(
            f"JSON file is too large: {path} ({len(payload)} bytes; max {maximum_bytes})"
        )
    try:
        return payload.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"JSON file is not valid UTF-8: {path}: {error}") from error


def load_json_file(path: Path, *, maximum_bytes: int = MAX_CONTRACT_JSON_BYTES) -> Any:
    return strict_json_loads(read_bounded_text(path, maximum_bytes=maximum_bytes))


def load_model_file(path: Path, model: type[ModelT]) -> ModelT:
    """Load a contract model using its bounded, duplicate-key-safe reader."""

    from .contracts import ArtifactModel

    text = read_bounded_text(path)
    if issubclass(model, ArtifactModel):
        return model.model_validate_json(text)
    return model.model_validate(strict_json_loads(text))


__all__ = [
    "canonical_json",
    "decode_bounded_json",
    "canonical_payload_bytes",
    "payload_hash",
    "MAX_CONTRACT_JSON_BYTES",
    "MAX_JSON_NESTING_DEPTH",
    "load_json_file",
    "load_model_file",
    "read_bounded_file",
    "read_bounded_text",
    "strict_json_loads",
]
