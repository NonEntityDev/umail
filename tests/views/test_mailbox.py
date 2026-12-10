import pytest

from tests.helpers import content
from umail.views import mailbox as view


def test_the_mailbox_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_mailbox("[bold]work[/]")

    assert content(capsys.readouterr().out) == ["Using mailbox [bold]work[/]."]


def test_it_can_be_kept_out_of_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_mailbox("work", to_stderr=True)

    captured = capsys.readouterr()
    assert (captured.out, content(captured.err)) == ("", ["Using mailbox work."])
