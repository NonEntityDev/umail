"""Writing an address the way it is shown and parsed again."""

import re

_NEEDS_QUOTES = re.compile(r'[,;:<>()@\[\]\\".]')


def format_address(name: str, address: str) -> str:
    """``Name <address>``, quoting the name when it has special characters.

    A name such as ``Ludwig, Patricia`` is written ``"Ludwig, Patricia"`` so
    that it is not read back as two addresses.
    """
    name = " ".join(name.split())
    if not name:
        return address
    if _NEEDS_QUOTES.search(name):
        name = '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"{name} <{address}>"
