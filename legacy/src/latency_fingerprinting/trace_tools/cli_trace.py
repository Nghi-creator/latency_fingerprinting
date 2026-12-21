"""Additive standalone stage trace commands, with atomic output and fixed errors."""

from pathlib import Path

from ..json_io import canonical_json


def _ingest_trace(args):
    from ..output import write_output
    from .bundle import ingest_trace_bundle

    try:
        trace = ingest_trace_bundle(args.bundle)
        write_output(args.output, canonical_json(trace).encode("utf-8"))
    except (OSError, ValueError):
        raise ValueError("ingest-trace: invalid_input_or_output") from None


def _inspect_trace(args):
    from ..output import write_output
    from .input import read_trace_record
    from .reconstruct import reconstruct_trace

    try:
        summary = reconstruct_trace(read_trace_record(args.trace))
        write_output(args.output, canonical_json(summary).encode("utf-8"))
    except (OSError, ValueError):
        raise ValueError("inspect-trace: invalid_input_or_output") from None


def register_trace_commands(subparsers):
    parser = subparsers.add_parser(
        "ingest-trace", help="adopt a standalone v1/v2 stage trace (legacy)"
    )
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.set_defaults(handler=_ingest_trace)
    inspect = subparsers.add_parser(
        "inspect-trace", help="reconstruct same-domain v1/v2 stage timing (legacy)"
    )
    inspect.add_argument("--trace", type=Path, required=True)
    inspect.add_argument("--output", type=Path, required=True)
    inspect.set_defaults(handler=_inspect_trace)
