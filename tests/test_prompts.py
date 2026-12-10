import io

import pytest

from umail.prompts import confirm


@pytest.mark.parametrize(
    ("answer", "expected"), [("y\n", True), ("n\n", False), ("\n", False)]
)
def test_confirm_defaults_to_no(
    monkeypatch: pytest.MonkeyPatch, answer: str, expected: bool
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(answer))

    assert confirm("Sure?") is expected


def test_confirm_can_default_to_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("\n"))

    assert confirm("Sure?", default=True) is True
