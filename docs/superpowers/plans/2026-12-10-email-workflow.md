# Email Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `umail email workflow` (one action per unread message) and make "no" at the send confirmation save a draft on the server.

**Architecture:** The workflow is a new command over the existing services. The reply, forward and read steps move into `email/*_flow.py` modules, and `compose_and_send` returns an `Outcome` the loop reads. New IMAP primitives are limited to APPEND, removing `\Seen`, and finding a folder by its special-use flag.

**Tech Stack:** Python 3.14, Typer, Rich, imaplib, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-email-workflow-design.md`

## Global Constraints

- Work on branch `rel0.2.0`. Do not push or merge.
- Layers: commands → services → DTOs → views. `tests/test_architecture.py` must pass.
- Tests assert information, never layout (`content()` from `tests/helpers.py`).
- `poetry run poe check` passes at the end of every task (lines ≥95%, branches ≥92%).
- Every command prints the mailbox line first (`show_mailbox`).
- Text from messages and folder names is printed literally, never as Rich markup.
- Commit messages end with:
  `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01FabrDK6qywakUe2FNR1PiB`

## Review Focus

1. A subject or sender containing `[bold]…[/]`: shown literally in the header (Task 4).
2. A move fails and marking unread fails too: both are reported, the loop goes on (Task 4).
3. Typing `entrada` for the folder `Entrada ções`: it matches (Task 5).
4. `0`, `9` or `abc` at the numbered folder pick: asked again, nothing moved (Task 5).
5. Replying to a message whose sender cannot be parsed: an error and the menu, not a traceback (Task 6).

## Test setup shared by Tasks 4–6

`tests/email/workflow/test_command.py` drives the real CLI with `tests/golden/harness.py` (`World`, `run_scenario`), choosing actions through `stdin`. A helper `run(monkeypatch, tmp_path, world, stdin, *args)` calls `run_scenario(..., ["email", "workflow", *args], stdin=stdin)`. `world.log` records the order of `mark_seen`, `move`, `fetch` and so on. The default `world()` of these tests has three unread messages (103, 102, 101) and the folders `INBOX`, `Sent` (`\Sent`), `Trash` (`\Trash`), `Spam` (`\Junk`), `Drafts` (`\Drafts`), `All Mail` (`\All`), `Work`, `Work/Clients`, `Entrada ções`.

---

### Task 1: Saving a draft on the server

**Files:**
- Modify: `src/umail/imap/messages.py`, `src/umail/compose/message.py`, `src/umail/services/outbox.py`
- Modify: `tests/golden/harness.py` (fake `append_message`)
- Test: `tests/imap/test_messages.py`, `tests/compose/test_message.py`, `tests/services/test_outbox.py`

**Interfaces:**
- Produces:
  - `messages.find_special_folder(conn: IMAP4, flag: str) -> str | None`: server name of the first folder with `flag` (case-insensitive).
  - `messages.append_message(conn: IMAP4, folder: str, data: bytes, flags: str) -> None`: raises `ImapError` unless the server answers OK.
  - `build_message(draft, sender, *, keep_bcc: bool = False) -> EmailMessage`
  - `OutboxService.save_to_drafts(draft: Draft) -> str`: appends with `(\Draft \Seen)`, returns the folder shown with `/`; `NotFound` if there is no `\Drafts` folder.

- [ ] **Step 1: Write the failing tests**
  - `test_find_special_folder_ignores_case` (`\DRAFTS` matches `\Drafts`) and `..._returns_none_without_one`.
  - `test_append_quotes_the_folder_and_passes_the_flags`; `test_append_refused_raises` (`NO` → `ImapError` naming the folder).
  - `test_keep_bcc_adds_the_header`: `build_message(draft, sender, keep_bcc=True)["Bcc"] == "x@y.com"`; without it `["Bcc"] is None`.
  - `test_save_to_drafts_appends_the_built_message`: parsed bytes have the subject, `Bcc`, `In-Reply-To` and the attachment; flags are `(\Draft \Seen)`; returns `"Drafts"`.
  - `test_save_to_drafts_without_a_drafts_folder`: raises `NotFound`, nothing appended.
- [ ] **Step 2: Run** `poetry run pytest tests/imap/test_messages.py tests/compose/test_message.py tests/services/test_outbox.py` — expected: the new tests fail with `AttributeError`/`TypeError`.
- [ ] **Step 3: Implement** the four signatures. `append_message` uses `conn.append(quote_mailbox(folder), flags, None, data)`. Add `append_message` to the harness: logs `--- appended to <folder> <flags> ---` plus subject, To, Bcc; `World.append_error: ImapError | None`.
- [ ] **Step 4: Run** `poetry run poe check` — expected: pass.
- [ ] **Step 5: Commit** `feat: save a message to the server's Drafts folder`

### Task 2: "No" saves a draft

**Files:**
- Modify: `src/umail/email/compose_flow.py`, `src/umail/views/compose.py`, `README.markdown`
- Test: `tests/email/test_compose_flow.py`, `tests/email/{new,reply,forward}/test_command.py`, `tests/golden/`

**Interfaces:**
- Consumes: `OutboxService.save_to_drafts`.
- Produces:
  - `class Outcome(StrEnum): SENT, SAVED, ABANDONED` in `compose_flow`.
  - `compose_and_send(services, initial, on_sent=None) -> Outcome`
  - `views.compose.show_saved_to_drafts(folder: str)` prints `Saved to <folder>. Not sent.` (replaces `show_not_sent`).

- [ ] **Step 1: Write the failing tests**
  - Answer `n` → `Outcome.SAVED`, one draft appended, nothing sent, `on_sent` not called.
  - Answer `y` → `SENT`; unchanged note or empty body → `ABANDONED`, nothing appended.
  - Saving raises `NotFound` or `ServerError` → raises `MailboxError` whose message holds the reason and the local file path; the file holds the edited note.
  - Command tests: replace every `Message not sent.` assertion with `Not sent.` plus the appended draft; for `reply`, no `mark_answered`.
- [ ] **Step 2: Run** the four test files — expected: FAIL.
- [ ] **Step 3: Implement.** On "no": `save_to_drafts`; on `MailboxError` call `infra.drafts.save_draft(text)` and re-raise as the same class with the path added (same forwarded-attachments note as the send failure).
- [ ] **Step 4: Update golden files** with `UMAIL_UPDATE_GOLDEN=1 poetry run pytest tests/golden`, then read `git diff tests/golden/expected` — expected: only scenarios answering `n` differ.
- [ ] **Step 5: README:** in the sending sections, say that "no" saves to Drafts (with Bcc kept), how to discard instead, and that umail cannot reopen a draft.
- [ ] **Step 6: Run** `poetry run poe check`, then **commit** `feat: answering no at the send confirmation saves a draft`

### Task 3: Shared read, reply and forward flows

Pure refactor; behaviour does not change.

**Files:**
- Create: `src/umail/email/read_flow.py`, `reply_flow.py`, `forward_flow.py`
- Modify: `src/umail/email/{read,reply,forward}/command.py`, `tests/test_architecture.py`

**Interfaces:**
- Produces:
  - `read_flow.Format` (moved), `read_flow.open_message(raw: bytes, uid: int, folder: str, output_format: Format) -> None`: renders and opens read-only; raises `InvalidInput` (cannot render) or `MailboxError` (editor), message texts without the "not marked as read" tail, which `read` adds.
  - `reply_flow.send_reply(services, folder: str, uid: int, initial: Draft) -> Outcome` (marks answered when sent, warns if that fails)
  - `forward_flow.send_forward(services, preparation: ForwardPreparation, **options) -> Outcome`, options being those of `with_options`.

- [ ] **Step 1: Run** `poetry run pytest tests/email tests/golden` — expected: all pass (the baseline).
- [ ] **Step 2: Move the code**; add the three modules to the paths in `test_commands_do_not_speak_imap_or_smtp`.
- [ ] **Step 3: Run** `poetry run poe check` — expected: pass, with no golden file changed.
- [ ] **Step 4: Commit** `refactor: share the read, reply and forward steps`

### Task 4: The workflow loop with skip, quit, delete and spam

**Files:**
- Create: `src/umail/email/workflow/__init__.py`, `command.py`, `actions.py`, `src/umail/views/workflow.py`
- Modify: `src/umail/email/command.py`, `src/umail/prompts.py`, `src/umail/services/messages.py`, `src/umail/imap/messages.py`, `tests/golden/harness.py` (fake `mark_unseen`), `tests/golden/test_mailbox_line.py`, `tests/test_architecture.py`
- Test: `tests/email/workflow/test_command.py`, `tests/services/test_messages.py`, `tests/imap/test_messages.py`

**Interfaces:**
- Consumes: `read_flow.open_message`.
- Produces:
  - `messages.mark_unseen(conn, folder: str, uid: int) -> None` (`-FLAGS.SILENT (\Seen)`)
  - `MessageService.mark_unread(folder: str, uid: int) -> None`
  - `MessageService.special_folder(flag: str, label: str) -> str`: path with `/`; `NotFound("No folder is marked as <label> on this server")`.
  - `prompts.ask(question: str) -> str | None`: stripped line; `None` on EOF or Ctrl-C.
  - `actions.Session(services, folder: str)` (frozen), `actions.move_to(session, uid: int, destination: str) -> bool`: mark read, move, on `MailboxError` mark unread and re-raise.
  - An action is `(Session, MessageSummary) -> bool`, true meaning "advance".

- [ ] **Step 1: Write the failing tests** (in the workflow test file unless said)
  - `test_skip_every_message_leaves_all_unread`: stdin `s\ns\ns\n` → three `viewed` entries in order 103, 102, 101; no `mark_seen`; ends `No more unread messages.`
  - `test_quit_stops_and_leaves_unread`: `q\n` → one fetch, ends `Stopped.`
  - `test_end_of_input_is_quit`: empty stdin → exit 0, `Stopped.`
  - `test_limit_counts_skipped`: `--limit 2`, `s\ns\n` → two viewed, `Limit reached.`
  - `test_no_unread_messages`: empty `found` → `No unread messages in INBOX.`, no editor.
  - `test_lists_unread_once_without_locations`: log has one `search INBOX unread` and no `locate`.
  - `test_unknown_key_shows_the_menu_again`: `x\nq\n` → menu text appears twice.
  - `test_delete_marks_read_then_moves_to_trash`: `d\nq\n` → `mark_seen INBOX 103` before `move [103] -> …`; no question asked.
  - `test_spam_moves_to_junk`: `p\nq\n`.
  - `test_no_junk_folder`: folders without `\Junk`, `p\nq\n` → the `NotFound` text, no `mark_seen`, same message's menu again.
  - `test_delete_inside_trash_is_refused`: `--folder Trash`, `d\nq\n` → `already in`, no `move`.
  - `test_failed_move_marks_unread_again`: move raises → `Error:`, then `mark_unseen INBOX 103`, menu again.
  - `test_failed_move_and_failed_unmark` → both errors shown, menu again, exit 0.
  - `test_header_shows_markup_literally`: output contains `[bold]Old[/]`, position `3/3` and `UID 101`.
  - `test_message_gone_is_passed_over`: fetch of 103 raises `NotFoundError` → says so, goes to 102.
  - `test_editor_failure_ends_the_run`: exit 1, no `mark_seen`.
  - `test_unrenderable_message_opens_raw`: `markdown.render` raises → warning, `viewed 103.eml`, menu shown.
  - Services: `special_folder` returns `/` paths for a `.`-delimited server.
  - Add `email workflow` to the commands in `test_mailbox_line.py`.
- [ ] **Step 2: Run** `poetry run pytest tests/email/workflow` — expected: FAIL, `No such command 'workflow'`.
- [ ] **Step 3: Implement.** `workflow(ctx, folder="INBOX" (--folder/-f), limit: int | None (--limit/-n, min=1))`, `@handled`. Snapshot with `messages.list(folder, Status.UNREAD, limit, with_locations=False)`. Header: `[3/10] UID 482 · Alice · Quarterly report`, shown before opening and again above the menu. Menu line: `(r)eply  (f)orward  (m)ove  s(p)am  (d)elete  (s)kip  (q)uit`, prompt `>`, choice case-insensitive. A `MailboxError` from an action is shown with `boundary.show_error` and the menu repeats. Closing line: `No more unread messages.`, `Limit reached.` (limit given and that many listed) or `Stopped.` In this task `r`, `f`, `m` are not yet dispatched, so they redisplay the menu.
- [ ] **Step 4: Run** `poetry run poe check` — expected: pass.
- [ ] **Step 5: Commit** `feat: email workflow with delete, spam, skip and quit`

### Task 5: Move

**Files:**
- Modify: `src/umail/services/folders.py`, `src/umail/email/workflow/actions.py`, `src/umail/views/workflow.py`
- Test: `tests/services/test_folders.py`, `tests/email/workflow/test_command.py`

**Interfaces:**
- Consumes: `actions.move_to`, `prompts.ask`.
- Produces:
  - `FolderService.move_targets(source: str) -> tuple[str, ...]`: `/` paths, sorted, without the source, `\Noselect`, `\NonExistent` and `\All` folders.
  - `folders.match_folders(typed: str, folders: Sequence[str]) -> tuple[str, ...]`: case-insensitive substring; a case-insensitive exact path returns only itself.

- [ ] **Step 1: Write the failing tests**
  - `match_folders("work", ("Work", "Work/Clients")) == ("Work",)`; `("wor", …)` returns both; `("zzz", …) == ()`; `("ENTRADA", ("Entrada ções",))` matches.
  - `move_targets("INBOX")` excludes `INBOX`, `All Mail`, a `\Noselect` folder.
  - One match: `m\nclients\nq\n` → `find_folder Work/Clients`, `mark_seen` before `move`, destination printed, next message.
  - Several: `m\nwor\n2\nq\n` → numbered list, moves to the second.
  - Bad pick: `m\nwor\n0\n9\nabc\n1\nq\n` → one `move`.
  - No match, then `?`, then empty line: `m\nzzz\n?\n\nq\n` → says none, lists all targets, menu again, no `move`.
  - End of input at `Move to:` → `Stopped.`, no `move`.
- [ ] **Step 2: Run** the two files — expected: FAIL.
- [ ] **Step 3: Implement.** `Move to:` loop as in the spec; an empty line at the numbered pick also returns to the menu.
- [ ] **Step 4: Run** `poetry run poe check` — expected: pass.
- [ ] **Step 5: Commit** `feat: move from the email workflow`

### Task 6: Reply and forward, and the documentation

**Files:**
- Modify: `src/umail/services/outbox.py`, `src/umail/email/workflow/actions.py`, `README.markdown`
- Test: `tests/services/test_outbox.py`, `tests/email/workflow/test_command.py`

**Interfaces:**
- Consumes: `reply_flow.send_reply`, `forward_flow.send_forward`, `Outcome`.
- Produces: `OutboxService.prepare_replies(folder: str, uid: int) -> tuple[Draft, Draft]`: (sender only, all), one fetch, quoted.

- [ ] **Step 1: Write the failing tests** (edits come from `World.edits`)
  - Reply to a message with other recipients asks `Reply to (s)ender or (a)ll?`; Enter → `To` sender only; `a` → Cc included.
  - Reply to a message from one sender to you only: no question.
  - Reply sent → `mark_answered`, next message. Saved (`n`) → draft appended, `mark_seen`, no `mark_answered`, next message.
  - Reply abandoned (unchanged note) → no `mark_seen`, menu again.
  - Forward sent → `mark_seen`, attachments in the sent message; abandoned → menu again.
  - Send failure → error with the local file path, no `mark_seen`, menu again.
  - `mark_answered` fails after a send → warning, next message.
  - Unparseable sender → `Error:` and menu (needs `build_reply` inside `translated()`; also assert it for `prepare_reply`).
- [ ] **Step 2: Run** the two files — expected: FAIL.
- [ ] **Step 3: Implement.** Ask only if the two drafts' recipients differ. `SENT` → mark read (forward; reply already did) and advance; `SAVED` → mark read and advance; `ABANDONED` → menu. A failed `mark_read` after send or save shows the error and still advances.
- [ ] **Step 4: README:** an `email workflow` section with the menu, what each key does, read status, and `--limit`.
- [ ] **Step 5: Run** `poetry run poe check` — expected: pass.
- [ ] **Step 6: Commit** `feat: reply and forward from the email workflow`
