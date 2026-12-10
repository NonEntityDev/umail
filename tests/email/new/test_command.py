import imaplib
import stat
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
from umail.imap.client import Folder
from umail.infra import editor
from umail.infra.editor import EditorError
from umail.smtp import client
from umail.smtp.client import SendError

runner = CliRunner()
GOOD = "---\nto: ana@x.com\nsubject: Hello\n---\n\nHi **there**\n"


@final
class Recorder:
    def __init__(self) -> None:
        self.initial: list[str] = []
        self.sent: list[tuple[ServerConfig, EmailMessage, list[str]]] = []
        self.drafts: list[tuple[str, bytes]] = []
        self.edits: list[Callable[[str], str | bytes]] = []
        self.editor_error: EditorError | None = None
        self.send_error: SendError | None = None


@final
class FakeConn:
    def logout(self) -> None:
        pass


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Recorder:
    rec = Recorder()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))

    def fake_edit(initial: bytes, filename: str) -> bytes:
        assert filename == "new-message.md"
        text = initial.decode("utf-8")
        rec.initial.append(text)
        if rec.editor_error:
            raise rec.editor_error
        step: Callable[[str], str | bytes] = rec.edits.pop(0) if rec.edits else identity
        result = step(text)
        return result if isinstance(result, bytes) else result.encode("utf-8")

    def fake_send(
        server: ServerConfig,
        message: EmailMessage,
        recipients: list[str],
        password: str | None = None,
    ) -> None:
        del password
        if rec.send_error:
            raise rec.send_error
        rec.sent.append((server, message, list(recipients)))

    monkeypatch.setattr(editor, "edit_in_editor", fake_edit)
    monkeypatch.setattr(client, "send", fake_send)

    def connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    monkeypatch.setattr(imap_client, "connect", connect)
    def list_folders(_conn: imaplib.IMAP4) -> list[Folder]:
        return [Folder("Drafts", "/", ("\\Drafts",))]

    def append(_conn: imaplib.IMAP4, folder: str, data: bytes, _flags: str) -> None:
        rec.drafts.append((folder, data))

    monkeypatch.setattr(messages, "list_folders", list_folders)
    monkeypatch.setattr(messages, "append_message", append)
    return rec


def run(tmp_path: Path, *args: str, answer: str = "y\n") -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(
        app, ["--config", str(config), "email", "new", *args], input=answer
    )
    return result.exit_code, result.output


def identity(text: str) -> str:
    return text


def writes(text: str) -> Callable[[str], str]:
    return lambda _old: text


def test_sends_after_confirmation(tmp_path: Path, recorder: Recorder) -> None:
    recorder.edits = [writes(GOOD)]

    code, output = run(tmp_path, "--to", "ana@x.com")

    assert code == 0
    assert "Message sent to 1 recipient." in output
    [(server, message, recipients)] = recorder.sent
    assert server.host == "smtp.example.com"
    assert recipients == ["ana@x.com"]
    assert message["Subject"] == "Hello"
    assert message["From"] == "Andre Silva <andre@example.com>"
    assert message.get_content_type() == "multipart/alternative"


def test_declining_sends_nothing(tmp_path: Path, recorder: Recorder) -> None:
    recorder.edits = [writes(GOOD)]

    code, output = run(tmp_path, answer="n\n")

    assert code == 0
    assert "Saved to Drafts. Not sent." in output
    assert [folder for folder, _ in recorder.drafts] == ["Drafts"]
    assert recorder.sent == []


def test_the_default_answer_is_no(tmp_path: Path, recorder: Recorder) -> None:
    recorder.edits = [writes(GOOD)]

    _, output = run(tmp_path, answer="\n")

    assert "Saved to Drafts. Not sent." in output
    assert [folder for folder, _ in recorder.drafts] == ["Drafts"]
    assert recorder.sent == []


def test_there_is_no_force_option(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "--force")

    assert code == 2
    assert recorder.initial == []


def test_options_prefill_the_template(tmp_path: Path, recorder: Recorder) -> None:
    attachment = tmp_path / "a.pdf"
    attachment.write_bytes(b"%PDF")
    recorder.edits = [lambda t: t + "Body\n"]

    code, _ = run(
        tmp_path,
        "--to", "ana@x.com", "--to", "bob@x.com, carol@x.com",
        "--cc", "dave@x.com", "--bcc", "eve@x.com",
        "--subject", "Plans: #1", "--attach", str(attachment),
    )  # fmt: skip

    assert code == 0
    assert recorder.initial[0].startswith(
        "---\nto:\n  - ana@x.com\n  - bob@x.com\n  - carol@x.com\n"
        + "cc:\n  - dave@x.com\nbcc:\n  - eve@x.com\n"
    )
    assert "subject: 'Plans: #1'\n" in recorder.initial[0]
    assert str(attachment) in recorder.initial[0]
    [(_, message, recipients)] = recorder.sent
    assert recipients == [
        "ana@x.com", "bob@x.com", "carol@x.com", "dave@x.com", "eve@x.com",
    ]  # fmt: skip
    assert [a.get_filename() for a in message.iter_attachments()] == ["a.pdf"]


def test_invalid_option_values_fail_before_the_editor(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "--to", "nope")

    assert code == 1
    assert "Invalid address: nope" in output
    assert recorder.initial == []


def test_invalid_address_reopens_the_editor_keeping_the_text(
    tmp_path: Path, recorder: Recorder
) -> None:
    bad = "---\nto: not-an-address\nsubject: Keep me\n---\n\nLong text\n"
    recorder.edits = [writes(bad), lambda t: t.replace("not-an-address", "ana@x.com")]

    code, _ = run(tmp_path)

    assert code == 0
    assert len(recorder.initial) == 2
    second = recorder.initial[1]
    assert second.startswith("<!-- ERROR: Invalid address: not-an-address -->\n---\n")
    assert "subject: Keep me" in second
    assert second.endswith("Long text\n")
    assert recorder.sent[0][2] == ["ana@x.com"]


def test_leaving_an_error_unfixed_cancels_instead_of_looping(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.edits = [writes("---\nto: nope\n---\n\nText\n")]

    code, output = run(tmp_path)

    assert code == 0
    assert "Nothing to send" in output
    assert len(recorder.initial) == 2
    assert recorder.sent == []


def test_unchanged_template_cancels(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path)

    assert code == 0
    assert "Nothing to send" in output
    assert recorder.sent == []


@pytest.mark.parametrize("text", ["", "   \n\n"])
def test_blank_file_cancels(tmp_path: Path, recorder: Recorder, text: str) -> None:
    recorder.edits = [writes(text)]

    code, output = run(tmp_path)

    assert code == 0
    assert "Nothing to send" in output
    assert recorder.sent == []


def test_empty_body_cancels(tmp_path: Path, recorder: Recorder) -> None:
    recorder.edits = [writes("---\nto: ana@x.com\nsubject: Hi\n---\n\n  \n")]

    code, output = run(tmp_path)

    assert code == 0
    assert "Nothing to send: the message is empty." in output
    assert recorder.sent == []


def test_editor_failure_sends_nothing(tmp_path: Path, recorder: Recorder) -> None:
    recorder.editor_error = EditorError("vim exited with status 1")

    code, output = run(tmp_path)

    assert code == 1
    assert "vim exited with status 1" in output
    assert recorder.sent == []


def test_non_utf8_file_reopens_the_editor(tmp_path: Path, recorder: Recorder) -> None:
    recorder.edits = [lambda _t: b"---\nto: a@x.com\n---\n\ncaf\xe9\n", writes(GOOD)]

    code, _ = run(tmp_path)

    assert code == 0
    assert "UTF-8" in recorder.initial[1]
    assert "caf\ufffd" in recorder.initial[1]
    assert len(recorder.sent) == 1


SUMMARY_LABELS = {"From", "To", "Cc", "Bcc", "Subject", "Attachments"}


def test_summary_lists_everything_with_sizes(
    tmp_path: Path, recorder: Recorder
) -> None:
    attachment = tmp_path / "Budget 2027.pdf"
    attachment.write_bytes(b"x" * 2048)
    recorder.edits = [lambda t: t + "Body\n"]

    _, output = run(
        tmp_path,
        "--to", "ana@x.com", "--cc", "carol@x.com", "--bcc", "dave@x.com",
        "--subject", "Plans", "--attach", str(attachment),
        answer="n\n",
    )  # fmt: skip

    rows = [" ".join(line.split()) for line in output.splitlines()]
    assert "Sending email. Please review and confirm." in rows
    assert [r for r in rows if r.split(" ")[0] in SUMMARY_LABELS] == [
        "From Andre Silva <andre@example.com>",
        "To ana@x.com",
        "Cc carol@x.com",
        "Bcc dave@x.com",
        "Subject Plans",
        "Attachments Budget 2027.pdf (2.0 KB)",
    ]


def test_summary_omits_empty_lines(tmp_path: Path, recorder: Recorder) -> None:
    recorder.edits = [writes(GOOD)]

    _, output = run(tmp_path, answer="n\n")

    labels = {line.split(" ")[0] for line in output.splitlines()}
    assert not labels & {"Cc", "Bcc", "Attachments"}


def test_markup_in_the_subject_is_shown_literally(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.edits = [writes("---\nto: a@x.com\nsubject: '[bold]Hi[/]'\n---\n\nB\n")]

    _, output = run(tmp_path, answer="n\n")

    assert "[bold]Hi[/]" in output


def test_send_failure_saves_the_draft_privately(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.edits = [writes(GOOD)]
    recorder.send_error = SendError("Cannot connect to smtp.example.com:587: refused")

    code, output = run(tmp_path)

    assert code == 1
    assert "Cannot connect" in output
    drafts = list((tmp_path / "cache" / "umail").glob("draft-*.md"))
    assert len(drafts) == 1
    assert drafts[0].read_text(encoding="utf-8") == GOOD
    assert stat.S_IMODE(drafts[0].stat().st_mode) == 0o600
    assert stat.S_IMODE(drafts[0].parent.stat().st_mode) == 0o700
    assert drafts[0].name in output.replace("\n", "")


def test_config_error_is_reported(tmp_path: Path, recorder: Recorder) -> None:
    result = runner.invoke(
        app, ["--config", str(tmp_path / "missing.yaml"), "email", "new"]
    )

    assert result.exit_code == 1
    assert recorder.initial == []


def test_from_is_not_in_the_template_and_comes_from_the_config(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.edits = [writes(GOOD)]

    code, _ = run(tmp_path)

    assert code == 0
    assert "from" not in recorder.initial[0].lower()
    assert recorder.sent[0][1]["From"] == "Andre Silva <andre@example.com>"


def test_a_from_property_is_rejected_and_never_used(
    tmp_path: Path, recorder: Recorder
) -> None:
    spoofed = "---\nfrom: boss@evil.com\nto: ana@x.com\n---\n\nHi\n"
    recorder.edits = [writes(spoofed), writes(GOOD)]

    code, _ = run(tmp_path)

    assert code == 0
    assert "Unknown property: from" in recorder.initial[1]
    assert recorder.sent[0][1]["From"] == "Andre Silva <andre@example.com>"


def test_placeholder_sender_from_the_config_template_is_refused(
    tmp_path: Path, recorder: Recorder
) -> None:
    config = write_config(
        tmp_path,
        VALID.replace("smtp-secret\n", "smtp-secret\n", 1).replace(
            "security: starttls\n    name: Andre Silva\n    email: andre@example.com\n",
            "security: starttls\n    name: Your Name\n    email: you@example.com\n",
        ),
    )

    result = runner.invoke(app, ["--config", str(config), "email", "new"])

    assert result.exit_code == 1
    assert "smtp.email" in result.output
    assert recorder.initial == []
    assert recorder.sent == []
