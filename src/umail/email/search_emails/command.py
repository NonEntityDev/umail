"""``umail email search``: find messages by what they say."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.email.options import (
    AfterOption,
    BeforeOption,
    LimitOption,
    OrderOption,
    Output,
    OutputOption,
    SortByOption,
    date_range,
)
from umail.services.messages import SortField, SortOrder
from umail.views import messages as view
from umail.views.mailbox import show_mailbox


@handled
def search_emails(
    ctx: typer.Context,
    term: Annotated[
        str,
        typer.Argument(
            metavar="TERM",
            help="What to look for, e.g. netflix, from:andre or subject:*invoice*.",
        ),
    ],
    folder: Annotated[
        str | None,
        typer.Option(
            "--folder",
            "-f",
            help="Folder to search.",
            show_default="the folder the server marks \\All",
        ),
    ] = None,
    sort_by: SortByOption = SortField.DATE,
    order: OrderOption = SortOrder.DESC,
    after: AfterOption = None,
    before: BeforeOption = None,
    limit: LimitOption = None,
    output: OutputOption = Output.SUMMARY,
) -> None:
    """Search the messages of a folder, newest first unless sorted otherwise.

    TERM is free text, which is looked for in the sender, the recipients (To and
    Cc), the subject, the body and the names and types of the attachments, or
    FIELD:TEXT to look only at one of from, to, cc, subject, body and attachment.
    Case does not matter. TEXT is matched as a substring; * and ? stand for any
    text and any one character; TEXT between slashes is a regular expression
    (subject:/^invoice \\d+$/). With --output uid only the UIDs are printed, one
    per line, for other commands.
    """
    services = cast(AppContext, ctx.obj).services()
    start, end = date_range(after, before)
    services.messages.check_term(term)
    # Before prepare_search, which may connect and ask for the password.
    show_mailbox(services.credentials.config().mailbox, to_stderr=output is Output.UID)
    plan = services.messages.prepare_search(term, folder)
    if output is Output.SUMMARY:
        view.show_searching(plan.folder, plan.term, limit, start, end)
    with view.searching() as progress:
        found = services.messages.search(
            plan,
            limit,
            sort_by,
            order,
            start,
            end,
            progress,
            with_locations=output is Output.SUMMARY,
        )
    if output is Output.UID:
        view.show_uids(found)
    else:
        view.show_messages(found)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("search")(search_emails)
