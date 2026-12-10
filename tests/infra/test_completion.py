"""Tab completion of file paths."""

import readline
from pathlib import Path

import pytest

from umail.infra.completion import completing_paths, path_matches


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("report.pdf", "receipt 1.pdf", ".hidden"):
        _ = (tmp_path / name).write_bytes(b"x")
    (tmp_path / "records").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("re", ["receipt 1.pdf", "records/", "report.pdf"]),
        ("receipt ", ["receipt 1.pdf"]),
        ("", ["receipt 1.pdf", "records/", "report.pdf"]),
        (".", [".hidden"]),
        ("~", ["~/"]),
        ("~/rep", ["~/report.pdf"]),
        ("zzz", []),
        ("nowhere/x", []),
    ],
)
def test_path_matches(tree: Path, typed: str, found: list[str]) -> None:
    del tree
    assert path_matches(typed) == found


def test_full_paths_are_completed_in_place(tree: Path) -> None:
    assert path_matches(f"{tree}/rep") == [f"{tree}/report.pdf"]


def test_completion_is_set_only_while_the_prompt_is_open(tree: Path) -> None:
    del tree
    before = readline.get_completer(), readline.get_completer_delims()

    with completing_paths():
        complete = readline.get_completer()
        assert complete is not None
        assert readline.get_completer_delims() == ""
        assert complete("rep", 0) == "report.pdf"
        assert complete("rep", 1) is None

    assert (readline.get_completer(), readline.get_completer_delims()) == before
