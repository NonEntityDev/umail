import imaplib
from collections.abc import Callable
from email.message import EmailMessage
from email.policy import SMTP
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

runner = CliRunner()


def original(*, attachment: bool = False) -> bytes:
    msg = EmailMessage(policy=SMTP)
    msg["From"] = "Patricia <patricia@x.com>"
    msg["To"] = "Andre <andre@example.com>"
    msg["Subject"] = "Take a look"
    msg["Date"] = "Thu, 10 Dec 2026 00:42:11 +0000"
    msg.set_content("Please check\nthe numbers")
    if attachment:
        msg.add_attachment(
            b"%PDF" * 100, maintype="application", subtype="pdf", filename="Q4.pdf"
        )
    return msg.as_bytes()


@final
class Recorder:
    def __init__(self) -> None:
        self.raw: bytes = original()
        self.fetched: list[tuple[str, int]] = []
        self.initial: list[str] = []
        self.edit: Callable[[str], str] = lambda text: text
        self.sent: list[tuple[EmailMessage, list[str]]] = []
        self.drafts: list[tuple[str, bytes]] = []
        self.fetch_error: ImapError | None = None


@final
class FakeConn:
    def logout(self) -> None:
        pass


@pytest.fixture
def rec(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Recorder:
    state = Recorder()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    def connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def fetch(_conn: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        state.fetched.append((folder, uid))
        if state.fetch_error:
            raise state.fetch_error
        return state.raw

    def mark_seen(_conn: imaplib.IMAP4, _folder: str, _uid: int) -> None:
        pytest.fail("the message must not be marked as read")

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
        state.sent.append((msg, list(recipients)))

    monkeypatch.setattr(imap_client, "connect", connect)
    monkeypatch.setattr(messages, "fetch_raw_message", fetch)
    monkeypatch.setattr(messages, "mark_seen", mark_seen)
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
        app, ["--config", str(config), "email", "forward", *args], input=answer
    )
    return result.exit_code, result.output


def add_recipient(text: str) -> str:
    return text.replace("to: []", "to:\n  - ana@x.com", 1).replace(
        "\n\n\n>", "\n\nFYI, see below.\n\n>", 1
    )


def test_template_has_subject_quote_and_no_recipients(
    tmp_path: Path, rec: Recorder
) -> None:
    code, _ = run(tmp_path, "123")  # unchanged note: nothing to send

    assert code == 0
    text = rec.initial[0]
    assert text.startswith("---\nto: []\ncc: []\nbcc: []\nsubject: 'Fwd: Take a look'")
    assert "> ---------- Forwarded message ----------\n> From: Patricia" in text
    assert "> Please check\n> the numbers\n" in text
    assert rec.sent == []
    assert rec.fetched == [("INBOX", 123)]


def test_sends_the_comment_and_the_quote(tmp_path: Path, rec: Recorder) -> None:
    rec.edit = add_recipient

    code, output = run(tmp_path, "123")

    assert code == 0
    assert "Message sent to 1 recipient." in output
    [(msg, recipients)] = rec.sent
    assert recipients == ["ana@x.com"]
    assert msg["Subject"] == "Fwd: Take a look"
    assert msg["In-Reply-To"] is None
    assert msg["References"] is None
    plain = msg.get_body(preferencelist=("plain",))
    assert plain is not None
    content = str(cast(object, cast(EmailMessage, plain).get_content()))
    assert content.startswith("FYI, see below.\n\n> ---------- Forwarded message")
    html = msg.get_body(preferencelist=("html",))
    assert html is not None
    html_text = str(cast(object, cast(EmailMessage, html).get_content()))
    assert "<blockquote>" in html_text


def test_original_attachments_are_forwarded_and_summarised(
    tmp_path: Path, rec: Recorder
) -> None:
    rec.raw = original(attachment=True)
    rec.edit = add_recipient

    code, output = run(tmp_path, "123")

    assert code == 0
    assert "Attachments Q4.pdf (400 B)" in " ".join(output.split())
    [(msg, _)] = rec.sent
    [attached] = list(msg.iter_attachments())
    assert attached.get_filename() == "Q4.pdf"
    assert attached.get_payload(decode=True) == b"%PDF" * 100


def test_no_attachments_option(tmp_path: Path, rec: Recorder) -> None:
    rec.raw = original(attachment=True)
    rec.edit = add_recipient

    code, _ = run(tmp_path, "123", "--no-attachments")

    assert code == 0
    assert list(rec.sent[0][0].iter_attachments()) == []


def test_as_attachment_attaches_the_eml(tmp_path: Path, rec: Recorder) -> None:
    rec.raw = original(attachment=True)
    rec.edit = lambda text: text.replace("to: []", "to: [ana@x.com]", 1)

    code, output = run(tmp_path, "123", "--as-attachment")

    assert code == 0
    assert "See the attached message." in rec.initial[0]
    assert "Forwarded message ----------" not in rec.initial[0]
    assert "Take a look.eml (" in " ".join(output.split())
    [(msg, _)] = rec.sent
    [attached] = list(msg.iter_attachments())
    assert attached.get_content_type() == "message/rfc822"
    assert attached.get_filename() == "Take a look.eml"


def test_options_are_applied(tmp_path: Path, rec: Recorder) -> None:
    code, _ = run(
        tmp_path, "123", "--to", "ana@x.com", "--cc", "bob@x.com",
        "--subject", "Look at this", "--folder", "Work",
    )  # fmt: skip

    assert code == 0  # unchanged note: cancelled, but the template had the options
    assert "to:\n  - ana@x.com\n" in rec.initial[0]
    assert "cc:\n  - bob@x.com\n" in rec.initial[0]
    assert "subject: Look at this\n" in rec.initial[0]
    assert rec.fetched == [("Work", 123)]


def test_conflicting_options(tmp_path: Path, rec: Recorder) -> None:
    code, output = run(tmp_path, "123", "--as-attachment", "--no-attachments")

    assert code == 1
    assert "cannot be used with" in output
    assert rec.fetched == []


def test_declining_sends_nothing(tmp_path: Path, rec: Recorder) -> None:
    rec.edit = add_recipient

    code, output = run(tmp_path, "123", answer="n\n")

    assert code == 0
    assert "Saved to Drafts. Not sent." in output
    assert [folder for folder, _ in rec.drafts] == ["Drafts"]
    assert rec.sent == []


def test_server_error_is_reported(tmp_path: Path, rec: Recorder) -> None:
    rec.fetch_error = ImapError("No message with UID 9 in INBOX")

    code, output = run(tmp_path, "9")

    assert code == 1
    assert "No message with UID 9" in output
    assert rec.initial == []


def test_there_is_no_force_option_and_uid_is_validated(
    tmp_path: Path, rec: Recorder
) -> None:
    assert run(tmp_path, "123", "--force")[0] == 2
    assert run(tmp_path, "0")[0] == 2
    assert rec.fetched == []
