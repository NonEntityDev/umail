"""The shared edit -> confirm -> send flow, with a fake outbox."""

import io
import stat
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import cast, final

import pytest

from tests.helpers import content
from umail.compose.draft import Draft
from umail.email.compose_flow import Outcome, compose_and_send, with_options
from umail.errors import (
    InvalidInput,
    MailboxError,
    NotFound,
    Refused,
    SendFailed,
    ServerError,
)
from umail.infra import editor
from umail.models import Identity, SendReceipt
from umail.services.container import Services

BLANK = Draft(to=(), cc=(), bcc=(), subject="", attach=(), body="")
FILLED = "---\nto: ana@x.com\nsubject: Hi\n---\n\nHello\n"


@final
class FakeOutbox:
    def __init__(self) -> None:
        self.sent: list[Draft] = []
        self.error: Exception | None = None
        self.refuse: Exception | None = None
        self.drafts: list[Draft] = []
        self.save_error: Exception | None = None

    def save_to_drafts(self, draft: Draft) -> str:
        if self.save_error:
            raise self.save_error
        self.drafts.append(draft)
        return "Drafts"

    def identity(self) -> Identity:
        if self.refuse:
            raise self.refuse
        return Identity("Me", "me@x.com")

    def send(self, draft: Draft) -> SendReceipt:
        if self.error:
            raise self.error
        self.sent.append(draft)
        return SendReceipt(draft.to)


@final
class Edits:
    def __init__(self) -> None:
        self.steps: list[Callable[[str], str | bytes]] = []
        self.seen: list[str] = []
        self.error: editor.EditorError | None = None


@pytest.fixture
def outbox() -> FakeOutbox:
    return FakeOutbox()


@pytest.fixture
def services(outbox: FakeOutbox) -> Services:
    return cast(Services, cast(object, SimpleNamespace(outbox=outbox)))


@pytest.fixture
def edits(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Edits:
    state = Edits()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    def edit(initial: bytes, _filename: str) -> bytes:
        text = initial.decode()
        state.seen.append(text)
        if state.error:
            raise state.error
        result = state.steps.pop(0)(text) if state.steps else text
        return result if isinstance(result, bytes) else result.encode()

    monkeypatch.setattr(editor, "edit_in_editor", edit)
    return state


def answer(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(text))


def test_a_confirmed_message_is_sent_and_on_sent_runs(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    edits.steps.append(lambda _t: FILLED)
    answer(monkeypatch, "y\n")
    done: list[str] = []

    outcome = compose_and_send(
        services, BLANK, on_sent=lambda: done.append("flagged")
    )

    assert outcome is Outcome.SENT and outbox.drafts == []

    assert [d.to for d in outbox.sent] == [("ana@x.com",)]
    assert done == ["flagged"]
    assert "Message sent to 1 recipient." in capsys.readouterr().out


def test_declining_saves_a_draft_instead(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    edits.steps.append(lambda _t: FILLED)
    answer(monkeypatch, "\n")
    done: list[str] = []

    outcome = compose_and_send(services, BLANK, on_sent=lambda: done.append("x"))

    assert outcome is Outcome.SAVED
    assert outbox.sent == [] and done == []
    assert [d.to for d in outbox.drafts] == [("ana@x.com",)]
    assert content(capsys.readouterr().out)[-1].endswith("Saved to Drafts. Not sent.")


def test_an_unchanged_note_cancels(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert compose_and_send(services, BLANK) is Outcome.ABANDONED
    assert outbox.drafts == []

    assert outbox.sent == []
    assert "Nothing to send: the message was not changed." in capsys.readouterr().out
    assert len(edits.seen) == 1


def test_an_empty_body_cancels(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    capsys: pytest.CaptureFixture[str],
) -> None:
    edits.steps.append(lambda _t: "---\nto: ana@x.com\n---\n")

    assert compose_and_send(services, BLANK) is Outcome.ABANDONED
    assert outbox.drafts == []

    assert outbox.sent == []
    assert "the message is empty" in capsys.readouterr().out


def test_an_invalid_note_reopens_the_editor_with_a_banner(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    edits.steps.extend([lambda _t: "---\nto: nonsense\n---\n\nHi\n", lambda _t: FILLED])
    answer(monkeypatch, "y\n")

    compose_and_send(services, BLANK)

    assert len(edits.seen) == 2
    assert "Invalid address" in edits.seen[1]
    assert len(outbox.sent) == 1


def test_a_non_utf8_file_reopens_the_editor(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    edits.steps.extend(
        [lambda _t: b"---\nto: a@x.com\n---\n\ncaf\xe9\n", lambda _t: FILLED]
    )
    answer(monkeypatch, "y\n")

    compose_and_send(services, BLANK)

    assert "UTF-8" in edits.seen[1]
    assert len(outbox.sent) == 1


def test_forwarding_data_is_carried_over_from_the_start(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    edits.steps.append(lambda _t: FILLED)
    answer(monkeypatch, "y\n")
    initial = Draft(
        to=(), cc=(), bcc=(), subject="Re: x", attach=(), body="",
        in_reply_to="<o@x.com>", references="<r@x.com> <o@x.com>",
    )  # fmt: skip

    compose_and_send(services, initial)

    assert outbox.sent[0].in_reply_to == "<o@x.com>"
    assert outbox.sent[0].references == "<r@x.com> <o@x.com>"


def test_an_editor_failure_sends_nothing(
    services: Services, outbox: FakeOutbox, edits: Edits
) -> None:
    edits.error = editor.EditorError("vim exited with status 1")

    with pytest.raises(
        MailboxError, match="vim exited with status 1. Nothing was sent."
    ):
        compose_and_send(services, BLANK)
    assert outbox.sent == []


def test_a_refused_identity_stops_before_the_editor(
    services: Services, outbox: FakeOutbox, edits: Edits
) -> None:
    outbox.refuse = Refused("placeholder")

    with pytest.raises(Refused):
        compose_and_send(services, BLANK)
    assert edits.seen == []


def test_a_failed_send_keeps_the_message_in_a_private_file(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edits.steps.append(lambda _t: FILLED)
    answer(monkeypatch, "y\n")
    outbox.error = SendFailed("Cannot connect")

    with pytest.raises(SendFailed) as info:
        compose_and_send(services, BLANK, on_sent=lambda: pytest.fail("not sent"))

    saved = list((tmp_path / "cache" / "umail").glob("draft-*.md"))
    assert len(saved) == 1
    assert saved[0].read_text() == FILLED
    assert stat.S_IMODE(saved[0].stat().st_mode) == 0o600
    assert str(info.value) == f"Cannot connect. Your message was saved to {saved[0]}"


@pytest.mark.parametrize(
    "error", [NotFound("No Drafts folder"), ServerError("Over quota")]
)
def test_a_draft_that_cannot_be_saved_is_kept_in_a_file(
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    error: MailboxError,
) -> None:
    edits.steps.append(lambda _t: FILLED)
    answer(monkeypatch, "n\n")
    outbox.save_error = error

    with pytest.raises(type(error)) as info:
        _ = compose_and_send(services, BLANK)

    saved = list((tmp_path / "cache" / "umail").glob("draft-*.md"))
    assert [path.read_text() for path in saved] == [FILLED]
    assert str(info.value) == f"{error}. Your message was saved to {saved[0]}"
    assert outbox.sent == []


def test_with_options_adds_to_the_base_and_validates() -> None:
    base = Draft(to=("a@x.com",), cc=(), bcc=(), subject="Re: x", attach=(), body="q")

    result = with_options(
        base,
        to=["b@x.com, c@x.com"],
        cc=None,
        bcc=["d@x.com"],
        subject="",
        attach=[Path("~/f")],
    )

    assert result.to == ("a@x.com", "b@x.com", "c@x.com")
    assert result.bcc == ("d@x.com",)
    assert result.subject == "Re: x"
    assert result.attach == (Path("~/f").expanduser(),)
    with pytest.raises(InvalidInput, match="Invalid address"):
        _ = with_options(base, to=["nope"], cc=None, bcc=None, subject="", attach=None)


@pytest.mark.parametrize("stop", [EOFError, KeyboardInterrupt])
def test_leaving_the_send_question_keeps_the_text_in_a_file(
    stop: type[BaseException],
    services: Services,
    outbox: FakeOutbox,
    edits: Edits,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    edits.steps.append(lambda _t: FILLED)

    def leave(_question: str) -> bool:
        raise stop

    monkeypatch.setattr("umail.email.compose_flow.confirm", leave)

    with pytest.raises(MailboxError) as info:
        _ = compose_and_send(services, BLANK)

    saved = list((tmp_path / "cache" / "umail").glob("draft-*.md"))
    assert [path.read_text() for path in saved] == [FILLED]
    assert str(info.value) == f"Not sent. Your message was saved to {saved[0]}"
    assert outbox.sent == [] and outbox.drafts == []
