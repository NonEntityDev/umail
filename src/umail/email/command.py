"""``umail email``: commands that work with email messages."""

import typer

from umail.email.delete import command as delete
from umail.email.forward import command as forward
from umail.email.move import command as move
from umail.email.new import command as new
from umail.email.read import command as read
from umail.email.reply import command as reply
from umail.email.search import command as search

app = typer.Typer(help="Work with email messages.", no_args_is_help=True)

search.register(app)
delete.register(app)
read.register(app)
new.register(app)
move.register(app)
forward.register(app)
reply.register(app)


def register(parent: typer.Typer) -> None:
    """Attach the ``email`` group to ``parent``."""
    parent.add_typer(app, name="email")
