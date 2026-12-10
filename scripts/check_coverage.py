"""Fail when the coverage of the last ``coverage run`` is under the thresholds.

Lines and branches are measured apart: a file full of ``if`` without a test for
the ``else`` can keep the line figure high while the branch figure drops.
Run through ``poetry run poe coverage`` (which runs the tests first).
"""

import json
import subprocess  # noqa: S404 (only runs coverage)
import sys
from collections.abc import Mapping

MIN_LINES = 95.0
MIN_BRANCHES = 92.0


def percentages(totals: Mapping[str, int]) -> tuple[float, float]:
    """(lines, branches) covered, in percent; a part with nothing to cover is 100."""

    def percent(covered: int, total: int) -> float:
        return 100.0 if total == 0 else 100.0 * covered / total

    return (
        percent(totals["covered_lines"], totals["num_statements"]),
        percent(totals["covered_branches"], totals["num_branches"]),
    )


def failures(lines: float, branches: float) -> list[str]:
    """What is under its threshold, one sentence each."""
    found: list[str] = []
    if lines < MIN_LINES:
        found.append(f"Line coverage {lines:.2f}% is under the minimum {MIN_LINES}%")
    if branches < MIN_BRANCHES:
        found.append(
            f"Branch coverage {branches:.2f}% is under the minimum {MIN_BRANCHES}%"
        )
    return found


def main() -> int:
    report = subprocess.run(  # noqa: S603
        ["coverage", "json", "-o", "-", "-q"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    totals: Mapping[str, int] = json.loads(report)["totals"]
    lines, branches = percentages(totals)
    sys.stdout.write(
        f"Coverage: lines {lines:.2f}% (minimum {MIN_LINES}%),"
        + f" branches {branches:.2f}% (minimum {MIN_BRANCHES}%)\n"
    )
    problems = failures(lines, branches)
    for problem in problems:
        sys.stderr.write(problem + "\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
