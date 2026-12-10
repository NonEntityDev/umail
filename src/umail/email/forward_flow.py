"""Writing and sending a forward, shared by ``email forward`` and ``workflow``."""

from pathlib import Path

from umail.email.compose_flow import Outcome, compose_and_send, with_options
from umail.models import ForwardPreparation
from umail.services.container import Services
from umail.views import compose as view


def send_forward(
    services: Services,
    preparation: ForwardPreparation,
    *,
    to: list[str] | None = None,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    subject: str = "",
    attach: list[Path] | None = None,
) -> Outcome:
    """Warn about left-out attachments, then edit and send the forward."""
    view.show_skipped_attachments(preparation.skipped)
    initial = with_options(
        preparation.draft, to=to, cc=cc, bcc=bcc, subject=subject, attach=attach
    )
    return compose_and_send(services, initial)
