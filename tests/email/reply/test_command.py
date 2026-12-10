import imaplib
from collections.abc import Callable
from email.message import EmailMessage
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client as imap_client
from umail.imap import messages
from umail.imap.client import Folder, ImapError
from umail.infra import editor
from umail.smtp import client as smtp_client
from umail.smtp.client import SendError

runner = CliRunner()
RAW = (
    b"From: Patricia <patricia@x.com>\r\n"
    + b"To: Andre <andre@example.com>, Bob <bob@x.com>\r\n"
    + b"Cc: Carol <carol@x.com>\r\n"
    + b"Subject: Take a look\r\n"
    + b"Date: Thu, 10 Dec 2026 00:42:11 +0000\r\n"
    + b"Message-ID: <orig@x.com>\r\n\r\nPlease check\r\nthe numbers\r\n"
)


@final
class Recorder:
    def __init__(self) -> None:
        self.raw: bytes = RAW
        self.fetched: list[tuple[str, int]] = []
        self.answered: list[tuple[str, int]] = []
        self.initial: list[str] = []
        self.edit: Callable[[str], str] = lambda text: text
        self.sent: list[tuple[EmailMessage, list[str]]] = []
        self.drafts: list[tuple[str, bytes]] = []
        self.mark_error: ImapError | None = None
        self.send_error: SendError | None = None
        self.sessions: int = 0


@final
class FakeConn:
    def logout(self) -> None:
        pass


@pytest.fixture
def rec(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Recorder:
    state = Recorder()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    def connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        state.sessions += 1
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def fetch(_conn: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        state.fetched.append((folder, uid))
        return state.raw

    def mark_answered(_conn: imaplib.IMAP4, folder: str, uid: int) -> None:
        if state.mark_error:
            raise state.mark_error
        state.answered.append((folder, uid))

    def edit(initial: bytes, _filename: str) -> bytes:
        text = initial.decode("utf-8")
        state.initial.append(text)
        return state.edit(text).encode("utf-8")

    def send(
        _server: ServerConfig,
        msg: EmailMessage,
        recipients: list[str],
        password: str | None = None,
    ) -> None:
        del password
        if state.send_error:
            raise state.send_error
        state.sent.append((msg, list(recipients)))

    monkeypatch.setattr(imap_client, "connect", connect)
    monkeypatch.setattr(messages, "fetch_raw_message", fetch)
    monkeypatch.setattr(messages, "mark_answered", mark_answered)
    monkeypatch.setattr(editor, "edit_in_editor", edit)
    monkeypatch.setattr(smtp_client, "send", send)
    def list_folders(_conn: imaplib.IMAP4) -> list[Folder]:
        return [Folder("Drafts", "/", ("\\Drafts",))]

    def append(_conn: imaplib.IMAP4, folder: str, data: bytes, _flags: str) -> None:
        state.drafts.append((folder, data))

    monkeypatch.setattr(messages, "list_folders", list_folders)
    monkeypatch.setattr(messages, "append_message", append)
    return state


def run(tmp_path: Path, *args: str, answer: str = "y\n") -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(
        app, ["--config", str(config), "email", "reply", *args], input=answer
    )
    return result.exit_code, result.output


def write_reply(text: str) -> str:
    return text.replace("\n\n\n>", "\n\nThanks, will do.\n\n>", 1)


def test_template_is_prefilled(tmp_path: Path, rec: Recorder) -> None:
    code, _ = run(tmp_path, "123")  # unchanged: cancelled

    assert code == 0
    text = rec.initial[0]
    assert text.startswith("---\nto:\n  - Patricia <patricia@x.com>\ncc: []\n")
    assert "subject: 'Re: Take a look'" in text
    assert "> On 2026-12-10 00:42, Patricia <patricia@x.com> wrote:\n" in text
    assert "> Please check\n> the numbers\n" in text
    assert rec.sent == [] and rec.answered == []
    assert rec.fetched == [("INBOX", 123)]


def test_sends_a_threaded_reply_and_marks_the_original(
    tmp_path: Path, rec: Recorder
) -> None:
    rec.edit = write_reply

    code, output = run(tmp_path, "123")

    assert code == 0
    assert "Message sent to 1 recipient." in output
    assert "Marked message 123 as answered." in output
    [(msg, recipients)] = rec.sent
    assert recipients == ["patricia@x.com"]
    assert msg["Subject"] == "Re: Take a look"
    assert msg["In-Reply-To"] == "<orig@x.com>"
    assert msg["References"] == "<orig@x.com>"
    plain = msg.get_body(preferencelist=("plain",))
    assert plain is not None
    text = str(cast(object, cast(EmailMessage, plain).get_content()))
    assert text.startswith("Thanks, will do.\n\n> On 2026-12-10")
    assert rec.answered == [("INBOX", 123)]


def test_threading_survives_editing_the_note(tmp_path: Path, rec: Recorder) -> None:
    rec.edit = lambda text: write_reply(text).replace("Re: Take", "Re: Edited, take")

    _ = run(tmp_path, "123")

    [(msg, _)] = rec.sent
    assert msg["Subject"] == "Re: Edited, take a look"
    assert msg["In-Reply-To"] == "<orig@x.com>"


def test_reply_all_copies_the_others_but_not_me(tmp_path: Path, rec: Recorder) -> None:
    code, _ = run(tmp_path, "123", "--all")

    assert code == 0
    assert "cc:\n  - Bob <bob@x.com>\n  - Carol <carol@x.com>\n" in rec.initial[0]
    assert "andre@example.com" not in rec.initial[0].split("---")[1]


def test_no_quote(tmp_path: Path, rec: Recorder) -> None:
    rec.edit = lambda text: text + "Short answer.\n"

    code, _ = run(tmp_path, "123", "--no-quote")

    assert code == 0
    assert ">" not in rec.initial[0].split("---\n", 2)[2]
    assert rec.sent[0][0].get_body() is not None


def test_options_are_added_to_the_prefilled_values(
    tmp_path: Path, rec: Recorder
) -> None:
    _ = run(tmp_path, "123", "--to", "dave@x.com", "--bcc", "eve@x.com",
            "--subject", "Different", "--folder", "Work")  # fmt: skip

    text = rec.initial[0]
    assert "to:\n  - Patricia <patricia@x.com>\n  - dave@x.com\n" in text
    assert "bcc:\n  - eve@x.com\n" in text
    assert "subject: Different\n" in text
    assert rec.fetched == [("Work", 123)]


def test_declining_sends_and_flags_nothing(tmp_path: Path, rec: Recorder) -> None:
    rec.edit = write_reply

    code, output = run(tmp_path, "123", answer="n\n")

    assert code == 0
    assert "Saved to Drafts. Not sent." in output
    assert [folder for folder, _ in rec.drafts] == ["Drafts"]
    assert rec.sent == [] and rec.answered == []


def test_failed_send_does_not_flag_the_original(tmp_path: Path, rec: Recorder) -> None:
    rec.edit = write_reply
    rec.send_error = SendError("Cannot connect to smtp.example.com:587: refused")

    code, output = run(tmp_path, "123")

    assert code == 1
    assert "Cannot connect" in output
    assert rec.answered == []


def test_flag_failure_is_a_warning_after_a_successful_send(
    tmp_path: Path, rec: Recorder
) -> None:
    rec.edit = write_reply
    rec.mark_error = ImapError("Could not mark message 123 as answered")

    code, output = run(tmp_path, "123")

    assert code == 0
    assert len(rec.sent) == 1
    assert "Could not mark message 123 as answered" in output
    assert "the reply was sent, but message 123 could not be marked" in " ".join(
        output.split()
    )


def test_usage_errors(tmp_path: Path, rec: Recorder) -> None:
    assert run(tmp_path, "0")[0] == 2
    assert run(tmp_path, "123", "--force")[0] == 2
    assert rec.fetched == []
