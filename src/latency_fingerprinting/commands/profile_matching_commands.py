"""Linked profile matching with input protection and private atomic output."""

import sys
from pathlib import Path

from ..json_io import canonical_payload_bytes
from ..output import InputOperands, write_output
from ..profile_matching.operations import _evaluate_profile_snapshot, _match_profile_snapshot
from ..profile_matching.policy import ProfileMatchPolicy
from ..profile_matching.policy_release import SCORING_FEATURES, current_policy_payload
from ..profiles.policy_release import passive_run_policy_payload
from ..profiles.snapshot import ProfileSnapshot


def register_profile_matching_commands(subparsers):
    policy_export = subparsers.add_parser(
        "show-passive-profile-policy", help="print the current passive profile policy"
    )
    policy_export.set_defaults(handler=_show_passive_policy)
    match_export = subparsers.add_parser(
        "show-passive-match-policy", help="print the current passive matching policy"
    )
    match_export.set_defaults(handler=_show_match_policy)
    for name in ("match-profiles", "evaluate-profiles"):
        parser = subparsers.add_parser(
            name,
            help=(
                "compare a held-out run with fitted profiles"
                if name == "match-profiles"
                else "evaluate fitted profiles against calibration runs"
            ),
        )
        for argument in ("directory", "snapshot", "output"):
            parser.add_argument("--" + argument, type=Path, required=True)
        parser.add_argument("--policy", type=Path, help="explicit current passive matching policy")
        parser.add_argument(
            "--require-all-scoring",
            action="store_true",
            help="fail without writing results if any decision lacks the full scoring set",
        )
        parser.add_argument("--expected-split-id")
        parser.add_argument("--expected-dataset-content-hash")
        if name == "match-profiles":
            parser.add_argument("--query-entry-id", required=True)
        else:
            parser.add_argument(
                "--mode",
                choices=("validation", "final_test", "leave_training_group_out"),
                required=True,
            )
        parser.set_defaults(profile_matching_command=name, handler=_run)


class _IncompleteScoring(ValueError):
    """Report a missing decision or incomplete feature inventory without exposing inputs."""


def _require_full_scoring(decisions):
    if any("zero_scoring_dispersion" in d.reason_codes for d in decisions):
        raise _IncompleteScoring(
            "zero scoring dispersion: raw MAD cannot standardize all twelve metrics"
        )
    if not decisions or any(
        tuple(decision.common_feature_names) != SCORING_FEATURES for decision in decisions
    ):
        raise _IncompleteScoring("expected all twelve common scoring features for every decision")


def _run(args):
    operands = InputOperands()
    try:
        snapshot = operands.read(args.snapshot, ProfileSnapshot)
        policy = (
            operands.read(args.policy, ProfileMatchPolicy)
            if args.policy is not None
            else ProfileMatchPolicy.model_validate(current_policy_payload())
        )
        kwargs = dict(
            expected_split_id=args.expected_split_id,
            expected_dataset_content_hash=args.expected_dataset_content_hash,
        )
        if args.profile_matching_command == "match-profiles":
            result, origin, files = _match_profile_snapshot(
                args.directory, snapshot, policy, query_entry_id=args.query_entry_id, **kwargs
            )
        else:
            result, origin, files = _evaluate_profile_snapshot(
                args.directory, snapshot, policy, mode=args.mode, **kwargs
            )
        if args.require_all_scoring:
            decisions = (
                [result.decision]
                if args.profile_matching_command == "match-profiles"
                else result.decisions
            )
            _require_full_scoring(decisions)
        operands.directories.add(origin)
        operands.files.update(files)
        write_output(
            args.output,
            canonical_payload_bytes(result.model_dump(mode="json")),
            target_guard=operands.protect_target,
        )
    except _IncompleteScoring:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise ValueError(args.profile_matching_command + ": invalid_input_or_output") from None


def _show_passive_policy(_args):
    sys.stdout.buffer.write(canonical_payload_bytes(passive_run_policy_payload()) + b"\n")


def _show_match_policy(_args):
    sys.stdout.buffer.write(canonical_payload_bytes(current_policy_payload()) + b"\n")
