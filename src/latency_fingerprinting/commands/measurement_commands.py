"""Current passive telemetry ingestion commands; no historical study dependency."""

import sys
import tempfile
from pathlib import Path
from typing import get_args

from ..adapters.pixelated_bundle_io import MAX_ARCHIVE_BYTES
from ..adapters.pixelated_observation import ingest_pixelated_v2
from ..adapters.pixelated_source_local import ingest_pixelated_source_local
from ..adapters.pixelated_windows import WindowBounds, ingest_pixelated_windows
from ..json_io import canonical_json, canonical_payload_bytes, decode_bounded_json, load_model_file
from ..models import ContextKey, PassiveWindowPhase, ProvenanceKind
from ..models.support import ConfounderCode
from ..output import write_output
from .profile_commands import _Operands


def _arguments(parser):
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument(
        "--phase", choices=[phase.value for phase in PassiveWindowPhase], required=True
    )
    parser.add_argument("--comparison-case-id", required=True)
    parser.add_argument(
        "--provenance",
        choices=[kind.value for kind in ProvenanceKind if kind != ProvenanceKind.SYNTHETIC],
        default="controlled_real",
    )
    parser.add_argument(
        "--confounder-code", action="append", default=[], choices=get_args(ConfounderCode)
    )


def register_measurement_commands(subparsers):
    adopt = subparsers.add_parser(
        "ingest-pixelated-v2", help="adopt raw passive observation evidence"
    )
    adopt.add_argument("bundle", type=Path)
    _arguments(adopt)
    adopt.set_defaults(handler=_adopt)
    window = subparsers.add_parser(
        "ingest-pixelated-window", help="extract an exact-anchor passive observation window"
    )
    window.add_argument("--bundle", type=Path, required=True)
    window.add_argument("--output", type=Path, required=True)
    _arguments(window)
    window.add_argument("--start-ms", type=int, required=True)
    window.add_argument("--end-ms", type=int, required=True)
    window.set_defaults(handler=_window, source_local=False)
    local = subparsers.add_parser(
        "ingest-pixelated-source-local", help="adopt a declared source-local passive phase"
    )
    local.add_argument("--bundle", type=Path, required=True)
    local.add_argument("--output", type=Path, required=True)
    _arguments(local)
    local.set_defaults(handler=_window, source_local=True)


def _kwargs(args, context):
    return dict(
        context=context,
        phase=PassiveWindowPhase(args.phase),
        comparison_case_id=args.comparison_case_id,
        provenance=ProvenanceKind(args.provenance),
        confounder_codes=args.confounder_code,
    )


def _adopt(args):
    window = ingest_pixelated_v2(
        args.bundle, **_kwargs(args, load_model_file(args.context, ContextKey))
    )
    sys.stdout.write(canonical_json(window))


class _Context:
    @staticmethod
    def model_validate_json(raw):
        return ContextKey.model_validate(decode_bounded_json(raw))


def _window(args):
    operands = _Operands()
    try:
        context = operands.read(args.context, _Context)
        raw = operands.read_bytes(args.bundle, MAX_ARCHIVE_BYTES)
        with tempfile.TemporaryDirectory(prefix="passive-window-") as temporary:
            path = Path(temporary).resolve() / "bundle.tar"
            path.write_bytes(raw)
            arguments = _kwargs(args, context)
            if args.source_local:
                result = ingest_pixelated_source_local(path, **arguments)
            else:
                result = ingest_pixelated_windows(
                    path,
                    windows=[WindowBounds(start_ms=args.start_ms, end_ms=args.end_ms)],
                    **arguments,
                )[0]
        write_output(
            args.output,
            canonical_payload_bytes(result.model_dump(mode="json", by_alias=True)),
            target_guard=operands.protect_target,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise ValueError(f"{args.command}: invalid_input_or_output") from None
