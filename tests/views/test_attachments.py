from pathlib import Path

import pytest

from tests.helpers import content
from umail.models import AttachmentContent, AttachmentInfo
from umail.views import attachments as view

PDF = AttachmentInfo(1, "Budget [2027].pdf", "application/pdf", 2048)
UNKNOWN = AttachmentInfo(2, "x.bin", "application/octet-stream", None)


def test_none(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_attachments(9, ())

    assert content(capsys.readouterr().out) == ["Message 9 has no attachments."]


def test_attachments_are_listed_with_number_name_size_and_type(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_attachments(9, (PDF, UNKNOWN))

    assert content(capsys.readouterr().out) == [
        "Attachments",
        "# Name Size Type",
        "1 Budget [2027].pdf 2.0 KB application/pdf",
        "2 x.bin - application/octet-stream",
        "2 attachments found.",
    ]


def test_one_attachment_is_counted_in_the_singular(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_attachments(9, (PDF,))

    assert content(capsys.readouterr().out)[-1] == "1 attachment found."


def test_saved(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_saved(AttachmentContent(PDF, b"x" * 2048), Path("/out/a.pdf"))

    assert content(capsys.readouterr().out) == [
        "Saved Budget [2027].pdf (2.0 KB) to /out/a.pdf"
    ]
