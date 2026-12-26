"""Explicit bounded local profile CLI with protected inputs and pinned atomic output."""

from pathlib import Path

from ..json_io import canonical_payload_bytes
from ..output import InputOperands, write_output
from ..profiles.lifecycle import LifecycleReview
from ..profiles.operations import (
    _build_profile_snapshot,
    create_profile_snapshot,
    transition_profile_snapshot,
)
from ..profiles.policy import ProfilePolicy
from ..profiles.snapshot import ProfileSnapshot


def register_profile_commands(subparsers):
    create = subparsers.add_parser(
        "create-profile-snapshot", help="create an approved-policy draft"
    )
    create.add_argument("--policy", type=Path, required=True)
    create.add_argument("--output", type=Path, required=True)
    create.set_defaults(profile_operation="create", handler=_run)

    build = subparsers.add_parser(
        "build-profiles", help="build profiles from training runs in a saved calibration dataset"
    )
    build.add_argument("--directory", type=Path, required=True)
    build.add_argument("--policy", type=Path, required=True)
    build.add_argument("--parent", type=Path)
    build.add_argument("--expected-split-id")
    build.add_argument("--expected-dataset-content-hash")
    build.add_argument("--output", type=Path, required=True)
    build.set_defaults(profile_operation="build", handler=_run)

    transition = subparsers.add_parser(
        "transition-profile-snapshot", help="withdraw or supersede a profile revision"
    )
    transition.add_argument("--snapshot", type=Path, required=True)
    transition.add_argument(
        "--operation", choices=("mark_stale", "reject", "supersede"), required=True
    )
    transition.add_argument("--reason", required=True)
    transition.add_argument("--review", type=Path, required=True)
    transition.add_argument("--replacement", type=Path)
    transition.add_argument("--output", type=Path, required=True)
    transition.set_defaults(profile_operation="transition", profile_parser=transition, handler=_run)


def _run(args):
    name = dict(
        create="create-profile-snapshot",
        build="build-profiles",
        transition="transition-profile-snapshot",
    )[args.profile_operation]
    if args.profile_operation == "transition" and (
        (args.operation == "supersede") != (args.replacement is not None)
    ):
        args.profile_parser.error("--replacement is required only for supersede")
    operands = InputOperands()
    try:
        if args.profile_operation == "create":
            result = create_profile_snapshot(operands.read(args.policy, ProfilePolicy))
        elif args.profile_operation == "build":
            result, origin, files = _build_profile_snapshot(
                args.directory,
                operands.read(args.policy, ProfilePolicy),
                parent=operands.read(args.parent, ProfileSnapshot)
                if args.parent is not None
                else None,
                expected_split_id=args.expected_split_id,
                expected_dataset_content_hash=args.expected_dataset_content_hash,
            )
            operands.directories.add(origin)
            operands.files.update(files)
        else:
            result = transition_profile_snapshot(
                operands.read(args.snapshot, ProfileSnapshot),
                operation=args.operation,
                reason_code=args.reason,
                review=operands.read(args.review, LifecycleReview),
                replacement=operands.read(args.replacement, ProfileSnapshot)
                if args.replacement is not None
                else None,
            )
        write_output(
            args.output,
            canonical_payload_bytes(result.model_dump(mode="json")),
            target_guard=operands.protect_target,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise ValueError(name + ": invalid_input_or_output") from None
