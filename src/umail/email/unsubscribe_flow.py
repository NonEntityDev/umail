"""Showing a message's unsubscribe link: ``email unsubscribe`` and ``workflow``."""

from umail.errors import InvalidInput
from umail.render.unsubscribe import find_unsubscribe
from umail.services.container import Services
from umail.views import unsubscribe as view


def show_unsubscribe_link(services: Services, folder: str, uid: int) -> None:
    """Show the link or say there is none. Nothing is opened or marked as read."""
    raw = services.messages.fetch(folder, uid).data
    try:
        found = find_unsubscribe(raw, uid=uid)
    except Exception as e:  # untrusted input must never crash the command
        raise InvalidInput(f"Could not read message {uid} ({e})") from e
    view.show_unsubscribe(found)
