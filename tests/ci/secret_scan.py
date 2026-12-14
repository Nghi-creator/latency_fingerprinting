"""Scan tracked text without exposing matching credentials in CI output."""

import json
import subprocess
from pathlib import Path

PATTERN = (
    r"(sk_live_[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"AIza[0-9A-Za-z_-]{35}|eyJ[A-Za-z0-9_-]{20,}\."
    r"[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,})"
)


def scan_tracked_secrets(root: Path) -> list[str]:
    """Return matching filenames, failing closed if Git cannot complete the scan."""
    result = subprocess.run(  # noqa: S603 - fixed Git command and arguments, no shell
        ["git", "grep", "-IlzE", PATTERN, "--", "."],  # noqa: S607 - system Git
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode == 1:
        return []
    if result.returncode != 0:
        raise RuntimeError("Tracked secret scan could not complete.")
    return [
        name.decode("utf-8", errors="backslashreplace")
        for name in result.stdout.split(b"\0")
        if name
    ]


def main() -> int:
    try:
        files = scan_tracked_secrets(Path.cwd())
    except (OSError, RuntimeError):
        print("Tracked secret scan could not complete.")
        return 2
    if files:
        print(f"Potential committed secrets in files: {json.dumps(files)}")
        print("Rotate real secrets and remove them from the repository.")
        return 1
    print("No tracked secret patterns found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
