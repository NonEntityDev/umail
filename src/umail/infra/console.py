"""Shared consoles for everything the user is meant to read.

Results go to ``out`` (stdout) and errors/warnings to ``err`` (stderr).
Diagnostics belong in :mod:`logging`, not here. Message text that is not
meant to carry rich markup (paths, server replies) must go through
:func:`rich.markup.escape`.
"""

from rich.console import Console

out = Console(highlight=False, soft_wrap=True)
err = Console(stderr=True, highlight=False, soft_wrap=True)
