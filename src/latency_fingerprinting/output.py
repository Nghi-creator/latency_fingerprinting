"""Atomic local output through pinned no-follow directory descriptors."""

import os
import stat
import uuid
from pathlib import Path

from .adapters.pixelated_bundle_io import _open_bundle
from .json_io import MAX_CONTRACT_JSON_BYTES, read_bounded_file


def _identity(metadata):
    return metadata.st_dev, metadata.st_ino


class InputOperands:
    """Track pinned input identities and guard the atomic output target."""

    def __init__(self):
        self.names, self.files, self.directories = set(), set(), set()

    def read_bytes(self, path, maximum):
        path = Path(path).absolute()
        parent = _open_bundle(path.parent)
        try:
            descriptor = os.open(
                path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent
            )
            try:
                self.names.add((_identity(os.fstat(parent)), path.name))
                self.files.add(_identity(os.fstat(descriptor)))
                with os.fdopen(descriptor, "rb", closefd=False) as source:
                    raw = read_bounded_file(source, maximum)
            finally:
                os.close(descriptor)
        finally:
            os.close(parent)
        return raw

    def read(self, path, model):
        return model.model_validate_json(self.read_bytes(path, MAX_CONTRACT_JSON_BYTES))

    def protect_target(self, parent, name, metadata):
        origin = _identity(os.fstat(parent))
        if (
            origin in self.directories
            or (origin, name) in self.names
            or (metadata is not None and _identity(metadata) in self.files)
        ):
            raise ValueError("output overlaps an input")


def write_output(path: Path, payload: bytes, *, target_guard=None):
    if len(payload) > MAX_CONTRACT_JSON_BYTES:
        raise ValueError("trace output exceeds byte limit")
    path = Path(path).absolute()
    parent = _open_bundle(path.parent)
    temporary = f".n4-{uuid.uuid4().hex}.tmp"
    created = False
    try:
        if not stat.S_ISDIR(os.fstat(parent).st_mode):
            raise ValueError("output parent must be a directory")
        try:
            metadata = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            metadata = None
        if metadata is not None and not stat.S_ISREG(metadata.st_mode):
            raise ValueError("output must be a regular file")
        if target_guard is not None:
            target_guard(parent, path.name, metadata)
        fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=parent,
        )
        created = True
        try:
            with os.fdopen(fd, "wb", closefd=False) as target:
                target.write(payload)
                target.flush()
                os.fsync(target.fileno())
        finally:
            os.close(fd)
        os.replace(temporary, path.name, src_dir_fd=parent, dst_dir_fd=parent)
        created = False
    finally:
        try:
            if created:
                os.unlink(temporary, dir_fd=parent)
        finally:
            os.close(parent)
