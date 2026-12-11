"""The box around a listing, in the manner of ``--help``."""

from rich.console import RenderableType
from rich.panel import Panel
from rich.text import Text

COUNT_STYLE = "bright_black"


def listing_panel(
    listing: RenderableType, title: str, count: str | None = None
) -> Panel:
    """``listing`` across the terminal, with any ``count`` in the bottom border."""
    return Panel(
        listing,
        title=title,
        title_align="left",
        subtitle=None if count is None else Text(count, style=COUNT_STYLE),
        subtitle_align="right",
        border_style="dim",
    )
