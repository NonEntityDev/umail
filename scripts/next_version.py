"""The version of the next release: the next free patch of the version in pyproject.

``python scripts/next_version.py`` prints it. pyproject.toml holds the base,
for example ``0.1.0``. If no tag ``v0.1.*`` exists the release is ``0.1.0``;
otherwise it is one patch above the highest of them. Raising the minor or the
major in pyproject.toml starts a new line (``0.2.0``, ``1.0.0``).
"""

import re
import subprocess  # noqa: S404 (only runs git)
import sys
import tomllib
from collections.abc import Iterable
from pathlib import Path

_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def next_version(base: str, tags: Iterable[str]) -> str:
    """``base``'s major.minor with the first patch not used by ``tags``."""
    major, minor, patch = (int(part) for part in base.split("."))
    taken = [
        int(found.group(3))
        for tag in tags
        if (found := _TAG.match(tag))
        and (int(found.group(1)), int(found.group(2))) == (major, minor)
    ]
    return f"{major}.{minor}.{max(taken) + 1 if taken else patch}"


def main() -> None:
    root = Path(__file__).parent.parent
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    base = str(project["project"]["version"])
    tags = subprocess.run(  # noqa: S603
        ["git", "tag", "--list", "v*"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
        cwd=root,
    ).stdout.split()
    sys.stdout.write(next_version(base, tags) + "\n")


if __name__ == "__main__":
    main()
