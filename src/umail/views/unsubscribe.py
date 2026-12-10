"""How the unsubscribe links of a message are shown."""

from rich.style import Style
from rich.text import Text

from umail.infra.console import out
from umail.models import LinkSource, UnsubscribeInfo


def render_unsubscribe(info: UnsubscribeInfo) -> Text:
    """Sender, subject, then each link in full and clickable."""
    text = Text(f"From:    {info.sender}\nSubject: {info.subject}\n\n")
    if info.source is None:
        text.append(f"No unsubscribe link found in message {info.uid}.")
        return text
    noun = "link" if len(info.links) == 1 else "links"
    where = (
        "from the List-Unsubscribe header"
        if info.source is LinkSource.HEADER
        else "a guess, found in the message body"
    )
    text.append(f"Unsubscribe {noun} ({where}):")
    for url in info.links:
        text.append("\n  ")
        text.append(url, style=Style(link=url))
    return text


def show_unsubscribe(info: UnsubscribeInfo) -> None:
    out.print(render_unsubscribe(info), soft_wrap=True)
