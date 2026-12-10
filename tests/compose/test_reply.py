import pytest

from umail.compose.reply import build_reply, reply_subject

pytestmark = pytest.mark.usefixtures("utc")
OWN = ["andre@example.com", "andre@imap.example.com"]


def raw(
    *,
    sender: str = "Patricia Ludwig <patricia@x.com>",
    to: str = "Andre <andre@example.com>",
    cc: str = "",
    reply_to: str = "",
    subject: str = "Take a look",
    message_id: str = "<orig@x.com>",
    references: str = "",
    body: str = "Hi Andre,\n\nPlease check.",
) -> bytes:
    lines = [f"From: {sender}", f"To: {to}", f"Subject: {subject}"]
    lines.append("Date: Thu, 10 Dec 2026 00:42:11 +0000")
    for name, value in (
        ("Cc", cc),
        ("Reply-To", reply_to),
        ("Message-ID", message_id),
        ("References", references),
    ):
        if value:
            lines.append(f"{name}: {value}")
    return ("\r\n".join(lines) + "\r\n\r\n" + body + "\r\n").encode()


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("Hello", "Re: Hello"),
        ("Re: Hello", "Re: Hello"),
        ("RE: Hello", "RE: Hello"),
        ("re : Hello", "re : Hello"),
        ("Fwd: Hello", "Re: Fwd: Hello"),
        ("Research plan", "Re: Research plan"),
        ("", "Re:"),
    ],
)
def test_reply_subject(subject: str, expected: str) -> None:
    assert reply_subject(subject) == expected


def test_replies_to_the_sender() -> None:
    draft = build_reply(raw(), reply_all=False, quote=True, own=OWN)

    assert draft.to == ("Patricia Ludwig <patricia@x.com>",)
    assert draft.cc == draft.bcc == ()
    assert draft.subject == "Re: Take a look"
    assert draft.forwarded == () and draft.attach == ()


def test_reply_to_header_wins_over_from() -> None:
    message = raw(reply_to="Support Team <support@x.com>")

    draft = build_reply(message, reply_all=False, quote=True, own=OWN)

    assert draft.to == ("Support Team <support@x.com>",)


def test_display_names_with_commas_stay_in_one_piece() -> None:
    message = raw(sender='"Ludwig, Patricia" <patricia@x.com>')

    draft = build_reply(message, reply_all=False, quote=True, own=OWN)

    assert draft.to == ('"Ludwig, Patricia" <patricia@x.com>',)


def test_reply_all_adds_the_others_without_me_or_duplicates() -> None:
    message = raw(
        to="Andre <andre@example.com>, Bob <bob@x.com>, patricia@x.com",
        cc="ANDRE@imap.example.com, Carol <carol@x.com>, BOB@x.com",
    )

    draft = build_reply(message, reply_all=True, quote=True, own=OWN)

    assert draft.to == ("Patricia Ludwig <patricia@x.com>",)
    assert draft.cc == ("Bob <bob@x.com>", "Carol <carol@x.com>")


def test_reply_all_with_reply_to_copies_the_others_but_not_the_sender() -> None:
    message = raw(reply_to="list@x.com", to="Andre <andre@example.com>, bob@x.com")

    draft = build_reply(message, reply_all=True, quote=True, own=OWN)

    assert draft.to == ("list@x.com",)
    assert draft.cc == ("bob@x.com",)  # the sender is reached through Reply-To


def test_plain_reply_does_not_copy_anyone() -> None:
    message = raw(to="Andre <andre@example.com>, bob@x.com", cc="carol@x.com")

    assert build_reply(message, reply_all=False, quote=True, own=OWN).cc == ()


def test_replying_to_a_message_i_sent_goes_to_its_recipients() -> None:
    message = raw(
        sender="Andre <ANDRE@example.com>",
        to="Ana <ana@x.com>, Bob <bob@x.com>",
        cc="Carol <carol@x.com>, andre@example.com",
    )

    one = build_reply(message, reply_all=False, quote=True, own=OWN)
    everyone = build_reply(message, reply_all=True, quote=True, own=OWN)

    assert one.to == ("Ana <ana@x.com>", "Bob <bob@x.com>")
    assert one.cc == ()
    assert everyone.to == ("Ana <ana@x.com>", "Bob <bob@x.com>")
    assert everyone.cc == ("Carol <carol@x.com>",)


def test_no_usable_sender_leaves_to_empty() -> None:
    message = b"Subject: x\r\nMessage-ID: <m@x>\r\n\r\nbody\r\n"

    draft = build_reply(message, reply_all=False, quote=True, own=OWN)

    assert draft.to == ()


def test_threading_headers() -> None:
    message = raw(references="<a@x.com> <b@x.com>")

    draft = build_reply(message, reply_all=False, quote=True, own=OWN)

    assert draft.in_reply_to == "<orig@x.com>"
    assert draft.references == "<a@x.com> <b@x.com> <orig@x.com>"


def test_threading_starts_a_new_chain_without_references() -> None:
    draft = build_reply(raw(), reply_all=False, quote=True, own=OWN)

    assert draft.in_reply_to == "<orig@x.com>"
    assert draft.references == "<orig@x.com>"


def test_no_message_id_means_no_threading_headers() -> None:
    draft = build_reply(
        raw(message_id="", references="<a@x.com>"),
        reply_all=False, quote=True, own=OWN,
    )  # fmt: skip

    assert draft.in_reply_to == ""
    assert draft.references == ""


def test_the_original_is_quoted_below_the_cursor() -> None:
    draft = build_reply(raw(), reply_all=False, quote=True, own=OWN)

    assert draft.body == (
        "\n"
        + "> On 2026-12-10 00:42, Patricia Ludwig <patricia@x.com> wrote:\n"
        + ">\n"
        + "> Hi Andre,\n"
        + ">\n"
        + "> Please check.\n"
    )


def test_quoted_replies_are_nested() -> None:
    message = raw(body="Sure.\n\n> earlier text")

    body = build_reply(message, reply_all=False, quote=True, own=OWN).body

    assert body.endswith("> Sure.\n>\n> > earlier text\n")


def test_no_quote() -> None:
    draft = build_reply(raw(), reply_all=False, quote=False, own=OWN)

    assert draft.body == ""


def test_an_empty_original_only_gets_the_attribution() -> None:
    draft = build_reply(raw(body=""), reply_all=False, quote=True, own=OWN)

    assert draft.body == (
        "\n> On 2026-12-10 00:42, Patricia Ludwig <patricia@x.com> wrote:\n"
    )
