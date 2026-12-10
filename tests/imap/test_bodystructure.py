import pytest

from umail.imap.bodystructure import attachment_types, find_bodystructure, parse

PLAIN = b'("TEXT" "PLAIN" ("CHARSET" "UTF-8") NIL NIL "7BIT" 120 4 NIL NIL NIL NIL)'
PDF = (
    b'("APPLICATION" "PDF" ("NAME" "a.pdf") NIL NIL "BASE64" 1000 NIL '
    b'("ATTACHMENT" ("FILENAME" "a.pdf")) NIL NIL)'
)
PNG = (
    b'("IMAGE" "PNG" ("NAME" "b.png") NIL NIL "BASE64" 500 NIL '
    b'("ATTACHMENT" ("FILENAME" "b.png")) NIL NIL)'
)
INLINE_PNG = (
    b'("IMAGE" "PNG" ("NAME" "logo.png") "<cid1>" NIL "BASE64" 99 NIL '
    b'("INLINE" ("FILENAME" "logo.png")) NIL NIL)'
)
HTML = b'("TEXT" "HTML" ("CHARSET" "UTF-8") NIL NIL "7BIT" 300 8 NIL NIL NIL NIL)'


def multipart(subtype: bytes, *parts: bytes) -> bytes:
    return b"(" + b"".join(parts) + b' "' + subtype + b'" ("BOUNDARY" "x") NIL NIL NIL)'


def test_plain_message_has_no_attachments() -> None:
    assert attachment_types(PLAIN) == ()


def test_no_structure_means_zero() -> None:
    assert attachment_types(None) == ()


def test_attachments_next_to_an_alternative_body_are_tallied_by_type() -> None:
    structure = multipart(b"MIXED", multipart(b"ALTERNATIVE", PLAIN, HTML), PDF, PNG)

    assert attachment_types(structure) == (
        ("application/pdf", 1),
        ("image/png", 1),
    )


def test_inline_images_are_not_attachments() -> None:
    structure = multipart(b"RELATED", HTML, INLINE_PNG)

    assert attachment_types(structure) == ()


def test_a_named_part_without_disposition_is_an_attachment() -> None:
    zipped = (
        b'("APPLICATION" "ZIP" ("NAME" "x.zip") NIL NIL "BASE64" 5 NIL NIL NIL NIL)'
    )
    unnamed = b'("APPLICATION" "OCTET-STREAM" NIL NIL NIL "BASE64" 5 NIL NIL NIL NIL)'

    assert attachment_types(zipped) == (("application/zip", 1),)
    assert attachment_types(unnamed) == ()


def test_attached_message_counts_once_and_its_inner_parts_do_not() -> None:
    inner = multipart(b"MIXED", PLAIN, PDF)
    envelope = (
        b'("Thu, 1 Jan 2026 10:00:00 +0000" "inner (subject)" '
        b'(("A" NIL "a" "x.com")) NIL NIL NIL NIL NIL NIL "<id@x>")'
    )
    forwarded = (
        b'("MESSAGE" "RFC822" ("NAME" "fwd.eml") NIL NIL "7BIT" 800 '
        + envelope
        + b" "
        + inner
        + b' 20 NIL ("ATTACHMENT" ("FILENAME" "fwd.eml")) NIL NIL)'
    )

    assert attachment_types(multipart(b"MIXED", PLAIN, forwarded)) == (
        ("message/rfc822", 1),
    )


def test_quotes_and_parentheses_inside_strings() -> None:
    tricky = (
        b'("APPLICATION" "PDF" ("NAME" "a (1) \\"x\\".pdf") NIL NIL "BASE64" 5 NIL '
        b'("ATTACHMENT" ("FILENAME" "a (1) \\"x\\".pdf")) NIL NIL)'
    )

    assert attachment_types(multipart(b"MIXED", PLAIN, tricky)) == (
        ("application/pdf", 1),
    )


@pytest.mark.parametrize("broken", [b"(", b'("TEXT" "PLAIN"', b")(", b"", b'("a" "b'])
def test_malformed_structures_count_as_zero(broken: bytes) -> None:
    assert attachment_types(broken) == ()


def test_find_bodystructure_inside_a_fetch_response() -> None:
    blob = (
        b"7 (UID 7 FLAGS (\\Seen) BODYSTRUCTURE "
        + PDF
        + b" BODY[HEADER.FIELDS (SUBJECT)] {5}"
    )

    assert find_bodystructure(blob) == PDF
    assert find_bodystructure(b"7 (UID 7 FLAGS ())") is None
    assert find_bodystructure(b"BODYSTRUCTURE NIL") is None


def test_parse_returns_nested_lists_and_nil() -> None:
    assert parse(b'("a" NIL ("b" "c d"))') == ["a", None, ["b", "c d"]]


def test_types_are_tallied_most_frequent_first_then_alphabetically() -> None:
    def part(main: bytes, sub: bytes, name: bytes) -> bytes:
        return (
            b'("'
            + main
            + b'" "'
            + sub
            + b'" ("NAME" "'
            + name
            + b'") NIL NIL "BASE64" 5 NIL '
            + b'("ATTACHMENT" ("FILENAME" "'
            + name
            + b'")) NIL NIL)'
        )

    structure = multipart(
        b"MIXED",
        PLAIN,
        part(b"APPLICATION", b"PDF", b"a.pdf"),
        part(b"APPLICATION", b"ZIP", b"1.zip"),
        part(b"APPLICATION", b"ZIP", b"2.zip"),
        part(b"IMAGE", b"PNG", b"x.png"),
    )

    assert attachment_types(structure) == (
        ("application/zip", 2),
        ("application/pdf", 1),
        ("image/png", 1),
    )
