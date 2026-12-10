import pytest

from tests.views.data import WHEN
from umail.models import MessageDeletionPlan, MessageSummary, MoveResult
from umail.views import messages as view

ONE = MessageSummary(7, WHEN, "Hi", "a@x.com")
TWO = MessageSummary(8, WHEN, "Yo [b]", "b@x.com", True)


def test_no_messages(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_messages(())

    assert capsys.readouterr().out == "No messages found.\n"


def test_messages_are_shown_as_blocks(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_messages((ONE, TWO))

    assert capsys.readouterr().out == (
        "---\nUID: 7\nFrom: a@x.com\nSubject: Hi\nReceived: 2026-12-10 09:30\n"
        + "---\nUID: 8\nFrom: b@x.com\nSubject: Yo [b]\nReceived: 2026-12-10 09:30\n"
    )


@pytest.mark.parametrize(
    ("plan", "question"),
    [
        (MessageDeletionPlan("INBOX", (ONE,), "Trash"), "Move this message to Trash?"),
        (
            MessageDeletionPlan("INBOX", (ONE, TWO), "Trash"),
            "Move these 2 messages to Trash?",
        ),
        (
            MessageDeletionPlan("INBOX", (ONE,), None),
            "Permanently delete this message?",
        ),
        (
            MessageDeletionPlan("INBOX", (ONE, TWO), None),
            "Permanently delete these 2 messages?",
        ),
    ],
)
def test_deletion_questions(plan: MessageDeletionPlan, question: str) -> None:
    assert view.deletion_question(plan) == question


def test_deletion_results(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deleted(MessageDeletionPlan("INBOX", (ONE,), "Trash"))
    view.show_deleted(MessageDeletionPlan("INBOX", (ONE, TWO), None))

    assert capsys.readouterr().out == (
        "Moved message 7 from INBOX to Trash.\n"
        + "Permanently deleted 2 messages (7, 8) from INBOX.\n"
    )


def test_moved_prints_names_literally(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_moved(MoveResult("INBOX", "A/[bold]B[/]", (7, 8)))

    assert capsys.readouterr().out == (
        "Moved 2 messages (7, 8) from INBOX to A/[bold]B[/].\n"
    )


def test_aborted_goes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_aborted()

    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "Aborted. Nothing was changed.\n")
