"""``umail email``: commands that work with email messages."""

import typer

from umail.email.delete import command as delete
from umail.email.forward import command as forward
from umail.email.list_emails import command as list_emails
from umail.email.move import command as move
from umail.email.new import command as new
from umail.email.read import command as read
from umail.email.reply import command as reply
from umail.email.search_emails import command as search_emails
from umail.email.unsubscribe import command as unsubscribe
from umail.email.workflow import command as workflow

app = typer.Typer(help="Work with email messages.", no_args_is_help=True)

list_emails.register(app)
search_emails.register(app)
delete.register(app)
read.register(app)
new.register(app)
move.register(app)
forward.register(app)
reply.register(app)
workflow.register(app)
unsubscribe.register(app)


def register(parent: typer.Typer) -> None:
    """Attach the ``email`` group to ``parent``."""
    parent.add_typer(app, name="email")
