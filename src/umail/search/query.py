"""The search term of ``umail email search``: parsing it and matching messages.

A term is ``[field:]value``. The value is a case-insensitive substring, unless it
contains ``*`` or ``?`` (wildcards) or is written between slashes (a regular
expression). Without a field, any field may match. All three are looked for
anywhere in the text, they are not anchored (use ``^`` and ``$`` in a regex).
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class QueryError(Exception):
    """The search term cannot be understood."""


class Field(StrEnum):
    FROM = "from"
    TO = "to"
    CC = "cc"
    SUBJECT = "subject"
    BODY = "body"
    ATTACHMENT = "attachment"


_ALIASES = {"attachments": Field.ATTACHMENT}
_FIELD_PREFIX = re.compile(r"^([A-Za-z]+):(.*)$", re.DOTALL)
_FLAGS = re.IGNORECASE | re.MULTILINE


@dataclass(frozen=True)
class Query:
    """A parsed search term."""

    text: str
    """The term as it was typed (trimmed)."""
    field: Field | None
    """The only field to look at, or ``None`` for all of them."""
    value: str
    """What is looked for, without the ``field:`` prefix."""
    pattern: re.Pattern[str]

    @property
    def needs_message(self) -> bool:
        """Whether the whole message is needed (not just its headers)."""
        return self.field in (None, Field.BODY, Field.ATTACHMENT)


@dataclass(frozen=True)
class Haystack:
    """The text of a message that a term is looked for in."""

    sender: str
    to: str
    cc: str
    subject: str
    body: str
    attachments: tuple[str, ...]
    """File names and MIME types, each one a separate value."""


def parse_query(text: str) -> Query:
    """Parse a search term; raises :class:`QueryError` if it is unusable."""
    term = text.strip()
    if not term:
        raise QueryError("The search term is empty")
    field: Field | None = None
    value = term
    found = _FIELD_PREFIX.match(term)
    if found is not None:
        name = found[1].casefold()
        known = _ALIASES.get(name) or next((f for f in Field if f.value == name), None)
        if known is not None:
            field, value = known, found[2].strip()
            if not value:
                raise QueryError(f"Nothing to look for after '{found[1]}:'")
    return Query(term, field, value, _compile(value))


def _compile(value: str) -> re.Pattern[str]:
    try:
        if len(value) >= 2 and value.startswith("/") and value.endswith("/"):
            body = value[1:-1]
            if not body:
                raise QueryError("The regular expression between slashes is empty")
            return re.compile(body, _FLAGS)
        if "*" in value or "?" in value:
            return re.compile(_wildcards(value), _FLAGS)
        return re.compile(re.escape(value), _FLAGS)
    except re.error as e:
        raise QueryError(f"Invalid regular expression {value}: {e}") from e


def _wildcards(value: str) -> str:
    """``*`` is any text and ``?`` one character; everything else is literal."""
    translate = {"*": ".*", "?": "."}
    return "".join(translate.get(ch) or re.escape(ch) for ch in value)


def matches(query: Query, haystack: Haystack) -> bool:
    """Whether ``haystack`` satisfies ``query``."""
    candidates = _candidates(query.field, haystack)
    return any(query.pattern.search(text) for text in candidates)


def _candidates(field: Field | None, h: Haystack) -> tuple[str, ...]:
    match field:
        case Field.FROM:
            return (h.sender,)
        case Field.TO:
            return (h.to,)
        case Field.CC:
            return (h.cc,)
        case Field.SUBJECT:
            return (h.subject,)
        case Field.BODY:
            return (h.body,)
        case Field.ATTACHMENT:
            return h.attachments
        case None:
            return (h.sender, h.to, h.cc, h.subject, h.body, *h.attachments)
