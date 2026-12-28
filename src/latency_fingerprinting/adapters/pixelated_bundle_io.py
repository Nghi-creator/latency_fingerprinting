"""Safe archive and text decoding for Pixelated research bundles."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import stat
import tarfile
from collections.abc import Mapping, Set
from pathlib import Path, PurePosixPath
from typing import Any

from ..json_io import strict_json_loads
from .pixelated_archive import bounded_tar_bytes
from .pixelated_bundle_common import PixelatedBundleError

MAX_ARCHIVE_MEMBERS = 64
MAX_TEXT_FILE_BYTES = 10 * 1024 * 1024
MAX_BUNDLE_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_DECLARED_BYTES = 128 * 1024 * 1024
MAX_CSV_ROWS = 250_000


def _safe_archive_name(name: str) -> str:
    path = PurePosixPath(name)
    if not name or path.is_absolute() or ".." in path.parts:
        raise PixelatedBundleError(f"unsafe TAR member path: {name!r}")
    return path.as_posix()


def _open_bundle(path: Path) -> int:
    """Pin ancestors and open the leaf without following links or blocking on FIFOs."""
    path = path.absolute()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent_fd = os.open(path.anchor, flags)
    try:
        for component in path.parts[1:-1]:
            child_fd = os.open(component, flags, dir_fd=parent_fd)
            os.close(parent_fd)
            parent_fd = child_fd
        return os.open(
            path.name or path.anchor,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=parent_fd,
        )
    finally:
        os.close(parent_fd)


class _StrictTarInfo(tarfile.TarInfo):
    """Do not let invalid later headers masquerade as the end of an archive."""

    @classmethod
    def fromtarfile(cls, archive):
        try:
            member = super().fromtarfile(archive)
        except (tarfile.InvalidHeaderError, tarfile.TruncatedHeaderError) as error:
            # TarFile.next() normally suppresses these errors after member zero.
            raise tarfile.ReadError("invalid logical TAR header") from error
        declared_size = member.pax_headers.get("size")
        if member.size < 0 or (
            declared_size is not None
            and (
                not declared_size.isascii()
                or not declared_size.isdecimal()
                or len(declared_size) > 10
                or int(declared_size) != member.size
            )
        ):
            raise tarfile.ReadError("invalid logical TAR member size")
        return member


def _read_tar(source, readable_files: Set[str]) -> dict[str, bytes]:
    archive_size = os.fstat(source.fileno()).st_size
    if archive_size > MAX_ARCHIVE_BYTES:
        raise PixelatedBundleError(
            f"TAR archive is too large: {archive_size} bytes; max {MAX_ARCHIVE_BYTES}"
        )
    try:
        payload = source.read(MAX_ARCHIVE_BYTES + 1)
        if len(payload) > MAX_ARCHIVE_BYTES:
            raise PixelatedBundleError("TAR archive is too large after reading")
        expanded = bounded_tar_bytes(
            payload, declared_limit=MAX_ARCHIVE_DECLARED_BYTES, member_limit=MAX_ARCHIVE_MEMBERS
        )
        with tarfile.open(
            fileobj=io.BytesIO(expanded), mode="r:", tarinfo=_StrictTarInfo
        ) as archive:
            return _read_tar_members(archive, readable_files)
    except (OSError, tarfile.TarError) as error:
        raise PixelatedBundleError(f"cannot read TAR archive: {error}") from error


def _read_tar_members(
    archive: tarfile.TarFile,
    readable_files: Set[str],
) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    seen_names: set[str] = set()
    readable_bytes = 0
    declared_bytes = 0
    for member_index, member in enumerate(archive, start=1):
        if member_index > MAX_ARCHIVE_MEMBERS:
            raise PixelatedBundleError(f"TAR contains more than {MAX_ARCHIVE_MEMBERS} members")
        name = _safe_archive_name(member.name)
        if name in seen_names:
            raise PixelatedBundleError(f"duplicate TAR member: {name!r}")
        seen_names.add(name)
        if member.issym() or member.islnk():
            raise PixelatedBundleError(f"TAR links are not allowed: {name!r}")
        if member.isdir():
            continue
        if not member.isfile():
            raise PixelatedBundleError(f"unsupported TAR member type: {name!r}")
        declared_bytes += member.size
        if declared_bytes > MAX_ARCHIVE_DECLARED_BYTES:
            raise PixelatedBundleError("TAR declared contents exceed the archive size limit")
        if name not in readable_files:
            continue
        if member.size > MAX_TEXT_FILE_BYTES:
            raise PixelatedBundleError(f"bundle file is too large: {name!r}")
        readable_bytes += member.size
        if readable_bytes > MAX_BUNDLE_BYTES:
            raise PixelatedBundleError("readable TAR contents exceed the bundle size limit")
        extracted = archive.extractfile(member)
        if extracted is None:
            raise PixelatedBundleError(f"cannot read TAR member: {name!r}")
        payload = extracted.read(MAX_TEXT_FILE_BYTES + 1)
        if len(payload) > MAX_TEXT_FILE_BYTES:
            raise PixelatedBundleError(f"bundle file is too large: {name!r}")
        files[name] = payload
    return files


def _read_directory(directory_fd: int, readable_files: Set[str]) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    readable_bytes = 0
    for name in sorted(readable_files):
        if PurePosixPath(name).name != name or name in {"", ".", ".."}:
            raise PixelatedBundleError(f"unsafe bundle file name: {name!r}")
        try:
            file_fd = os.open(
                name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd
            )
        except FileNotFoundError:
            continue
        except OSError as error:
            raise PixelatedBundleError(
                f"bundle links are not allowed or file unreadable: {name!r}"
            ) from error
        with os.fdopen(file_fd, "rb") as source:
            metadata = os.fstat(source.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                raise PixelatedBundleError(f"bundle file must be regular: {name!r}")
            if metadata.st_size > MAX_TEXT_FILE_BYTES:
                raise PixelatedBundleError(f"bundle file is too large: {name!r}")
            payload = source.read(MAX_TEXT_FILE_BYTES + 1)
        if len(payload) > MAX_TEXT_FILE_BYTES:
            raise PixelatedBundleError(f"bundle file is too large: {name!r}")
        readable_bytes += len(payload)
        if readable_bytes > MAX_BUNDLE_BYTES:
            raise PixelatedBundleError("readable directory contents exceed the bundle size limit")
        files[name] = payload
    return files


def read_bundle(
    path: Path,
    *,
    readable_files: Set[str],
    required_files: Set[str],
) -> dict[str, bytes]:
    try:
        descriptor = _open_bundle(Path(path))
        try:
            mode = os.fstat(descriptor).st_mode
            if stat.S_ISDIR(mode):
                files = _read_directory(descriptor, readable_files)
            elif stat.S_ISREG(mode):
                with os.fdopen(descriptor, "rb", closefd=False) as source:
                    files = _read_tar(source, readable_files)
            else:
                raise PixelatedBundleError("bundle must be a directory or regular TAR file")
        finally:
            os.close(descriptor)
    except FileNotFoundError as error:
        raise PixelatedBundleError(f"bundle path does not exist: {path}") from error
    except OSError as error:
        raise PixelatedBundleError("bundle links are not allowed or path unreadable") from error
    missing = sorted(required_files - files.keys())
    if missing:
        raise PixelatedBundleError(f"bundle is missing required files: {', '.join(missing)}")
    return files


def _decode(files: Mapping[str, bytes], name: str) -> str:
    try:
        return files[name].decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise PixelatedBundleError(f"{name} is not valid UTF-8: {error}") from error


def json_object(files: Mapping[str, bytes], name: str) -> dict[str, Any]:
    try:
        payload = strict_json_loads(_decode(files, name))
    except ValueError as error:
        raise PixelatedBundleError(f"{name} is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise PixelatedBundleError(f"{name} JSON root must be an object")
    return payload


def csv_rows(
    files: Mapping[str, bytes],
    name: str,
    required_columns: Set[str],
) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(_decode(files, name), newline=""), strict=True)
    try:
        headers = reader.fieldnames
        if headers is None:
            raise PixelatedBundleError(f"{name} requires a header row")
        if len(headers) != len(set(headers)):
            raise PixelatedBundleError(f"{name} contains duplicate columns")
        missing = sorted(required_columns - set(headers))
        if missing:
            raise PixelatedBundleError(f"{name} is missing required columns: {', '.join(missing)}")
        rows: list[dict[str, str]] = []
        for index, row in enumerate(reader, start=2):
            if len(rows) >= MAX_CSV_ROWS:
                raise PixelatedBundleError(f"{name} contains more than {MAX_CSV_ROWS} data rows")
            if None in row or any(row.get(header) is None for header in headers):
                raise PixelatedBundleError(f"{name} row {index} has the wrong number of columns")
            rows.append(row)
    except csv.Error as error:
        raise PixelatedBundleError(f"{name} is not valid CSV: {error}") from error
    return rows


def bundle_checksum(files: Mapping[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files[name])
        digest.update(b"\0")
    return digest.hexdigest()


__all__ = ["bundle_checksum", "csv_rows", "json_object", "read_bundle"]
