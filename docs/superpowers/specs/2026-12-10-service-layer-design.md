# Service layer and views: design

## Intent
Commands currently validate arguments, run the mailbox logic, format the result
and print it, all in one function (17 `command.py` files, each importing `rich`).
Separate the three concerns so each can change and be tested alone:

- **Commands** validate arguments and orchestrate: they call services in the
  required order, show results through views and ask for confirmations.
- **Services** implement the mailbox actions (search, delete, create folder,
  send, ...) at the highest abstraction the IMAP/SMTP libraries allow, and return
  immutable DTOs. Nothing from `imaplib`, `smtplib` or `rich` crosses their API.
- **Views** are functions that only present DTOs.

The refactor is behaviour-preserving. A later, separate step will refine how the
output looks; this one makes that step cheap (and makes `--json`/`--plain`
possible without touching commands or services).

## Goals
- Commands contain no protocol code and no layout code; services contain no
  printing and no prompting; views contain no decisions.
- Command tests use fake services; service tests use fake connections; view tests
  use DTOs. No test patches `imaplib` to test a command or parses terminal text
  to test a service.
- **Output is unchanged**: the same text on the same stream (stdout/stderr), the
  same exit codes, command by command. The current command tests are the
  characterization suite: their output assertions must survive the move.
- One error path: services raise domain exceptions; one boundary turns them into
  the `Error: ...` line and exit code 1.

## Non-goals
Changing the look of any output, new options or commands, `--json` (enabled, not
built), abstract `MailStore`/`Mailer` interfaces (one implementation each; add
them if a second backend ever exists), async, caching of messages.

## Anti-goals
Output that differs by a character; a god-class `MailboxService`; services that
prompt, print or call `typer`; DTOs that can be mutated; `fail()` called from
inside services or views; the password command run more than once per command.

## Approaches
1. **Services + DTOs + views, migrated slice by slice (chosen).** Matches the
   layering above; each step ends green and shippable.
2. Only extract views, keep logic in commands. Smaller, but leaves protocol code
   and `fail()` in commands, so command tests still patch IMAP. Rejected.
3. Big-bang rewrite of all commands. Same end state as 1 with no safe
   intermediate points and one enormous diff. Rejected.

## Architecture

```
src/umail/
  cli.py, context.py        # AppContext now exposes the services
  models.py                 # frozen DTOs (tuples, not lists)
  errors.py                 # MailboxError hierarchy
  services/                 # folders.py, messages.py, attachments.py, outbox.py
  views/                    # folders.py, messages.py, attachments.py, compose.py
  <command packages>/       # unchanged layout: command.py per command
  imap/, smtp/, compose/, render/, config/, infra/   # existing lower layers
```

Services use the existing `imap/`, `smtp/`, `compose/` and `render/` modules; those
keep their current responsibility (protocol details, pure building/parsing). The
services are what commands (and only commands) import.

### DTOs (`models.py`)
Frozen dataclasses; every collection is a `tuple`. Examples (names are the
builder's to finish; behaviour is fixed by the services below):
`FolderInfo(name, delimiter, flags)`, `MessageSummary(uid, received, subject,
sender, unread, attachments)`, `FolderToDelete`, `FolderDeletionPlan(folders)`,
`MessageDeletionPlan(folder, messages, destination | None)`, `AttachmentInfo(
number, name, mime_type, size)`, `AttachmentContent(info, data)`, `RawMessage(uid,
folder, data)`, `Identity(name, email)`, `SendReceipt(recipients)`. `Draft`
(compose) moves to tuples as well.

### Errors (`errors.py`)
`MailboxError` base with: `InvalidInput`, `NotFound`, `AlreadyExists`, `Refused`
(a rule such as "INBOX cannot be deleted"), `ConfigurationError`, `ServerError`,
`SendFailed`, and `PartialFailure(done, cause)` for multi-step actions. Services
translate `ImapError`, `SendError`, `ConfigError` into these. A single boundary
in `cli.py` (a wrapper used by every command) prints `Error: <message>` to stderr
and exits 1, exactly as `fail()` does today. `fail()` stops being used by
services and views.

### Services
Constructed once per command by `AppContext` (lazily), sharing one **credentials
provider** that runs `password_command` at most once per service per command and
caches it in memory for the command's lifetime. Each method opens a short-lived
connection and closes it (so `read`/`reply` still do not hold a connection while
the editor is open). Services never print, prompt or import `typer`/`rich`.

- **FolderService:** `list() -> tuple[FolderInfo, ...]`; `create(path) ->
  tuple[str, ...]` (names created, parents first); `plan_deletion(path,
  recursive) -> FolderDeletionPlan`; `delete(plan) -> tuple[FolderToDelete, ...]`
  (raises `PartialFailure` carrying those already deleted).
- **MessageService:** `search(folder, status, limit) -> tuple[MessageSummary,
  ...]`; `get(folder, uids)`; `plan_deletion(folder, uids, hard)`; `delete(plan)`;
  `move(folder, uids, destination) -> ...`; `fetch(folder, uid) -> RawMessage`;
  `mark_read(folder, uid)`; `mark_answered(folder, uid)`.
- **AttachmentService:** `list(folder, uid) -> tuple[AttachmentInfo, ...]`;
  `fetch(folder, uid, name, index) -> AttachmentContent` (all name/index rules and
  errors). Writing the file is not mailbox logic: it moves to
  `infra/files.py: write_private(path, data, overwrite)` called by the command.
- **OutboxService:** `identity() -> Identity`; `prepare_forward(folder, uid, ...)`,
  `prepare_reply(folder, uid, ...)` returning a draft (and skipped attachments);
  `send(draft) -> SendReceipt` (builds the message, applies the
  placeholder-sender refusal, sends).

Orchestration that stays in commands: the edit-until-valid editor loop, the
confirmation, the saved draft after a failed send, and calling `mark_answered`
after a reply. The loop is shared by `new`, `forward` and `reply` as a function in
the command layer (today's `compose_and_send`), now calling `OutboxService` and
views instead of the IMAP/SMTP modules.

### Views
Plain functions, one per DTO type or composite (`show_folders(folders)`,
`show_messages(messages)`, `show_deletion_plan(plan)`, `show_attachments(...)`,
`show_send_summary(identity, draft)`, ...). They take DTOs, write through the
existing `out`/`err` consoles and decide nothing. Each is split into a pure
function that builds the `rich` renderable and a thin one that prints it, so it
can be tested by rendering. The code that today builds output moves into them
verbatim.

### Prompts
Confirmations go through one `confirm(question) -> bool` function (a thin wrapper
of `rich.prompt.Confirm.ask`, default no) in the command layer so tests can answer
it without a terminal.

### Command shape
```python
def delete_folder(ctx, path, recursive, force):
    folders = services(ctx).folders
    plan = folders.plan_deletion(path, recursive=recursive)   # may raise Refused
    views.show_deletion_plan(plan)
    if not force and not confirm(views.deletion_question(plan)):
        raise Aborted()                                        # "Aborted..." exit 1
    try:
        done = folders.delete(plan)
    except PartialFailure as e:
        views.show_deleted(e.done); raise
    views.show_deleted(done)
```

## Migration (each step ends with `poetry run poe check` green and unchanged output)
1. **Foundation:** `models.py`, `errors.py`, the error boundary, the credentials
   provider, `AppContext.services`, `confirm`, `infra/files.py`. No command
   changes yet.
2. **Pilot: `folder` group** (list, create, delete). Proves plan/confirm/execute
   and the partial-failure path. Review point before continuing.
3. **`email search`, `delete`, `move`** with the shared message view (removes the
   `delete` -> `search` import).
4. **`attachment list`/`save`, `email read`.**
5. **`email new`, `forward`, `reply`** (OutboxService, shared compose flow).
6. Cleanup: remove `fail()` from non-boundary code, delete dead helpers, update the
   README's Development section with the layering rules.

## Testing
- Services: existing fake-connection tests move with the logic (imap-level tests
  stay where they are); new tests assert DTOs and exceptions.
- Commands: fake services injected through `AppContext`; assert calls, view
  invocations and exit codes; the existing output assertions are kept as
  end-to-end checks per command so "output unchanged" is enforced, not assumed.
- Views: render DTOs and assert the text (the strings tests assert today).
- Before step 2, add characterization tests for any command whose current output
  is not asserted (e.g. `config init`, error paths), so the guarantee is complete.

## Left to the builder
Exact DTO field names and the precise `PartialFailure` payload; whether views
return renderables or print (pure + printing split is required); Protocol types
for the services so fakes type-check under mypy strict/basedpyright; ordering of
the migration inside steps 3-5 if a different grouping is cleaner. Any visible
output difference found while migrating is a bug to fix, not a decision.
