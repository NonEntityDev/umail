"""Writing and sending a reply, shared by ``email reply`` and ``workflow``."""

from umail.boundary import show_error
from umail.compose.draft import Draft
from umail.email.compose_flow import Outcome, compose_and_send
from umail.errors import MailboxError
from umail.services.container import Services
from umail.views import compose as view


def send_reply(services: Services, folder: str, uid: int, initial: Draft) -> Outcome:
    """Edit and send the reply; the original is marked as answered if it is sent."""

    def mark_answered() -> None:
        try:
            services.messages.mark_answered(folder, uid)
        except MailboxError as e:
            show_error(str(e))
            view.show_answer_warning(uid)
        else:
            view.show_marked_answered(uid)

    return compose_and_send(services, initial, on_sent=mark_answered)
