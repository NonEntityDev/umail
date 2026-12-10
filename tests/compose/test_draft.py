from pathlib import Path

import pytest

from umail.compose.draft import (
    Draft,
    DraftError,
    add_error_banner,
    parse,
    render_template,
    split_addresses,
)


def make_draft(*, attach: list[Path] | None = None) -> Draft:
    return Draft(
        to=("ana@x.com", "Bob Jones <bob@x.com>"),
        cc=("carol@x.com",),
        bcc=(),
        subject="Hello: a #test",
        attach=tuple(attach or ()),
        body="Hi **there**\n",
    )


def test_round_trip(tmp_path: Path) -> None:
    attachment = tmp_path / "a.pdf"
    attachment.write_bytes(b"x")
    draft = make_draft(attach=[attachment])

    assert parse(render_template(draft)) == draft


def test_template_layout() -> None:
    text = render_template(make_draft())

    assert text.startswith("---\nto:\n  - ana@x.com\n  - Bob Jones <bob@x.com>\n")
    assert "\nbcc: []\n" in text
    assert text.endswith("---\n\nHi **there**\n")


def test_error_banner_is_ignored_on_parse_and_replaced() -> None:
    text = render_template(make_draft())
    once = add_error_banner(text, "first problem")
    twice = add_error_banner(once, "second\nproblem")

    assert once.startswith("<!-- ERROR: first problem -->\n---\n")
    assert twice.startswith("<!-- ERROR: second problem -->\n---\n")
    assert twice.count("ERROR") == 1
    assert parse(twice) == parse(text)


def test_scalar_is_a_one_item_list() -> None:
    draft = parse("---\nto: ana@x.com\ncc: carol@x.com, dave@x.com\n---\n\nHi\n")

    assert draft.to == ("ana@x.com",)
    assert draft.cc == ("carol@x.com", "dave@x.com")


def test_blank_values_are_empty() -> None:
    draft = parse("---\nto: ana@x.com\ncc:\nbcc:\nsubject:\nattach:\n---\n\nHi\n")

    assert (draft.cc, draft.bcc, draft.subject, draft.attach) == ((), (), "", ())


def test_split_addresses_comma_separated_values() -> None:
    assert split_addresses(["a@x.com, b@x.com", "c@x.com", " "]) == [
        "a@x.com",
        "b@x.com",
        "c@x.com",
    ]


def test_quoted_comma_in_display_name() -> None:
    assert split_addresses(['"Doe, Jane" <j@x.com>']) == ['"Doe, Jane" <j@x.com>']


@pytest.mark.parametrize(
    "value",
    [
        "nope",
        "a@",
        "@x.com",
        "a b@x.com",
        "a@@x.com",
        "a@x.com\r\nBcc: z@x.com",
        "a@x.com\nz@x.com",
    ],
)
def test_invalid_addresses(value: str) -> None:
    with pytest.raises(DraftError, match="Invalid address"):
        _ = split_addresses([value])


def test_subject_with_newline_is_rejected() -> None:
    text = "---\nto: a@x.com\nsubject: |\n  one\n  two\n---\n\nHi\n"

    with pytest.raises(DraftError, match="subject"):
        _ = parse(text)


def test_subject_whitespace_is_collapsed() -> None:
    assert parse("---\nto: a@x.com\nsubject: '  a   b  '\n---\n\nHi\n").subject == "a b"


def test_missing_to() -> None:
    with pytest.raises(DraftError, match="at least one"):
        _ = parse("---\nsubject: x\n---\n\nHi\n")


def test_unknown_key() -> None:
    with pytest.raises(DraftError, match="Unknown property: cd"):
        _ = parse("---\nto: a@x.com\ncd: b@x.com\n---\n\nHi\n")


def test_missing_attachment_file(tmp_path: Path) -> None:
    text = f"---\nto: a@x.com\nattach:\n  - {tmp_path}/nope.pdf\n---\n\nHi\n"

    with pytest.raises(DraftError, match="Attachment not found"):
        _ = parse(text)


def test_attachment_directory_is_rejected(tmp_path: Path) -> None:
    text = f"---\nto: a@x.com\nattach: {tmp_path}\n---\n\nHi\n"

    with pytest.raises(DraftError, match="not a file"):
        _ = parse(text)


def test_tilde_in_attach_is_expanded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")

    draft = parse("---\nto: a@x.com\nattach: ~/a.txt\n---\n\nHi\n")

    assert draft.attach == (tmp_path / "a.txt",)


def test_no_frontmatter() -> None:
    with pytest.raises(DraftError, match="frontmatter"):
        _ = parse("just a body\n")


def test_unclosed_frontmatter() -> None:
    with pytest.raises(DraftError, match="frontmatter"):
        _ = parse("---\nto: a@x.com\n\nbody\n")


def test_bad_yaml_message_is_single_line() -> None:
    with pytest.raises(DraftError) as info:
        _ = parse("---\nto: [a@x.com\nsubject: 'x\n---\n\nHi\n")

    assert "\n" not in str(info.value)
    assert "frontmatter" in str(info.value).lower()


def test_frontmatter_must_be_a_mapping() -> None:
    with pytest.raises(DraftError, match="frontmatter"):
        _ = parse("---\n- a\n- b\n---\n\nHi\n")


def test_windows_line_endings_and_body_trimming() -> None:
    draft = parse("---\r\nto: a@x.com\r\n---\r\n\r\n\r\nHi\r\n\r\n\r\n")

    assert draft.body == "Hi\n"


def test_empty_body() -> None:
    assert parse("---\nto: a@x.com\n---\n\n  \n").body == ""
