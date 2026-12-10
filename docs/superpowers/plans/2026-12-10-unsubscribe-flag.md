# Unsubscribe Flag Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show a `U` in a new, centered `Flags` column for messages with a `List-Unsubscribe` header.

**Architecture:** The header joins the summary fetch in `imap/messages.py`, which `list`, `search` and `delete` all go through. A boolean travels `Message` → `MessageSummary` → `render_messages`.

**Tech Stack:** Python 3.14, `imaplib`, `email` (`policy.default`), rich, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-unsubscribe-flag-design.md`

## Global Constraints

- Column header `Flags`, right after `UID`, `justify="center"`; flag text `U`.
- No extra IMAP requests, no body downloads, `BODY.PEEK` only.
- `--output uid` is unchanged. HTML is not inspected.
- Tests of output assert on text through `tests.helpers.content`, not layout (README, "Golden output tests").
- All commands run from the worktree root. `poetry run poe check` passes at the end.

## Review Focus

1. Header name in another case (`list-unsubscribe:`) still flags. (Task 1)
2. Header folded onto a continuation line still flags. (Task 1)
3. Empty or blank header does not flag. (Task 1)
4. Garbage or raw non-ASCII bytes in the value flag and do not break the listing. (Task 1)
5. `List-Unsubscribe-Post` or `List-Id` alone does not flag. (Task 1)

---

### Task 1: Detect the header and carry it to the summary

**Files:**
- Modify: `src/umail/imap/messages.py` (`_SUMMARY_ITEMS`, `Message`, `_parse_fetch`)
- Modify: `src/umail/models.py` (`MessageSummary`)
- Modify: `src/umail/services/messages.py` (`_summaries`)
- Test: `tests/imap/test_messages.py`, `tests/services/test_messages.py`

**Interfaces:**
- Produces: `has_unsubscribe_header(raw: bytes) -> bool` in `umail.imap.messages`.
- Produces: `Message.unsubscribable: bool = False` and `MessageSummary.unsubscribable: bool = False`, each the **last** field, so positional constructions keep working.

- [ ] **Step 1: Write the failing tests**

In `tests/imap/test_messages.py` (import `has_unsubscribe_header`):

```python
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"List-Unsubscribe: <https://x.com/u>\r\n\r\n", True),
        (b"list-unsubscribe: <mailto:u@x.com>\r\n\r\n", True),
        (b"List-Unsubscribe:\r\n <https://x.com/u>\r\n\r\n", True),
        (b"List-Unsubscribe: =?bad?q?\xff\xfe <<\r\n\r\n", True),
        (b"List-Unsubscribe:\r\n\r\n", False),
        (b"List-Unsubscribe:   \r\n\r\n", False),
        (b"List-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n\r\n", False),
        (b"List-Id: <dev.x.com>\r\n\r\n", False),
        (b"\r\n", False),
    ],
)
def test_has_unsubscribe_header(raw: bytes, expected: bool) -> None:
    assert has_unsubscribe_header(raw) is expected
```

Also add a test, built like the file's other `search_messages` tests (`FakeConn` with `entry(...)`), with two messages, one whose headers include `List-Unsubscribe: <https://x.com/u>`. Assert `{m.uid: m.unsubscribable for m in found} == {1: True, 2: False}` and that the FETCH recorded in `conn.calls` asks for `BODY.PEEK[HEADER.FIELDS (SUBJECT FROM LIST-UNSUBSCRIBE)]`.

In `tests/services/test_messages.py`: give `KNOWN[1]` `unsubscribable=True`, pass `m.unsubscribable` as the last argument in `summary()`. The existing listing tests then cover the copy.

- [ ] **Step 2: Run to verify they fail**

Run: `poetry run pytest tests/imap/test_messages.py tests/services/test_messages.py`
Expected: FAIL (cannot import `has_unsubscribe_header`; unexpected `unsubscribable`)

- [ ] **Step 3: Implement**

- Add `LIST-UNSUBSCRIBE` to the header fields in `_SUMMARY_ITEMS`.
- `has_unsubscribe_header`: parse with `BytesParser(policy=policy.default)`, `headersonly=True`; true if `str(msg["List-Unsubscribe"] or "").strip()` is not empty. Leave `parse_header` as it is.
- Set the field in `_parse_fetch` and copy it in `_summaries`.

- [ ] **Step 4: Run to verify they pass**

Run: `poetry run pytest tests/imap/test_messages.py tests/services/test_messages.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/umail tests/imap/test_messages.py tests/services/test_messages.py
git commit -m "Note which messages have a List-Unsubscribe header"
```

### Task 2: The Flags column, expected outputs and README

**Files:**
- Modify: `src/umail/views/messages.py` (`render_messages`)
- Modify: `tests/golden/harness.py` (message 102 in `World.found`), `tests/golden/expected/*.txt`
- Modify: `README.markdown` (section 4: sample table, parts table, colours; section 5 if it shows the table)
- Test: `tests/views/test_messages.py`, `tests/email/list_emails/test_command.py`

**Interfaces:**
- Consumes: `MessageSummary.unsubscribable`.

- [ ] **Step 1: Write the failing tests**

In `tests/views/test_messages.py`:

```python
def test_the_flags_column_follows_the_uid_and_is_centered() -> None:
    flagged = MessageSummary(9, WHEN, "S", "a@x.com", True, unsubscribable=True)

    table = view.render_messages([flagged, ONE])

    assert [c.header for c in table.columns] == ["UID", "Flags", "Message"]
    assert table.columns[1].justify == "center"
    assert [str(cell) for cell in table.columns[1].cells] == ["U", ""]
```

Change the expected `"UID Message"` line to `"UID Flags Message"` here and in `tests/email/list_emails/test_command.py`.

- [ ] **Step 2: Run to verify they fail**

Run: `poetry run pytest tests/views/test_messages.py tests/email/list_emails/test_command.py`
Expected: FAIL (two columns instead of three)

- [ ] **Step 3: Implement**

Add `rich.table.Column("Flags", justify="center")` between the other two columns. The cell is `Text("U")` or `Text("")`, with the same style as the UID cell.

- [ ] **Step 4: Run to verify they pass**

Run: `poetry run pytest tests/views/test_messages.py tests/email/list_emails/test_command.py`
Expected: PASS

- [ ] **Step 5: Update the golden outputs**

Add `unsubscribable=True` to message 102 in `tests/golden/harness.py`.

Run: `UMAIL_UPDATE_GOLDEN=1 poetry run pytest tests/golden && git diff --stat tests/golden/expected && git diff tests/golden/expected`
Expected: the only changes are `UID Message` → `UID Flags Message` and `102 Dec, ...` → `102 U Dec, ...`. No `--output uid` file changes.

- [ ] **Step 6: README**

Add `Flags` to the sample table and a row to the parts table: `Flags` — `U`: the message has a `List-Unsubscribe` header, so the sender offers a way to unsubscribe; mailing lists and notifications have it too. The HTML body is not checked.

- [ ] **Step 7: Full check**

Run: `poetry run poe check`
Expected: lint, mypy, basedpyright, bandit and tests pass; coverage above the thresholds.

- [ ] **Step 8: Commit**

```bash
git add src/umail/views/messages.py tests README.markdown
git commit -m "Flag messages that can be unsubscribed from in the message table"
```
