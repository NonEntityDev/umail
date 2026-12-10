import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


def load() -> ModuleType:
    path = Path(__file__).parent.parent / "scripts" / "check_coverage.py"
    spec = importlib.util.spec_from_file_location("check_coverage", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_lines_and_branches_are_measured_apart() -> None:
    totals = {
        "num_statements": 200,
        "covered_lines": 190,
        "num_branches": 50,
        "covered_branches": 40,
    }

    assert load().percentages(totals) == (95.0, 80.0)  # pyright: ignore[reportAny]


def test_nothing_to_cover_counts_as_covered() -> None:
    totals = {
        "num_statements": 0,
        "covered_lines": 0,
        "num_branches": 0,
        "covered_branches": 0,
    }

    assert load().percentages(totals) == (100.0, 100.0)  # pyright: ignore[reportAny]


@pytest.mark.parametrize(
    ("lines", "branches", "words"),
    [
        (100.0, 100.0, []),
        (94.9, 100.0, ["Line"]),
        (100.0, 91.9, ["Branch"]),
        (50.0, 50.0, ["Line", "Branch"]),
    ],
)
def test_each_figure_has_its_own_threshold(
    lines: float, branches: float, words: list[str]
) -> None:
    found: list[str] = load().failures(lines, branches)  # pyright: ignore[reportAny]

    assert [line.split()[0] for line in found] == words


def test_the_thresholds_are_met_exactly_at_the_minimum() -> None:
    module = load()

    assert module.failures(module.MIN_LINES, module.MIN_BRANCHES) == []  # pyright: ignore[reportAny]
