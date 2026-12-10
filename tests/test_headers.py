"""Headers that Python's email parser refuses must not stop anything."""


from umail.imap.messages import parse_header
from umail.render import markdown
from umail.search.haystack import haystack_of

# an encoded line break in a display name: legal to send, refused by the parser
RAW = (
    b"From: =?utf-8?q?Eve=0Ax?= <e@x.y>\r\n"
    + b"To: Andre <andre@example.com>\r\n"
    + b"Subject: Hi\r\n\r\nHello\r\n"
)


def test_listing_reads_such_a_sender() -> None:
    assert parse_header(RAW) == ("Hi", "e@x.y")


def test_reading_such_a_message_works() -> None:
    message = markdown.read_message(RAW)

    assert "e@x.y" in message.sender
    assert "\n" not in message.sender
    assert "e@x.y" in markdown.render(RAW, uid=1, folder="INBOX").markdown


def test_searching_such_a_message_works() -> None:
    for full in (False, True):
        assert "e@x.y" in str(haystack_of(RAW, full=full))


def test_an_encoded_word_with_an_unknown_charset_is_kept_as_it_came() -> None:
    raw = b"From: =?nope?q?Eve=0Ax?= <e@x.y>\r\nSubject: Hi\r\n\r\n"

    assert parse_header(raw) == ("Hi", "e@x.y")
