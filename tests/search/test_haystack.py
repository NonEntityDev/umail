from email.message import EmailMessage

from umail.search.haystack import haystack_of


def message(body: str = "Hello there", *, attach: bool = False) -> bytes:
    msg = EmailMessage()
    msg["From"] = "Andre Silva <andre@example.com>"
    msg["To"] = "Ana <ana@x.com>, bob@y.com"
    msg["Cc"] = "carol@z.com"
    msg["Subject"] = "Café menu"
    msg.set_content(body)
    if attach:
        msg.add_attachment(
            b"%PDF", maintype="application", subtype="pdf", filename="Budget 2027.pdf"
        )
    return msg.as_bytes()


def test_headers_keep_display_names_and_addresses_and_decode_words() -> None:
    found = haystack_of(message(), full=False)

    assert found.sender == "Andre Silva <andre@example.com>"
    assert found.to == "Ana <ana@x.com>, bob@y.com"
    assert found.cc == "carol@z.com"
    assert found.subject == "Café menu"


def test_a_header_only_haystack_has_no_body_or_attachments() -> None:
    found = haystack_of(message(attach=True), full=False)

    assert (found.body, found.attachments) == ("", ())


def test_a_full_haystack_has_the_body_and_the_attachment_names_and_types() -> None:
    found = haystack_of(message("Pay the invoice", attach=True), full=True)

    assert "Pay the invoice" in found.body
    assert found.attachments == ("Budget 2027.pdf", "application/pdf")
    assert found.subject == "Café menu"


def test_encoded_headers_and_folded_lines_are_one_clean_line() -> None:
    raw = (
        b"From: =?UTF-8?Q?Andr=C3=A9?= <a@x.com>\r\n"
        b"Subject: first\r\n   second\r\n\r\nbody\r\n"
    )

    found = haystack_of(raw, full=False)

    assert found.sender == "André <a@x.com>"
    assert found.subject == "first second"


def test_missing_headers_are_empty() -> None:
    found = haystack_of(b"Subject: x\r\n\r\nbody\r\n", full=True)

    assert (found.sender, found.to, found.cc) == ("", "", "")
    assert found.body.strip() == "body"


def test_garbage_does_not_raise() -> None:
    found = haystack_of(b"\xff\xfe not a message at all", full=True)

    assert isinstance(found.body, str)
