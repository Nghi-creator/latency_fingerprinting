"""Additive experiment inspection with private atomic output and fixed failures."""

import json
from pathlib import Path

from ..json_io import canonical_json
from ..observability.output import write_trace_output
from ..scenarios.inspect import inspect_experiment_bundle


def _inspect(args):
    try:
        inspected = inspect_experiment_bundle(args.bundle)
        write_trace_output(args.output, canonical_json(inspected.result).encode("utf-8"))
    except (OSError, ValueError):
        raise ValueError("inspect-experiment: invalid_input_or_output") from None


def register_experiment_commands(subparsers):
    parser = subparsers.add_parser(
        "inspect-experiment", help="verify linked v1/v2 experiment evidence"
    )
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.set_defaults(handler=_inspect)
    witness = subparsers.add_parser(
        "inspect-contention-witness",
        help="inspect the separate prospective matched-control witness",
    )
    witness.add_argument("--directory", type=Path, required=True)
    witness.add_argument("--output", type=Path, required=True)
    witness.set_defaults(handler=_inspect_witness)
    compatibility = subparsers.add_parser(
        "inspect-cadence-compatibility", help="inspect fixture-only cadence/stage compatibility"
    )
    compatibility.add_argument("--report", type=Path, required=True)
    compatibility.add_argument("--output", type=Path, required=True)
    compatibility.set_defaults(handler=_inspect_compatibility)
    fault_case = subparsers.add_parser(
        "inspect-fault-cadence", help="inspect owned fault/action coexistence only"
    )
    fault_case.add_argument("--report", type=Path, required=True)
    fault_case.add_argument("--output", type=Path, required=True)
    fault_case.set_defaults(handler=_inspect_fault_cadence)
    for command, study in (
        ("inspect-short-effect-case", False),
        ("inspect-short-effect-study", True),
    ):
        short = subparsers.add_parser(command, help="inspect prospective short engineering effects")
        short.add_argument("--directory" if study else "--report", type=Path, required=True)
        short.add_argument("--output", type=Path, required=True)
        short.set_defaults(handler=_inspect_short_effect, short_study=study)
    observer_case = subparsers.add_parser(
        "inspect-stage-observer-case", help="inspect one diagnostic observer case"
    )
    observer_case.add_argument("--report", type=Path, required=True)
    observer_case.add_argument("--output", type=Path, required=True)
    observer_case.set_defaults(handler=_inspect_observer, observer_study=False)
    observer_study = subparsers.add_parser(
        "inspect-stage-observer-study", help="inspect the fixed four-case observer contrast"
    )
    observer_study.add_argument("--directory", type=Path, required=True)
    observer_study.add_argument("--output", type=Path, required=True)
    observer_study.set_defaults(handler=_inspect_observer, observer_study=True)


def _inspect_witness(args):
    from ..scenarios.contention_witness import inspect_contention_witness

    try:
        report = inspect_contention_witness(args.directory)
        write_trace_output(
            args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode("utf-8")
        )
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("inspect-contention-witness: invalid_input_or_output") from None


def _inspect_compatibility(args):
    from ..live_probes.cadence_compatibility import inspect_cadence_compatibility
    from ..observability.json import decode_trace_json
    from ..scenarios.campaign import _snapshot

    try:
        if args.report.resolve() == args.output.resolve():
            raise ValueError("separate output required")
        result = inspect_cadence_compatibility(
            decode_trace_json(_snapshot(args.report, 16 * 1024 * 1024))
        )
        write_trace_output(
            args.output, (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError):
        raise ValueError("inspect-cadence-compatibility: invalid_input_or_output") from None


def _inspect_observer(args):
    from ..live_probes.stage_observer_contrast import inspect_observer_case, inspect_observer_study
    from ..observability.json import decode_trace_json
    from ..scenarios.campaign import _snapshot

    try:
        if args.observer_study:
            protected = [
                args.directory / name
                for name in (
                    "plan.json",
                    "review.json",
                    "index.json",
                    *[
                        f"slot-{i}{suffix}.json"
                        for i in range(1, 5)
                        for suffix in ("", "-failed", "-inspection")
                    ],
                )
            ]
            if args.output.resolve() in {p.resolve() for p in protected}:
                raise ValueError("protected observer input")
            result = inspect_observer_study(args.directory)
        else:
            if args.output.resolve() == args.report.resolve():
                raise ValueError("separate observer output required")
            result = inspect_observer_case(
                decode_trace_json(_snapshot(args.report, 16 * 1024 * 1024))
            )
        write_trace_output(
            args.output, (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError):
        raise ValueError("inspect-stage-observer: invalid_input_or_output") from None


def _inspect_fault_cadence(args):
    from ..live_probes.fault_cadence import inspect_fault_cadence
    from ..observability.json import decode_trace_json
    from ..scenarios.campaign import _snapshot

    try:
        if args.report.resolve() == args.output.resolve():
            raise ValueError("separate fault output required")
        result = inspect_fault_cadence(decode_trace_json(_snapshot(args.report, 16 * 1024 * 1024)))
        write_trace_output(
            args.output, (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError):
        raise ValueError("inspect-fault-cadence: invalid_input_or_output") from None


def _inspect_short_effect(args):
    from ..live_probes.short_effect import inspect_short_case, inspect_short_study
    from ..observability.json import decode_trace_json
    from ..scenarios.campaign import _snapshot

    try:
        if args.short_study:
            protected = [
                args.directory / n
                for n in (
                    "plan.json",
                    "review.json",
                    "index.json",
                    *[
                        f"slot-{i}{suffix}.json"
                        for i in range(1, 5)
                        for suffix in ("", "-failed", "-inspection")
                    ],
                )
            ]
            if args.output.resolve() in {p.resolve() for p in protected}:
                raise ValueError("protected short input")
            result = inspect_short_study(args.directory)
        else:
            if args.output.resolve() == args.report.resolve():
                raise ValueError("separate short output required")
            result = inspect_short_case(decode_trace_json(_snapshot(args.report, 16 * 1024 * 1024)))
        write_trace_output(
            args.output, (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError):
        raise ValueError("inspect-short-effect: invalid_input_or_output") from None
