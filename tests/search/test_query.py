import pytest

from umail.search.query import Field, Haystack, QueryError, matches, parse_query


def hay(
    sender: str = "",
    to: str = "",
    cc: str = "",
    subject: str = "",
    body: str = "",
    attachments: tuple[str, ...] = (),
) -> Haystack:
    return Haystack(sender, to, cc, subject, body, attachments)


# ---------------------------------------------------------------- parsing


@pytest.mark.parametrize(
    ("text", "field", "value"),
    [
        ("netflix", None, "netflix"),
        ("  netflix  ", None, "netflix"),
        ("monthly invoice", None, "monthly invoice"),
        ("from:andre", Field.FROM, "andre"),
        ("FROM:andre", Field.FROM, "andre"),
        ("to:ana", Field.TO, "ana"),
        ("cc:bob", Field.CC, "bob"),
        ("subject:netflix", Field.SUBJECT, "netflix"),
        ("body:hello world", Field.BODY, "hello world"),
        ("attachment:pdf", Field.ATTACHMENT, "pdf"),
        ("attachments:pdf", Field.ATTACHMENT, "pdf"),
        ("from: andre", Field.FROM, "andre"),
    ],
)
def test_field_prefix_and_value(text: str, field: Field | None, value: str) -> None:
    query = parse_query(text)

    assert (query.field, query.value) == (field, value)
    assert query.text == text.strip()


@pytest.mark.parametrize("text", ["http://x.com", "re: hello", "foo:bar", "a:b:c"])
def test_an_unknown_prefix_is_just_text(text: str) -> None:
    query = parse_query(text)

    assert query.field is None
    assert query.value == text


@pytest.mark.parametrize("text", ["", "   ", "\n"])
def test_an_empty_term_is_refused(text: str) -> None:
    with pytest.raises(QueryError, match="empty"):
        _ = parse_query(text)


@pytest.mark.parametrize("text", ["from:", "subject:   ", "body://"])
def test_a_field_without_a_value_is_refused(text: str) -> None:
    with pytest.raises(QueryError):
        _ = parse_query(text)


def test_an_invalid_regex_is_refused_with_the_reason() -> None:
    with pytest.raises(QueryError, match=r"Invalid regular expression /\(a/"):
        _ = parse_query("subject:/(a/")


# ----------------------------------------------------------- plain text


def test_plain_text_is_a_case_insensitive_substring() -> None:
    query = parse_query("subject:netflix")

    assert matches(query, hay(subject="Your NETFLIX bill"))
    assert not matches(query, hay(subject="Net flix"))


def test_plain_text_is_literal_not_a_pattern() -> None:
    query = parse_query("subject:a.c(d)")

    assert matches(query, hay(subject="x a.c(d) y"))
    assert not matches(query, hay(subject="abc"))


def test_a_field_only_looks_at_its_own_value() -> None:
    query = parse_query("subject:netflix")

    assert not matches(query, hay(sender="netflix@x.com", body="netflix"))


@pytest.mark.parametrize(
    ("text", "haystack"),
    [
        ("from:andre", hay(sender="Andre Silva <a@x.com>")),
        ("to:ana", hay(to="Ana <ana@y.com>")),
        ("cc:carol", hay(cc="carol@z.com")),
        ("body:refund", hay(body="your refund is ready")),
        ("attachment:pdf", hay(attachments=("Budget.xlsx", "application/pdf"))),
        ("attachment:budget", hay(attachments=("Budget.xlsx", "application/x"))),
    ],
)
def test_each_field_matches_its_own_data(text: str, haystack: Haystack) -> None:
    assert matches(parse_query(text), haystack)


def test_free_text_matches_any_field() -> None:
    query = parse_query("netflix")

    for haystack in (
        hay(sender="netflix@x.com"),
        hay(to="netflix@x.com"),
        hay(cc="netflix@x.com"),
        hay(subject="Netflix"),
        hay(body="about netflix"),
        hay(attachments=("netflix.pdf",)),
    ):
        assert matches(query, haystack)
    assert not matches(query, hay(subject="other", body="other"))


# ------------------------------------------------------------- wildcards


def test_wildcards_star_and_question_mark() -> None:
    query = parse_query("subject:*netflix*")

    assert query.field is Field.SUBJECT
    assert matches(query, hay(subject="Your netflix bill"))
    assert matches(query, hay(subject="netflix"))
    assert not matches(query, hay(subject="net flix"))


def test_star_stands_for_any_text_in_the_middle() -> None:
    query = parse_query("subject:inv*2026")

    assert matches(query, hay(subject="Invoice for 2026"))
    assert not matches(query, hay(subject="Invoice for 2025"))


def test_question_mark_is_one_character() -> None:
    query = parse_query("subject:b?t")

    assert matches(query, hay(subject="a bat"))
    assert matches(query, hay(subject="BIT"))
    assert not matches(query, hay(subject="bt"))
    assert not matches(query, hay(subject="boot"))


def test_other_regex_characters_in_a_wildcard_are_literal() -> None:
    query = parse_query("attachment:*.pdf")

    assert matches(query, hay(attachments=("report.pdf",)))
    assert not matches(query, hay(attachments=("reportXpdf",)))


def test_wildcards_are_unanchored_like_plain_text() -> None:
    assert matches(
        parse_query("from:*@claro.com.br"), hay(sender="Ana <ana@claro.com.br>")
    )
    assert matches(parse_query("from:ana*"), hay(sender="Maria Ana Silva"))


# ----------------------------------------------------------------- regex


def test_a_regex_is_written_between_slashes() -> None:
    query = parse_query("subject:/net.?flix/")

    assert query.field is Field.SUBJECT
    assert matches(query, hay(subject="Net-Flix"))
    assert matches(query, hay(subject="netflix"))
    assert not matches(query, hay(subject="net  flix"))


def test_regex_anchors_and_classes_work() -> None:
    query = parse_query(r"subject:/^invoice \d{4}$/")

    assert matches(query, hay(subject="Invoice 2026"))
    assert not matches(query, hay(subject="Invoice 26"))
    assert not matches(query, hay(subject="My Invoice 2026"))


def test_regex_anchors_work_per_line_in_the_body() -> None:
    query = parse_query("body:/^total: \\d+$/")

    assert matches(query, hay(body="hello\nTotal: 42\nbye"))


def test_a_regex_without_a_field_searches_every_field() -> None:
    query = parse_query("/n.tflix/")

    assert query.field is None
    assert matches(query, hay(attachments=("x", "NETFLIX.pdf")))


def test_a_slash_in_the_middle_is_plain_text() -> None:
    query = parse_query("subject:a/b")

    assert matches(query, hay(subject="x a/b y"))
    assert not matches(query, hay(subject="a b"))


# ---------------------------------------------------------- attachments


def test_attachment_matches_if_name_or_type_matches() -> None:
    by_name = parse_query("attachment:budget*")
    by_type = parse_query("attachment:application/pdf")

    files = hay(attachments=("Budget 2027.xlsx", "application/vnd.ms-excel"))
    assert matches(by_name, files)
    assert not matches(by_type, files)
    assert matches(by_type, hay(attachments=("a.pdf", "application/pdf")))


def test_a_regex_is_tried_on_each_attachment_value_alone() -> None:
    query = parse_query("attachment:/^a\\.pdf$/")

    assert matches(query, hay(attachments=("a.pdf", "application/pdf")))


# ----------------------------------------------------------------- needs


@pytest.mark.parametrize(
    ("text", "needs_body"),
    [
        ("from:x", False),
        ("to:x", False),
        ("cc:x", False),
        ("subject:x", False),
        ("body:x", True),
        ("attachment:x", True),
        ("x", True),
    ],
)
def test_only_some_searches_need_the_whole_message(text: str, needs_body: bool) -> None:
    assert parse_query(text).needs_message is needs_body
