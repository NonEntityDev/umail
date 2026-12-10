from rich.style import Style

from tests.helpers import content
from umail.models import LinkSource, UnsubscribeInfo
from umail.views import unsubscribe as view

LONG = "https://x.com/u?token=" + "a" * 300


def info(*links: str, source: LinkSource | None) -> UnsubscribeInfo:
    return UnsubscribeInfo(7, "a@x.com", "[b]S[/]", links, source)


def test_header_links_are_listed_whole_and_clickable() -> None:
    text = view.render_unsubscribe(
        info(LONG, "mailto:u@x.com", source=LinkSource.HEADER)
    )
    assert content(text.plain) == [
        "From: a@x.com",
        "Subject: [b]S[/]",
        "Unsubscribe links (from the List-Unsubscribe header):",
        LONG,
        "mailto:u@x.com",
    ]
    clickable = [
        s.style.link for s in text.spans if isinstance(s.style, Style) and s.style.link
    ]
    assert clickable == [LONG, "mailto:u@x.com"]


def test_a_body_link_is_labelled_as_a_guess() -> None:
    text = view.render_unsubscribe(info("https://x.com/u", source=LinkSource.BODY))
    assert "Unsubscribe link (a guess, found in the message body):" in text.plain


def test_nothing_found_says_so() -> None:
    text = view.render_unsubscribe(info(source=None))
    assert content(text.plain)[-1] == "No unsubscribe link found in message 7."
