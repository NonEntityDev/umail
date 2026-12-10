from pathlib import Path

import pytest

from umail.models import AttachmentContent, AttachmentInfo
from umail.views import attachments as view

PDF = AttachmentInfo(1, "Budget [2027].pdf", "application/pdf", 2048)
UNKNOWN = AttachmentInfo(2, "x.bin", "application/octet-stream", None)


def test_none(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_attachments(9, ())

    assert capsys.readouterr().out == "Message 9 has no attachments.\n"


def test_table(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_attachments(9, (PDF, UNKNOWN))

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["#", "Name", "Size", "Type"]
    assert lines[1].split() == [
        "1",
        "Budget",
        "[2027].pdf",
        "2.0",
        "KB",
        "application/pdf",
    ]
    assert lines[2].split() == ["2", "x.bin", "-", "application/octet-stream"]


def test_saved(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_saved(AttachmentContent(PDF, b"x" * 2048), Path("/out/a.pdf"))

    assert capsys.readouterr().out == (
        "Saved Budget [2027].pdf (2.0 KB) to /out/a.pdf\n"
    )
