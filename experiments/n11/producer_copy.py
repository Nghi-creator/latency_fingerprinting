"""Build an isolated adapter against the pinned local Pixelated checkout."""

import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRODUCER = HERE.parents[2] / "Pixelated-Studio-Edition"
REVISION = "cce55ba3883e406edfc452db094c79f759a6b1c0"


def patch(file, before, after, count=1):
    source = file.read_text()
    if source.count(before) != count:
        raise ValueError(f"producer contract changed: {before}")
    file.write_text(source.replace(before, after))


def copy_producer(root):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=PRODUCER, text=True).strip()  # noqa: S603, S607

    if git("rev-parse", "HEAD") != REVISION or git("status", "--porcelain"):
        raise ValueError("expected clean Pixelated cce55ba3")
    runtime = Path("engine/runtime")
    for part in (
        runtime / "dist",
        runtime / "research",
        runtime / "scripts/research",
        Path("apps/web/src"),
    ):
        shutil.copytree(PRODUCER / part, root / part, ignore=shutil.ignore_patterns("__pycache__"))
    for file in (PRODUCER / runtime).glob("*.py"):
        shutil.copy(file, root / runtime)
    for part in (Path("."), runtime, Path("apps/web")):
        (root / part / "node_modules").symlink_to(PRODUCER / part / "node_modules")
        shutil.copy(PRODUCER / part / "package.json", root / part)
    research = root / runtime / "scripts/research"
    return research
