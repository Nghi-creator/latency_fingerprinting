"""Current passive telemetry ingestion commands; no historical study dependency."""

import sys
import tempfile
from pathlib import Path
from typing import get_args

from ..adapters.pixelated_bundle_io import MAX_ARCHIVE_BYTES
from ..adapters.pixelated_measurement_samples import load_pixelated_measurement_samples
from ..adapters.pixelated_observation import ingest_pixelated_v2
from ..adapters.pixelated_passive_run import (
    ingest_pixelated_passive_run,
    inspect_fixed_window_coverage,
)
from ..adapters.pixelated_source_local import ingest_pixelated_source_local
from ..adapters.pixelated_windows import WindowBounds, ingest_pixelated_windows
from ..calibration.passive_run import WINDOW_COUNT, WINDOW_DURATION_MS
from ..json_io import canonical_json, canonical_payload_bytes, decode_bounded_json, load_model_file
from ..models import ContextKey, MetricSource, PassiveWindowPhase, ProvenanceKind
from ..models.support import ConfounderCode
from ..output import write_output
from ..profile_matching.policy_release import DIAGNOSTIC_FEATURES, SCORING_FEATURES
from .profile_commands import _Operands


def _arguments(parser, *, inspection_only=False, require_comparison_id=True):
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument(
        "--phase", choices=[phase.value for phase in PassiveWindowPhase], required=True
    )
    parser.add_argument("--comparison-case-id", required=require_comparison_id)
    if inspection_only:
        return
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
    run = subparsers.add_parser(
        "ingest-pixelated-run", help="adopt six fixed event-anchored passive windows"
    )
    run.add_argument("--bundle", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    _arguments(run, require_comparison_id=False)
    run.set_defaults(handler=_window, source_local=False, fixed_run=True)
    inspect = subparsers.add_parser(
        "inspect-pixelated-run", help="inspect fixed coverage and legacy anchors"
    )
    inspect.add_argument("--bundle", type=Path, required=True)
    inspect.add_argument("--output", type=Path, required=True)
    inspect.add_argument("--start-ms", type=int, default=0)
    _arguments(inspect, inspection_only=True, require_comparison_id=False)
    inspect.set_defaults(handler=_inspect_run)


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
            if getattr(args, "fixed_run", False):
                result = ingest_pixelated_passive_run(path, **arguments)
            elif args.source_local:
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


def _inspect_run(args):
    """Read a pinned native archive; report exact anchors, never create calibration evidence."""
    operands = _Operands()
    try:
        if not 0 <= args.start_ms <= 2**53 - 1 - WINDOW_COUNT * WINDOW_DURATION_MS:
            raise ValueError("invalid protocol start")
        context = operands.read(args.context, _Context)
        payload = operands.read_bytes(args.bundle, MAX_ARCHIVE_BYTES)
        with tempfile.TemporaryDirectory(prefix="passive-inspect-") as temporary:
            path = Path(temporary).resolve() / "bundle.tar"
            path.write_bytes(payload)
            raw = load_pixelated_measurement_samples(
                path,
                context=context,
                phase=PassiveWindowPhase(args.phase),
                comparison_case_id=args.comparison_case_id,
                include_adoption_metadata=True,
                inspection_only=True,
            )
            browser = next(
                series
                for series in raw.series.values()
                if series.source == MetricSource.BROWSER_WEBRTC
            )
            anchors = {sample.elapsed_ms for sample in browser.samples}
            required = [args.start_ms + i * WINDOW_DURATION_MS for i in range(WINDOW_COUNT + 1)]
            missing = [anchor for anchor in required if anchor not in anchors]
            # Reuse the actual adopter on the same pinned bytes. Timing alone cannot
            # prove packet continuity or complete measurements in every window.
            coverage = inspect_fixed_window_coverage(raw)
            ingestible = False
            if coverage["ready"]:
                try:
                    ingest_pixelated_passive_run(
                        path,
                        context=context,
                        phase=PassiveWindowPhase(args.phase),
                        comparison_case_id=args.comparison_case_id,
                    )
                except ValueError:
                    pass  # Keep timing and support diagnostics for rejected captures.
                else:
                    ingestible = True
            metadata = raw.adoption
            report = {
                "kind": "pixelated_protocol_preflight",
                "inspection_only": True,
                "warnings": list(raw.warnings),
                "run_id": metadata.run_id,
                "bundle_content_hash": "sha256:" + raw.checksum,
                "clock_provenance": raw.clock_provenance,
                "observed_start_ms": raw.elapsed_start_ms,
                "observed_end_ms": raw.elapsed_end_ms,
                "observed_span_ms": raw.elapsed_end_ms - raw.elapsed_start_ms,
                "required_anchors_ms": required,
                "missing_exact_browser_anchors_ms": missing,
                "exact_anchor_check_passed": not missing,
                "fixed_recording_coverage": coverage,
                "fixed_run_ingestible": ingestible,
                "private_acquisition_inspection_only": raw.private_acquisition,
                "producer_invalid_reason_codes": list(metadata.invalid_reason_codes),
                "sources": {
                    source.value: support.model_dump(mode="json")
                    for source, support in metadata.sources.items()
                },
                "scoring_metrics": {name: _metric_counts(raw, name) for name in SCORING_FEATURES},
                "diagnostic_metrics": {
                    name: _metric_counts(raw, name) for name in DIAGNOSTIC_FEATURES
                },
            }
        write_output(
            args.output, canonical_payload_bytes(report), target_guard=operands.protect_target
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise ValueError("inspect-pixelated-run: invalid_input_or_output") from None


def _metric_counts(raw, name):
    samples = raw.series[name].samples
    return {
        "raw_row_count": len(samples),
        "numeric_available_count": sum(
            sample.available and sample.value is not None for sample in samples
        ),
        "declared_state": raw.adoption.metric_declarations[name],
    }
