"""Options shared by the commands that list or search messages."""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated

import typer

from umail.errors import InvalidInput
from umail.services.messages import SortField, SortOrder

DATE_FORMAT = "%Y-%m-%d"


class Output(StrEnum):
    """What a list or a search prints."""

    SUMMARY = "summary"
    UID = "uid"


SortByOption = Annotated[
    SortField,
    typer.Option(
        "--sort-by",
        "--sort_by",
        case_sensitive=False,
        help="Field to sort by.",
    ),
]
OrderOption = Annotated[
    SortOrder,
    typer.Option(
        "--order",
        case_sensitive=False,
        help="asc: oldest, A-Z first. desc: newest, Z-A first.",
    ),
]
AfterOption = Annotated[
    datetime | None,
    typer.Option(
        "--after",
        formats=[DATE_FORMAT],
        metavar="YYYY-MM-DD",
        help="Only messages received on this day or later.",
        show_default="no start",
    ),
]
BeforeOption = Annotated[
    datetime | None,
    typer.Option(
        "--before",
        formats=[DATE_FORMAT],
        metavar="YYYY-MM-DD",
        help="Only messages received before this day (the day itself is out).",
        show_default="no end",
    ),
]
LimitOption = Annotated[
    int | None,
    typer.Option(
        "--limit",
        "-n",
        min=1,
        help="Show at most this many messages (the first ones in the sort order).",
        show_default="no limit",
    ),
]


OutputOption = Annotated[
    Output,
    typer.Option(
        "--output",
        case_sensitive=False,
        help="summary: date, subject, sender and place of each message. "
        + "uid: only the UIDs, one per line, to pipe into another command.",
    ),
]


def date_range(
    after: datetime | None, before: datetime | None
) -> tuple[date | None, date | None]:
    """The days of ``--after`` and ``--before``; refuses a range with no days."""
    start = after.date() if after is not None else None
    end = before.date() if before is not None else None
    if start is not None and end is not None and start >= end:
        raise InvalidInput(
            f"Empty date range: {start.isoformat()} is not before {end.isoformat()}"
        )
    return start, end
