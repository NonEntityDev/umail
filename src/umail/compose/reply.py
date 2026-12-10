"""Turning a received message into the draft of a reply."""

import re
from collections.abc import Sequence
from email.utils import parseaddr

from umail.compose.draft import Draft, split_addresses
from umail.render import markdown

_REPLY_PREFIX = re.compile(r"^\s*re\s*:", re.IGNORECASE)


def reply_subject(subject: str) -> str:
    """``Re: subject``, without stacking prefixes on a reply."""
    subject = subject.strip()
    if _REPLY_PREFIX.match(subject):
        return subject
    return f"Re: {subject}".strip()


def build_reply(
    raw: bytes, *, reply_all: bool, quote: bool, own: Sequence[str]
) -> Draft:
    """The draft that answers ``raw``.

    ``own`` are the user's own addresses, which are never added as recipients.
    The original is quoted below the cursor unless ``quote`` is false.
    """
    original = markdown.read_message(raw)
    mine = {address.casefold() for address in own}

    sender = split_addresses([original.sender])
    from_me = any(_bare(a) in mine for a in sender)
    if from_me:  # answering something I sent: write to the people I sent it to
        to = _without(split_addresses(original.to), mine)
        cc_candidates = split_addresses(original.cc)
    else:
        to = split_addresses(original.reply_to) or sender
        cc_candidates = [
            *split_addresses(original.to),
            *split_addresses(original.cc),
        ]
    cc = _without(cc_candidates, mine, *(_bare(a) for a in to)) if reply_all else []

    in_reply_to = original.message_id
    references = f"{original.references} {in_reply_to}".strip() if in_reply_to else ""
    return Draft(
        to=tuple(to),
        cc=tuple(cc),
        bcc=(),
        subject=reply_subject(original.subject),
        attach=(),
        body=_quote(original) if quote else "",
        in_reply_to=in_reply_to,
        references=references,
    )


def _bare(address: str) -> str:
    return parseaddr(address)[1].casefold()


def _without(addresses: Sequence[str], *excluded: set[str] | str) -> list[str]:
    """``addresses`` minus the excluded bare addresses, each address once."""
    skip: set[str] = set()
    for item in excluded:
        skip.update(item if isinstance(item, set) else {item})
    result: list[str] = []
    for address in addresses:
        key = _bare(address)
        if key in skip:
            continue
        skip.add(key)
        result.append(address)
    return result


def _quote(original: markdown.ReadMessage) -> str:
    who = original.sender or "the sender"
    when = f"On {original.date:%Y-%m-%d %H:%M}, " if original.date else ""
    lines = [f"{when}{who} wrote:"]
    if original.body.strip():
        lines.append("")
        lines.extend(original.body.splitlines())
    return "\n" + "".join(f"> {line}\n" if line else ">\n" for line in lines)
