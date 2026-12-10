"""The editable draft of a new email: its template and its parser."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from email.utils import getaddresses
from pathlib import Path
from typing import cast, final, override

import yaml

from umail.render.addresses import format_address

_KEYS = ("to", "cc", "bcc", "subject", "attach")
_BANNER = re.compile(r"\A<!-- ERROR:[^\n]*-->\n")
_FRONTMATTER = re.compile(r"\A---\n(.*?\n)?---[ \t]*(?:\n|\Z)(.*)\Z", re.DOTALL)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@final
class _Dumper(yaml.SafeDumper):
    @override
    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        return super().increase_indent(flow, False)  # indent list items


class DraftError(Exception):
    """The draft is invalid; the message is one line the user can act on."""


@dataclass(frozen=True)
class MemoryAttachment:
    """An attachment that is not a file on disk, e.g. one of a forwarded message."""

    name: str
    mime_type: str
    content: bytes = field(repr=False)


@dataclass(frozen=True)
class Draft:
    to: tuple[str, ...]
    cc: tuple[str, ...]
    bcc: tuple[str, ...]
    subject: str
    attach: tuple[Path, ...]
    body: str
    forwarded: tuple[MemoryAttachment, ...] = ()
    """Attachments of a forwarded message; not part of the editable note."""
    in_reply_to: str = ""
    """``Message-ID`` of the message being answered; not part of the note."""
    references: str = ""
    """``References`` header of the reply; not part of the note."""


def split_addresses(values: Sequence[str]) -> list[str]:
    """Split, validate and normalize addresses (``Name <addr>`` or ``addr``).

    Each value may hold several addresses separated by commas; commas inside
    quoted display names do not split.
    """
    result: list[str] = []
    for value in values:
        if _CONTROL.search(value):
            raise DraftError(f"Invalid address: {_one_line(value)}")
        if not value.strip():
            continue
        found = getaddresses([value])
        if found == [("", "")]:  # unparseable: getaddresses drops it silently
            raise DraftError(f"Invalid address: {_one_line(value)}")
        for name, address in found:
            if not name and not address:
                continue
            if not _valid_address(address):
                shown = f"{name} <{address}>" if name else address
                raise DraftError(f"Invalid address: {shown}")
            result.append(format_address(name, address))
    return result


def _valid_address(address: str) -> bool:
    local, _, domain = address.partition("@")
    return (
        bool(local and domain)
        and "@" not in domain
        and not any(c.isspace() for c in address)
    )


def render_template(draft: Draft, error: str | None = None) -> str:
    """The text shown in the editor: frontmatter, then the Markdown body."""
    properties: dict[str, object] = {
        "to": list(draft.to),
        "cc": list(draft.cc),
        "bcc": list(draft.bcc),
        "subject": draft.subject,
        "attach": [str(p) for p in draft.attach],
    }
    head = yaml.dump(  # pyright: ignore[reportUnknownMemberType]
        properties, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1_000_000
    )
    text = f"---\n{head}---\n\n{draft.body}"
    return add_error_banner(text, error) if error else text


def add_error_banner(text: str, error: str) -> str:
    """Put a one-line error comment at the top, replacing an earlier one."""
    return f"<!-- ERROR: {_one_line(error)} -->\n" + _BANNER.sub("", text, count=1)


def parse(text: str) -> Draft:
    """Read the edited text back into a :class:`Draft`; raises DraftError."""
    text = _BANNER.sub("", text.replace("\r\n", "\n"), count=1)
    match = _FRONTMATTER.match(text)
    if match is None:
        raise DraftError("The message must start with a frontmatter block (---)")
    try:
        loaded = cast(object, yaml.safe_load(match.group(1) or ""))
    except yaml.YAMLError as e:
        raise DraftError(f"Invalid frontmatter: {_one_line(str(e))}") from e
    if loaded is None:
        loaded = {}
    if not isinstance(loaded, dict):
        raise DraftError("Invalid frontmatter: expected properties like to: ...")
    properties = cast(dict[object, object], loaded)
    for key in properties:
        if key not in _KEYS:
            raise DraftError(f"Unknown property: {key}")

    to = split_addresses(_strings(properties, "to"))
    if not to:
        raise DraftError("Add at least one address under to")
    body = match.group(2).strip()
    return Draft(
        to=tuple(to),
        cc=tuple(split_addresses(_strings(properties, "cc"))),
        bcc=tuple(split_addresses(_strings(properties, "bcc"))),
        subject=_subject(properties.get("subject")),
        attach=tuple(check_attachment(a) for a in _strings(properties, "attach")),
        body=body + "\n" if body else "",
    )


def _strings(properties: dict[object, object], key: str) -> list[str]:
    value = properties.get(key)
    if value is None:
        return []
    items = cast(list[object], value) if isinstance(value, list) else [value]
    result: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise DraftError(f"{key} must be text or a list of text")
        result.append(item)
    return result


def _subject(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str | int | float):
        raise DraftError("subject must be text")
    text = str(value)
    if "\n" in text or "\r" in text:
        raise DraftError("subject must be a single line")
    return " ".join(text.split())


def check_attachment(value: str) -> Path:
    """The file at ``value``; raises DraftError if it cannot be attached."""
    path = Path(value.strip()).expanduser()
    if not path.exists():
        raise DraftError(f"Attachment not found: {value}")
    if not path.is_file():
        raise DraftError(f"Attachment is not a file: {value}")
    try:
        with path.open("rb"):
            pass
    except OSError as e:
        raise DraftError(f"Cannot read attachment {value}: {e.strerror}") from e
    return path


def _one_line(text: str) -> str:
    return " ".join(text.split())
