# Email Unsubscribe Command Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `umail email unsubscribe UID` shows the message's unsubscribe link as a clickable link.

**Architecture:** A pure function in `render/unsubscribe.py` turns a raw message into a DTO. The command fetches with the existing `services.messages.fetch` (which uses `BODY.PEEK`), calls it, and hands the DTO to a new view.

**Tech Stack:** Python 3.14, `email` (`policy.default`), BeautifulSoup, rich, typer, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-email-unsubscribe-design.md`

## Global Constraints

- Command: `email unsubscribe UID`, `--folder`/`-f` default `INBOX`, `uid` minimum 1.
- Only `http`, `https` (with a host) and `mailto` (with an address); no whitespace or control characters.
- Nothing is opened, fetched or sent; the message is not marked as read.
- Nothing found exits 0.
- Layers as in `tests/test_architecture.py`; `@handled` on the command.
- Output tests use `tests.helpers.content`. `poetry run poe check` passes at the end.

## Review Focus

1. Terminal escape characters in a link, subject or sender never reach the terminal. (Task 1)
2. Several links in one footer: the unsubscribe one wins, not the neighbour. (Task 1)
3. `javascript:`, `data:`, relative and `#` links are never shown. (Task 1)
4. Unknown charset or empty message gives "nothing found", not a traceback. (Task 1)
5. A very long tracking address is printed whole, on one line. (Task 2)

---

### Task 1: Find the links

**Files:**
- Create: `src/umail/render/unsubscribe.py`
- Modify: `src/umail/models.py` (DTO)
- Modify: `src/umail/render/markdown.py` (rename `_content` to `part_text`)
- Modify: `src/umail/render/html_text.py` (rename `_is_hidden` to `is_hidden`)
- Test: `tests/render/test_unsubscribe.py`

**Interfaces:**
- Produces, in `umail.models`:

```python
class LinkSource(StrEnum):
    HEADER = "header"
    BODY = "body"

@dataclass(frozen=True)
class UnsubscribeInfo:
    uid: int
    sender: str
    subject: str
    links: tuple[str, ...] = ()
    source: LinkSource | None = None  # None exactly when links is empty
```

- Produces: `find_unsubscribe(raw: bytes, *, uid: int) -> UnsubscribeInfo` in `umail.render.unsubscribe`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from umail.models import LinkSource
from umail.render.unsubscribe import find_unsubscribe


def message(*headers: str, body: str = "hello", kind: str = "html") -> bytes:
    head = ["Subject: Sale", "From: Shop <deals@shop.example>", *headers]
    head.append(f"Content-Type: text/{kind}; charset=utf-8")
    return "\r\n".join([*head, "", body]).encode()


def links(raw: bytes) -> tuple[str, ...]:
    return find_unsubscribe(raw, uid=1).links


def test_the_header_gives_every_web_and_mailto_link() -> None:
    raw = message(
        "List-Unsubscribe: <mailto:u@x.com?subject=a>,\r\n <https://x.com/u/\r\n 1>",
        body='<a href="https://body.example/unsubscribe">Unsubscribe</a>',
    )
    info = find_unsubscribe(raw, uid=1)
    assert info.links == ("mailto:u@x.com?subject=a", "https://x.com/u/1")
    assert info.source is LinkSource.HEADER
    assert (info.uid, info.sender, info.subject) == (1, "deals@shop.example", "Sale")


def test_a_second_header_counts_when_the_first_is_empty() -> None:
    raw = message("List-Unsubscribe:", "List-Unsubscribe: <https://x.com/u>")
    assert links(raw) == ("https://x.com/u",)


@pytest.mark.parametrize(
    "body",
    [
        '<a href="https://x.com/z">Unsubscribe</a>',
        '<a href="https://x.com/z">Opt-out</a>',
        '<a href="https://x.com/z">Descadastrar</a>',
        '<a href="https://x.com/z">Cancelar subscrição</a>',
        '<a href="https://x.com/z">Cancelar inscrição</a>',
        '<a href="https://x.com/z"><img alt="unsubscribe"></a>',
        '<p>To unsubscribe, <a href="https://x.com/z">click here</a>.</p>',
        '<p>Click <a href="https://x.com/z">here</a> to unsubscribe.</p>',
        '<p>To unsubscribe, <span><a href="https://x.com/z">click</a></span>.</p>',
    ],
)
def test_html_wording_finds_the_link(body: str) -> None:
    info = find_unsubscribe(message(body=body), uid=1)
    assert info.links == ("https://x.com/z",)
    assert info.source is LinkSource.BODY


@pytest.mark.parametrize(
    "body",
    [
        '<a href="https://x.com/z">Unsubscribe</a> | '
        '<a href="https://x.com/privacy">Privacy</a>',
        '<p>To unsubscribe <a href="https://x.com/z">click here</a>. '
        'Read our <a href="https://x.com/privacy">privacy policy</a>.</p>',
        '<a href="https://x.com/z">Unsubscribe</a>'
        '<a href="https://x.com/unsubscribe-faq">Help</a>',
    ],
)
def test_the_unsubscribe_link_beats_its_neighbours(body: str) -> None:
    assert links(message(body=body)) == ("https://x.com/z",)


def test_the_address_alone_is_a_last_resort() -> None:
    body = '<a href="https://x.com/optout?id=1">Preferences</a>'
    assert links(message(body=body)) == ("https://x.com/optout?id=1",)


def test_a_hidden_link_is_ignored() -> None:
    body = '<div style="display:none"><a href="https://x.com/z">Unsubscribe</a></div>'
    assert links(message(body=body)) == ()


@pytest.mark.parametrize(
    "body",
    [
        "To unsubscribe visit https://x.com/z.",
        "Unsubscribe:\r\n<https://x.com/z>\r\n",
        "Unsubscribe: https://x.com/z\r\nPrivacy: https://x.com/privacy",
    ],
)
def test_plain_text_wording_finds_the_address(body: str) -> None:
    assert links(message(body=body, kind="plain")) == ("https://x.com/z",)


@pytest.mark.parametrize(
    "href",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "/unsubscribe",
        "#unsubscribe",
        "https://",
        "mailto:",
        "https://x.com/\x1b]8;;u",
        "https://x.com/a b",
    ],
)
def test_unusable_addresses_are_not_shown(href: str) -> None:
    header = href.replace(" ", "\x01")  # real spaces are folding, and removed
    raw = message(
        f"List-Unsubscribe: <{header}>", body=f'<a href="{href}">Unsubscribe</a>'
    )
    info = find_unsubscribe(raw, uid=1)
    assert info.links == () and info.source is None


def test_control_characters_are_removed_from_sender_and_subject() -> None:
    raw = b'Subject: a\x1b[31mb\r\nFrom: "x\x07y" <>\r\n\r\n'
    info = find_unsubscribe(raw, uid=1)
    assert info.subject == "a[31mb"
    assert "\x07" not in info.sender


@pytest.mark.parametrize(
    "raw",
    [b"", b"Content-Type: text/html; charset=nope\r\n\r\n<a href='x'>\xff</a>"],
)
def test_a_broken_message_has_no_links(raw: bytes) -> None:
    assert links(raw) == ()
```

- [ ] **Step 2: Run to verify they fail**

Run: `poetry run pytest tests/render/test_unsubscribe.py`
Expected: FAIL (no module `umail.render.unsubscribe`)

- [ ] **Step 3: Implement**

Parse with `BytesParser(policy=policy.default)`.

- Header: every `<...>` of every `msg.get_all("List-Unsubscribe", [])`, whitespace removed, usable ones only, duplicates dropped, order kept.
- Usable: no character that is whitespace or has a Unicode category starting `C`; `urlsplit` scheme `http`/`https` with a netloc, or `mailto` with a path. A `ValueError` from `urlsplit` means unusable.
- Body, only without header links: the HTML part (`get_body(("html",))`) first, then the plain part. Text with `part_text`.
- Wording (`re.IGNORECASE`): `unsubscri|opt[\s_-]?out|descadastr|(cancelar|anular|remover)\b.{0,30}?(subscri|inscri|assinatura)|n[ãa]o (quer|quero|deseja|desejo) (mais )?receber`. For the address itself: `unsubscri|opt[_-]?out|descadastr`.
- HTML scores, skipping an `<a>` that is hidden or inside a hidden element: **3** wording in its text, `title`, `aria-label` or image `alt`; **2** wording in its sentence; **1** wording in the address. Highest score wins, the later one on a tie.
- The sentence of a link: the sibling text before it, back to the nearest other link and cut after the last `.!?|•`, plus the sibling text after it, up to the nearest other link and cut at the first of those. When the link is the only content of its parent and that parent is inline (`span`, `b`, `strong`, `i`, `em`, `u`, `font`), start from the parent instead.
- Plain scores per URL (`https?://` or `mailto:` up to whitespace or `<>"`, trailing `.,;:)]` stripped): **3** wording on its line; **2** wording on the previous non-blank line, if that line has no URL; **1** wording in the address. Same tie rule.
- `sender`: the address of `From`, else the display name. `subject` and `sender`: whitespace collapsed, then category `C` characters removed.

- [ ] **Step 4: Run to verify they pass**

Run: `poetry run pytest tests/render`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/umail tests/render/test_unsubscribe.py
git commit -m "Find the unsubscribe links of a message"
```

### Task 2: The command, its view and the README

**Files:**
- Create: `src/umail/views/unsubscribe.py`, `src/umail/email/unsubscribe/__init__.py`, `src/umail/email/unsubscribe/command.py`
- Modify: `src/umail/email/command.py` (register), `README.markdown`
- Test: `tests/views/test_unsubscribe.py`, `tests/golden/test_cli_output.py`, `tests/golden/expected/`

**Interfaces:**
- Consumes: `find_unsubscribe`, `UnsubscribeInfo`, `LinkSource`.
- Produces: `render_unsubscribe(info: UnsubscribeInfo) -> Text` and `show_unsubscribe(info) -> None` in `umail.views.unsubscribe`.

- [ ] **Step 1: Write the failing tests**

`tests/views/test_unsubscribe.py`:

```python
from rich.style import Style

from tests.helpers import content
from umail.models import LinkSource, UnsubscribeInfo
from umail.views import unsubscribe as view

LONG = "https://x.com/u?token=" + "a" * 300


def info(*links: str, source: LinkSource | None) -> UnsubscribeInfo:
    return UnsubscribeInfo(7, "a@x.com", "[b]S[/]", links, source)


def test_header_links_are_listed_whole_and_clickable() -> None:
    text = view.render_unsubscribe(
        info(LONG, "mailto:u@x.com", source=LinkSource.HEADER)
    )
    assert content(text.plain) == [
        "From: a@x.com",
        "Subject: [b]S[/]",
        "Unsubscribe links (from the List-Unsubscribe header):",
        LONG,
        "mailto:u@x.com",
    ]
    clickable = [
        s.style.link for s in text.spans if isinstance(s.style, Style) and s.style.link
    ]
    assert clickable == [LONG, "mailto:u@x.com"]


def test_a_body_link_is_labelled_as_a_guess() -> None:
    text = view.render_unsubscribe(info("https://x.com/u", source=LinkSource.BODY))
    assert "Unsubscribe link (a guess, found in the message body):" in text.plain


def test_nothing_found_says_so() -> None:
    text = view.render_unsubscribe(info(source=None))
    assert content(text.plain)[-1] == "No unsubscribe link found in message 7."
```

In `tests/golden/test_cli_output.py`, add a setup that sets `world.raw` to `make_raw()` prefixed with `b"List-Unsubscribe: <https://x.com/u>\r\n"`, and two scenarios next to `email read`: `unsubscribe_header` (`("email", "unsubscribe", "103", "--folder", "Work")`, that setup) and `unsubscribe_none` (`("email", "unsubscribe", "103")`).

- [ ] **Step 2: Run to verify they fail**

Run: `poetry run pytest tests/views/test_unsubscribe.py tests/golden`
Expected: FAIL (no view; missing golden files)

- [ ] **Step 3: Implement**

- View: heading `Unsubscribe link` or `links`; each link on its own line, indented two spaces, as a `Text` with `Style(link=url)`. Build `Text` objects, never markup strings.
- Command, following `email/read/command.py`: `show_mailbox`, `services.messages.fetch(folder, uid).data`, `find_unsubscribe` (any exception becomes `InvalidInput(f"Could not read message {uid} ({e})")`), `show_unsubscribe`. Docstring says nothing is opened or sent and the message stays unread.

- [ ] **Step 4: Create and review the golden files**

Run: `UMAIL_UPDATE_GOLDEN=1 poetry run pytest tests/golden && git status --short tests/golden`
Expected: only the two new files; their lower layers show `fetch Work 103` / `fetch INBOX 103` and no `mark_seen`.

- [ ] **Step 5: README**

Add the command to "Commands at a glance", and a subsection "Find the unsubscribe link" at the end of section 6: usage, header first then body guess, English and Portuguese, nothing opened or sent, and a `mailto:` link opens the system's default mail app.

- [ ] **Step 6: Full check**

Run: `poetry run poe check`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add src/umail tests README.markdown
git commit -m "Add email unsubscribe to show a message's unsubscribe link"
```
