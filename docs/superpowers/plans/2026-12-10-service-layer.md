# Service Layer and Views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split every command into command (validate + orchestrate) / service (mailbox logic, DTOs out) / view (presentation) with byte-identical output.

**Architecture:** A golden-output suite is written first against the existing lower-layer seam (`imap.client`, `imap.messages`, `smtp.client`, `infra.editor`), so it stays valid before and after. Foundation (errors, boundary, credentials, connections, DTOs) comes next, then the `folder` group as pilot, then the remaining commands, one slice per task.

**Tech Stack:** Python 3.14, Typer, rich, existing `imap/`, `smtp/`, `compose/`, `render/` modules.

**Spec:** `docs/superpowers/specs/2026-12-10-service-layer-design.md`

## Global Constraints

- **Output is unchanged:** same text, same stream (stdout/stderr), same exit codes for every command. Any difference is a bug. `tests/golden/` enforces it and must pass, unmodified, after every task.
- `poetry run poe check` (ruff, mypy strict, basedpyright, bandit, pytest) passes at the end of every task; ruff line length 88; no implicit string concatenation (use `+`); unused params prefixed `_`; no `Any` (cast to `object`); quote type args of `Message[str, str]` in `cast`.
- Services never import `typer`, `rich`, `imaplib`, `smtplib` and never print or prompt. Views never decide and never call services. Commands never import `imaplib`/`smtplib`.
- Services call lower layers through **module attributes** (`client.connect(...)`, `messages.search_messages(...)`, `smtp_client.send(...)`, `editor.edit_in_editor(...)`), never `from x import fn`, so tests that patch those modules keep working.
- DTOs are `@dataclass(frozen=True)` with `tuple` collections.
- `password_command` runs at most once per service container per command.
- Configuration is loaded lazily on first use (so `config init` and `--help` never read it) and after argument validation, as today.
- Tests mirror packages under `tests/`; new packages get an empty `__init__.py`. Never open the real `~/.umail.yaml`.
- Commit only when the user asks; message ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01FabrDK6qywakUe2FNR1PiB`.

## Review Focus

- stdout vs stderr placement of each line (warnings, `Error:`, "Aborted") is preserved: golden files record both streams separately.
- Exit codes: 0 cancel/decline-on-new, 1 for errors and declined `delete`, 2 for usage; unchanged.
- A config or password failure still surfaces only after argument validation, and `config init`/`--help` never load the config.
- `password_command` is executed once per command even when a command opens several connections (`read`, `reply`, `delete`).
- No IMAP connection is open while the editor is open (`read`, `new`, `forward`, `reply`).
- Partial failure (`folder delete --recursive`) prints the "Deleted folder" lines already done, then the error with "Already deleted: ..." in that order.
- `reply` flagging failure after a successful send stays a warning with exit 0.
- Rich markup in user-controlled text (folder names, subjects, attachment names) is still printed literally.

---

### Task 1: Golden output suite

**Files:**
- Create: `tests/golden/__init__.py`, `tests/golden/harness.py`, `tests/golden/test_cli_output.py`, `tests/golden/expected/<scenario>.txt`

**Interfaces:**
- Produces: `run_scenario(name, args, *, stdin="", setup=None) -> str` in `harness.py` — runs `umail` through `CliRunner` with the `VALID` test config, patching only the lower-layer seam (`umail.imap.client.connect`, functions of `umail.imap.client`/`umail.imap.messages` used by commands, `umail.smtp.client.send`, `umail.infra.editor.open_in_editor`/`edit_in_editor`), and returns the canonical text `exit: N\n--- stdout ---\n<stdout>--- stderr ---\n<stderr>` with `str(tmp_path)` replaced by `<TMP>`. `assert_golden(name, text)` compares with `expected/<name>.txt`; with env `UMAIL_UPDATE_GOLDEN=1` it (re)writes the file instead.

- [ ] **Step 1:** Write the harness (shared fake connection object, fixed dates, deterministic data) and one scenario per row below as parametrized tests named `test_<command>_<case>`; run once with `UMAIL_UPDATE_GOLDEN=1` against the **current** code to create the expected files, then run without it: PASS. Review each generated file by eye for plausibility.
  Scenarios: `config init` (created; exists; `--force`); `folder list` (some, none); `folder create` (nested, exists, server refusal); `folder delete` (confirmed, declined, default answer, force, recursive listing, refused INBOX, refused with subfolders, partial failure); `email search` (unread, `--status all`, none, with attachments, `--limit`); `email delete` (trash confirmed, declined, hard, force, several uids, missing uid); `email move` (one, several, missing destination, same folder); `email read` (frontmatter, raw, `--keep-unread`, editor failure); `email new` (sent, declined, invalid address retry, unchanged cancel, placeholder sender, send failure with saved draft); `email forward` (inline with attachment, `--as-attachment`); `email reply` (plain, `--all`, flag failure warning); `attachment list` (some, none); `attachment save` (saved, duplicate names, exists, unknown name); errors (missing config file, bad password command, IMAP connect failure).
- [ ] **Step 2:** Run `poetry run pytest tests/golden -q` twice (random order) — PASS both times (determinism check: no timestamps, tmp paths or ids in the files).
- [ ] **Step 3:** `poetry run poe check`; commit when asked: `test: add golden output suite`.

### Task 2: Errors and error boundary

**Files:**
- Create: `src/umail/errors.py`, `src/umail/boundary.py`, `src/umail/services/__init__.py`, `src/umail/services/translate.py`
- Modify: `src/umail/imap/client.py` (add `FolderNotFound`, `FolderExists`, `Refusal` subclasses of `ImapError`, raised where today's `ImapError` is raised for those cases: `find_folder`, `create_folder`, `plan_folder_deletion`)
- Test: `tests/test_errors.py`, `tests/services/__init__.py`, `tests/services/test_translate.py`, `tests/test_boundary.py`

**Interfaces:**
- Produces: in `errors.py`: `MailboxError(Exception)` and subclasses `InvalidInput`, `NotFound`, `AlreadyExists`, `Refused`, `ConfigurationError`, `ServerError`, `SendFailed`, and `PartialFailure(message: str, done: tuple[str, ...])` (has `.done`; `str()` is the message).
- `translate.translate(error: Exception) -> MailboxError`: `FolderNotFound`→`NotFound`, `FolderExists`→`AlreadyExists`, `Refusal`→`Refused`, other `ImapError`→`ServerError`, `SendError`→`SendFailed`, `ConfigError`→`ConfigurationError`, `DraftError`→`InvalidInput`; message text preserved verbatim. `translated()` is a context manager applying it.
- `boundary.handled(func: Callable[P, None]) -> Callable[P, None]`: keeps the signature (`functools.wraps`), catches `MailboxError`, prints `[bold red]Error:[/] <escaped message>` to `err` and raises `typer.Exit(1)` exactly like `context.fail`; lets `typer.Exit` pass through.

- [ ] **Step 1:** Tests: each mapping in `translate`; message preserved; `handled` prints the same line and exit code as `fail("x")` (compare both); markup in the message is escaped; `typer.Exit(0)` passes through; wrapped function keeps its Typer-visible signature (invoke a tiny Typer app through `CliRunner`).
- [ ] **Step 2:** Run — FAIL (modules missing).
- [ ] **Step 3:** Implement the above; add the three `ImapError` subclasses and raise them at the existing raise sites (messages unchanged); existing imap tests must stay green.
- [ ] **Step 4:** `poetry run pytest tests/test_errors.py tests/test_boundary.py tests/services tests/imap tests/golden -q` — PASS; then `poetry run poe check`.
- [ ] **Step 5:** Commit when asked: `refactor: add domain errors and the error boundary`.

### Task 3: Credentials, connections, service container, prompts, file writer

**Files:**
- Create: `src/umail/models.py` (empty module with docstring for now), `src/umail/services/credentials.py`, `src/umail/services/connection.py`, `src/umail/services/container.py`, `src/umail/prompts.py`, `src/umail/infra/files.py`
- Modify: `src/umail/context.py` (add `AppContext.services() -> Services`), `src/umail/smtp/client.py` (`send(server, message, recipients, password: str | None = None)`; resolves the password itself only when `None`)
- Test: `tests/services/test_credentials.py`, `tests/services/test_connection.py`, `tests/services/test_container.py`, `tests/test_prompts.py`, `tests/infra/test_files.py`, `tests/smtp/test_client.py` (new case)

**Interfaces:**
- Produces:
  - `Credentials(config_path: Path)`: `config() -> Config` (loaded once, `ConfigurationError` on `ConfigError`), `imap_password() -> str`, `smtp_password() -> str` (each runs its `password_command` once, cached).
  - `Connections(credentials)`: `open() -> ContextManager[imaplib.IMAP4]` — connects via `client.connect`, always `logout()`s, translates errors with `translated()`.
  - `Services` (frozen dataclass) with attributes `folders`, `messages`, `attachments`, `outbox` (added by later tasks; this task defines the container with the credentials/connections and a `build_services(config_path: Path) -> Services` function in `umail.services.container`, which `AppContext.services()` calls through the module attribute so tests can monkeypatch `umail.context.build_services`).
  - `prompts.confirm(question: str, *, default: bool = False) -> bool` wrapping `rich.prompt.Confirm.ask(question, console=out, default=default)`.
  - `infra.files.write_private(path: Path, data: bytes, *, overwrite: bool) -> None`: today's `attachment save` `_write` semantics (mode 0600, `O_NOFOLLOW`, `O_EXCL` unless overwrite) raising `FileExistsError`/`OSError` untouched (the command translates).

- [ ] **Step 1:** Tests: `Credentials` runs the command once for repeated calls and loads config once; lazy (constructing runs nothing); config error → `ConfigurationError`; `Connections.open` logs out on success and on exception, translates `ImapError`; `build_services` constructs nothing that reads config; `confirm` default no, `y` → True; `write_private` existing-file, force, symlink, mode 0600 cases (moved from the attachment save tests); `smtp.send` with a given password does not run the command.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Implement. `models.py` stays a stub until Task 4.
- [ ] **Step 4:** `poetry run poe check` (golden suite included) — PASS.
- [ ] **Step 5:** Commit when asked: `refactor: add credentials, connections and the service container`.

### Task 4: Folder slice (pilot)

**Files:**
- Create: `src/umail/services/folders.py`, `src/umail/views/__init__.py`, `src/umail/views/folders.py`
- Modify: `src/umail/models.py`, `src/umail/services/container.py`, `src/umail/folder/list_folders/command.py`, `src/umail/folder/create_folder/command.py`, `src/umail/folder/delete_folder/command.py`
- Test: `tests/services/test_folders.py`, `tests/views/__init__.py`, `tests/views/test_folders.py`, existing `tests/folder/**/test_command.py` rewritten to fake services

**Interfaces:**
- Produces in `models.py`: `FolderInfo(name: str, delimiter: str | None, flags: tuple[str, ...])`, `FolderToDelete(name: str, shown: str, messages: int)`, `FolderDeletionPlan(folders: tuple[FolderToDelete, ...])` with properties `total_messages: int`.
- `FolderService(connections)`: `list() -> tuple[FolderInfo, ...]` (sorted as today: casefolded name, then name); `create(path: str) -> tuple[str, ...]`; `plan_deletion(path: str, *, recursive: bool) -> FolderDeletionPlan`; `delete(plan: FolderDeletionPlan) -> tuple[FolderToDelete, ...]` raising `PartialFailure(message, done)` with the exact message text used today (`<cause>. Already deleted: a, b` / `<cause>. Nothing was deleted`) and `done` = the shown names deleted so far.
- Views (`views/folders.py`): `show_folders(folders)`, `show_created(names)`, `show_deletion_plan(plan)`, `deletion_question(plan) -> str`, `show_deleted(folders)`, each producing today's exact output (the table, flags styling, the red permanent-deletion warning, `The folder is empty.` lines, `Deleted folder X (N message(s))`). Each has a pure `render_*` counterpart returning the `rich` renderable.
- Commands: `@handled`-wrapped; orchestrate as in the spec's "Command shape"; `delete` raises `typer.Exit(1)` after `err.print("Aborted. Nothing was changed.")` when declined; on `PartialFailure` call `show_deleted` for `e.done` entries before re-raising.

- [ ] **Step 1:** Write service tests with fake connections (reuse the fakes from `tests/imap/test_create_folder.py`/`test_delete_folder.py`; move or share them via `tests/imap/fakes.py`) asserting DTOs, sort order, exception types and `PartialFailure.done`; view tests rendering DTOs and asserting the exact strings; rewrite the three command tests to inject a fake `Services` (monkeypatch `umail.context.build_services`) asserting calls and exit codes.
- [ ] **Step 2:** Run those — FAIL.
- [ ] **Step 3:** Implement service, views, commands; delete the folder code paths that moved (command-level `imap_session` use, `SPECIAL_USE_FLAGS` styling stays in the view).
- [ ] **Step 4:** `poetry run pytest tests/golden tests/folder tests/services tests/views -q` then `poetry run poe check` — PASS, golden files untouched (`git status tests/golden` clean).
- [ ] **Step 5:** Commit when asked: `refactor: move the folder commands to a service and views`. **Review point: stop and show the user the folder slice before Task 5.**

### Task 5: Message slice (search, delete, move)

**Files:**
- Create: `src/umail/services/messages.py`, `src/umail/views/messages.py`
- Modify: `src/umail/models.py`, `src/umail/services/container.py`, `src/umail/email/search/command.py`, `src/umail/email/delete/command.py`, `src/umail/email/move/command.py`
- Test: `tests/services/test_messages.py`, `tests/views/test_messages.py`, the three `tests/email/{search,delete,move}/test_command.py` rewritten

**Interfaces:**
- `models.py`: `MessageSummary(uid, received, subject, sender, unread, attachments: tuple[tuple[str, int], ...])`; `MessageDeletionPlan(folder: str, messages: tuple[MessageSummary, ...], destination: str | None)` (`destination is None` means permanent); `MoveResult(folder, destination, uids: tuple[int, ...])`.
- `MessageService(connections)`: `search(folder: str, status: Status, limit: int | None) -> tuple[MessageSummary, ...]`; `plan_deletion(folder, uids: Sequence[int], *, hard: bool) -> MessageDeletionPlan` (finds Trash, refuses when already in Trash, raises `NotFound` for missing UIDs); `delete(plan) -> None`; `move(folder, uids, destination_path) -> MoveResult` (resolves destination with `client.find_folder`, checks UIDs and same-folder before moving).
- Views: `show_messages(messages)`, `show_no_messages()`, `format_message(message) -> Text` (moved here from `search/command.py`; `email delete` and `email search` both use it), `show_deletion_plan_messages(plan)`, `deletion_question(plan)`, `show_deletion_result(plan)`, `show_moved(result)`.
- `Status` stays in `imap/messages.py` and is re-exported by the service module for the commands.

- [ ] **Step 1:** Tests as in Task 4 (service with fake connections incl. the existing `FakeConn` from `tests/imap/test_messages.py`; views assert the existing strings; commands use fake services).
- [ ] **Step 2:** Run — FAIL. **Step 3:** Implement. **Step 4:** `poetry run pytest tests/golden tests/email/search tests/email/delete tests/email/move tests/services tests/views -q`, then `poetry run poe check` — PASS, golden untouched. **Step 5:** Commit when asked: `refactor: move search, delete and move to a service and views`.

### Task 6: Attachments and read

**Files:**
- Create: `src/umail/services/attachments.py`, `src/umail/views/attachments.py`
- Modify: `src/umail/models.py`, `src/umail/services/container.py`, `src/umail/services/messages.py` (add `fetch`, `mark_read`), `src/umail/attachment/list_attachments/command.py`, `src/umail/attachment/save_attachment/command.py`, `src/umail/email/read/command.py`
- Test: `tests/services/test_attachments.py`, `tests/views/test_attachments.py`, the three command tests rewritten

**Interfaces:**
- `models.py`: `AttachmentInfo(number: int, name: str, mime_type: str, size: int | None)`, `AttachmentContent(info: AttachmentInfo, data: bytes)`, `RawMessage(folder: str, uid: int, data: bytes)`.
- `AttachmentService`: `list(folder, uid) -> tuple[AttachmentInfo, ...]`; `fetch(folder, uid, name: str, index: int | None) -> AttachmentContent` containing today's name/index/duplicate rules and errors (`NotFound`, `InvalidInput`).
- `MessageService.fetch(folder, uid) -> RawMessage` (BODY.PEEK); `mark_read(folder, uid) -> None`.
- Commands: `attachment save` computes the destination (directory vs file, safe name, unusable-name error) as a pure function `resolve_destination(target: Path, name: str) -> Path` in the command package and calls `infra.files.write_private`, translating `FileExistsError`/`OSError` to the same messages; `email read` renders with `render.markdown`, opens the editor with **no connection open**, then `mark_read` (separate connection, same credentials).
- Views: `show_attachments(attachments)`, `show_saved(info, path)`, `show_no_attachments(uid)`.

- [ ] **Step 1:** Tests (service rules from the existing attachment-save tests, DTO assertions; read tests assert `fetch` happens before the editor and `mark_read` after, with no open connection during the editor via a fake `Connections` counter). **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** golden + `poetry run poe check` PASS. **Step 5:** Commit when asked: `refactor: move attachments and read to services and views`.

### Task 7: Outbox and compose commands (new, forward, reply)

**Files:**
- Create: `src/umail/services/outbox.py`, `src/umail/views/compose.py`, `src/umail/email/compose_flow.py`
- Modify: `src/umail/models.py`, `src/umail/compose/draft.py` (`Draft` collections to tuples), `src/umail/compose/*.py` as needed for tuples, `src/umail/services/container.py`, `src/umail/email/new/command.py`, `src/umail/email/forward/command.py`, `src/umail/email/reply/command.py`
- Test: `tests/services/test_outbox.py`, `tests/views/test_compose.py`, `tests/email/compose_flow/test_flow.py`, the three command tests rewritten, `tests/compose/*` updated for tuples

**Interfaces:**
- `models.py`: `Identity(name: str, email: str)`, `SendReceipt(recipients: tuple[str, ...])`, `ForwardPreparation(draft: Draft, skipped: tuple[str, ...])`.
- `OutboxService`: `identity() -> Identity` (raises `Refused` with today's placeholder-sender message when `smtp.email == "you@example.com"`); `prepare_forward(folder, uid, *, as_attachment: bool, keep_attachments: bool) -> ForwardPreparation`; `prepare_reply(folder, uid, *, reply_all: bool, quote: bool) -> Draft`; `send(draft: Draft) -> SendReceipt` (builds the message, runs `smtp_client.send` with the cached SMTP password; `SendFailed` on error); `mark_answered(folder, uid)`.
- `compose_flow.compose_and_send(services: Services, initial: Draft, on_sent: Callable[[], None] | None = None) -> None` — the editor loop (`editor.edit_in_editor`), summary view, `prompts.confirm`, saved draft after `SendFailed`, `on_sent`. `with_options` stays here. `reply`'s `on_sent` catches `MailboxError` from `mark_answered` and prints the existing warning (stderr, exit 0).
- Views: `show_send_summary(identity, draft, attachments)`, `show_sent(receipt)`, `show_skipped_attachments(names)`, `show_marked_answered(uid)`, `show_answer_warning(uid)`.

- [ ] **Step 1:** Tests: service (prepare/send/identity placeholder refusal; SMTP password resolved once), flow (retry banner, cancel cases, decline, send failure saves draft with mode 0600, `on_sent`), commands with fake services. **Step 2:** FAIL. **Step 3:** Implement; `Draft` tuples in a first commit-sized sub-step, golden green before moving on. **Step 4:** golden + `poetry run poe check` PASS. **Step 5:** Commit when asked: `refactor: move compose commands to services, views and a shared flow`.

### Task 8: Cleanup and documentation

**Files:**
- Modify: `src/umail/context.py` (remove `imap_session` and `fail` if unused; `load_config` only if still used by `config init`), any leftover `fail(` or `imap_session` users, `README.markdown` (Development section)
- Test: remove tests of deleted helpers; add `tests/test_architecture.py`

**Interfaces:**
- `tests/test_architecture.py`: parses imports with `ast` and asserts the layering rules: nothing under `services/` or `views/` imports `typer`; nothing under `services/` imports `rich`; nothing under `views/` imports `umail.services`; no `command.py` imports `imaplib`, `smtplib` or `umail.imap`/`umail.smtp` directly; `fail(` is not called outside `boundary.py`.

- [ ] **Step 1:** Write `test_architecture.py`; run — expect FAIL only for genuine leftovers. **Step 2:** Remove the leftovers it reports. **Step 3:** README Development section: the three layers, where each kind of code goes, how to add a command (service method + DTO + view + command + tests), and how to regenerate golden files (`UMAIL_UPDATE_GOLDEN=1`, and that a diff there means the output changed). **Step 4:** `poetry run poe check` PASS; golden untouched. **Step 5:** Commit when asked: `refactor: enforce the layering and document it`.
