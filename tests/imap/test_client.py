import pytest

from umail.imap.client import (
    Folder,
    decode_modified_utf7,
    encode_modified_utf7,
    parse_list_line,
    quote_mailbox,
)


def test_parse_quoted_name() -> None:
    assert parse_list_line('(\\HasNoChildren) "/" "INBOX"') == Folder(
        "INBOX", "/", ("\\HasNoChildren",)
    )


def test_parse_atom_name_and_multiple_flags() -> None:
    assert parse_list_line('(\\Noselect \\HasChildren) "." Archive') == Folder(
        "Archive", ".", ("\\Noselect", "\\HasChildren")
    )


def test_parse_nil_delimiter_and_no_flags() -> None:
    assert parse_list_line('() NIL "Flat"') == Folder("Flat", None, ())


def test_parse_name_with_spaces_and_escaped_quote() -> None:
    folder = parse_list_line(r'(\Sent) "/" "My \"Sent\" Mail"')

    assert folder is not None
    assert folder.name == 'My "Sent" Mail'


def test_parse_decodes_modified_utf7() -> None:
    folder = parse_list_line('(\\HasNoChildren) "/" "Entrada &AOc-&APU-es"')

    assert folder is not None
    assert folder.name == "Entrada ções"


def test_unparseable_line_is_ignored() -> None:
    assert parse_list_line("garbage") is None


@pytest.mark.parametrize(
    ("encoded", "decoded"),
    [
        ("INBOX", "INBOX"),
        ("&-", "&"),
        ("Caf&AOk-", "Café"),
        ("&ZeVnLIqe-", "日本語"),
        ("Tom &- Jerry", "Tom & Jerry"),
    ],
)
def test_decode_modified_utf7(encoded: str, decoded: str) -> None:
    assert decode_modified_utf7(encoded) == decoded


@pytest.mark.parametrize(
    "name", ["INBOX", "Tom & Jerry", "Entrada ções", "日本語", "Sent/2024", 'a"b']
)
def test_encode_modified_utf7_round_trips(name: str) -> None:
    assert decode_modified_utf7(encode_modified_utf7(name)) == name


def test_encode_modified_utf7_known_values() -> None:
    assert encode_modified_utf7("Café") == "Caf&AOk-"
    assert encode_modified_utf7("&") == "&-"


def test_quote_mailbox_quotes_and_escapes() -> None:
    assert quote_mailbox("My Mail") == '"My Mail"'
    assert quote_mailbox('a"b\\c') == '"a\\"b\\\\c"'
