# `umail email workflow`: design

## Intent

A focus session for unread mail. The user takes one action on each message and
moves to the next, without typing UIDs or running a command per message.

Two things are delivered:

1. The new `email workflow` command.
2. A change to every send: answering "no" at `Send this message?` saves a draft.

## Non-goals

- An archive action (set aside for now).
- Reopening or sending a saved draft from umail.
- Permanent deletion from the workflow.
- Acting on several messages at once.
- Forward options (`--as-attachment`, `--no-attachments`) in the menu.

## The command

```
umail email workflow [--folder/-f INBOX] [--limit/-n N]
```

The global `--mailbox` and `--config` apply, and the command prints the usual
`Using mailbox NAME.` line first.

- The unread messages of the folder are listed once, at the start, newest first.
  Mail arriving during the run is not added.
- `--limit` caps how many messages are shown, skipped ones included. Without it,
  all of them are.
- With no unread message the command says so and ends.

## The loop

For each message:

1. A header line: `[3/10] UID 482 · Alice · Quarterly report`.
2. The message opens in the editor as `email read` shows it. It is **not**
   marked as read at this point.
3. When the editor closes, the header and the menu are shown:

```
(r)eply  (f)orward  (m)ove  s(p)am  (d)elete  (s)kip  (q)uit
>
```

A choice is a letter followed by Enter. Anything else shows the menu again.
Only a completed action, or skip, advances.

| Key | What happens | Completed when |
|-----|--------------|----------------|
| `r` | Reply, see below | sent, or saved as draft |
| `f` | Forward, see below | sent, or saved as draft |
| `m` | Move to a folder, see below | the message was moved |
| `p` | Move to the `\Junk` folder, no question | the message was moved |
| `d` | Move to the `\Trash` folder, no question | the message was moved |
| `s` | Nothing | always |
| `q` | End the run | |

**Read status.** A completed action leaves the message marked as read. Skip and
quit leave it unread, so the next run shows it again. `email read` is unchanged.

Because moving keeps flags and gives the message a new UID, `m`, `p` and `d` mark
it as read before moving it. If the move then fails, it is marked unread again.

Ctrl-C or end of input at the menu is the same as `q`. The run ends with one line
saying why: no more unread messages, limit reached, or quit.

### Reply

- If replying to all would reach more people than replying to the sender, ask
  `Reply to (s)ender or (a)ll?`, default sender. Otherwise ask nothing.
- The draft quotes the original. Recipients, subject and attachments are edited
  in the note.
- After sending, the original is marked as answered (as `email reply` does). If
  only that marking fails, warn and advance: the reply must not be sent twice.

### Forward

Nothing is asked. The draft is the one `email forward` builds by default: the
original quoted inline, with its attachments. The usual warning is shown for an
attachment that cannot be decoded. The user adds `to` in the note.

### Attachments (reply and forward)

Added after the first version. Before the editor opens, `Attach file (Enter to
continue):` is asked until an empty line. Each path is checked at once (it must be
a readable file); a refused one is reported and asked again. `~` is expanded,
quotes around the whole path are dropped, and Tab completes file names. The files
are added to the note's `attach` list, after any a forward brings along. Ctrl-C or
end of input returns to the menu. `email reply` and `email forward` are unchanged.

### Move

At the `Move to:` prompt:

- The text is matched, ignoring case, against any part of each folder's full path
  (written with `/`).
- A folder whose full path equals the text wins, even if others contain it.
- One match: move at once and print the destination.
- Several: show a numbered list of them and ask for a number.
- None: say so and ask again.
- `?` lists every folder that can be chosen. An empty line goes back to the menu.

Folders that can be chosen: all existing ones except the source folder, folders
that cannot hold messages (`\Noselect`) and the `\All` view. The workflow creates
no folders.

### Spam and delete

If the server marks no `\Junk` (or `\Trash`) folder, or the run is already inside
that folder, say so and return to the menu.

## Saving a draft instead of sending

This applies to `email new`, `email reply`, `email forward` and the workflow.

- Answering "no" to `Send this message?` appends the message to the server's
  `\Drafts` folder, flagged `\Draft` and `\Seen`, and prints
  `Saved to Drafts. Not sent.`
- The saved message is the one that would have been sent, including attachments
  and threading headers. It also carries a `Bcc` header, which a sent message
  does not, so hidden recipients are not lost from the draft.
- The original of a reply is not marked as answered.
- If there is no `\Drafts` folder, or saving fails, the note is kept in a local
  file (as after a failed send) and its path and the reason are shown. Nothing
  written is lost.
- To discard instead: close the editor without changes, or empty the file, as
  today. In the workflow that returns to the menu.
- Ctrl-C or end of input at the question sends nothing and saves no draft; the
  note is kept in a local file. In the workflow that returns to the menu.

A failed send keeps today's behaviour (local file and error). In the workflow it
then returns to the menu.

## Errors

| Situation | Behaviour |
|-----------|-----------|
| An action fails (connection, server refusal) | show the error, back to the menu |
| A listed message is gone when its turn comes | say so, go to the next |
| The editor cannot run when opening a message | end the run with the error; the message stays unread |
| A message cannot be rendered as Markdown | open the raw `.eml` instead, with a warning |
| Any other failure opening a message | end the run with the error |

As today, no connection is held open while the editor or a prompt is waiting.

## Approaches considered

1. **A new command that shares steps with the existing ones (chosen).** It uses
   the same services; opening a message and writing/sending become shared code
   whose outcome (sent, saved, abandoned) the loop can read.
2. **Call the existing command functions from the loop.** `read` marks too early,
   `delete` asks for confirmation and `reply` does not report what happened.
3. **Run `umail` once per action.** Same blind spot, plus a new sign-in each time.

## Structure

- `email/workflow/command.py`: the command and its loop.
- Shared flows live beside `email/compose_flow.py`, because commands may not
  import each other (`tests/test_architecture.py`). `compose_and_send` returns
  the outcome.
- Services gain: save a draft, find the Junk and Drafts folders, mark unread,
  and list the folders that can be moved to.
- Views hold the header, menu, folder choices and closing line. Prompts stay in
  `prompts.py`.
- README documents the command and the draft change.

## Testing

Tests first, asserting information and not layout. They cover each menu key, the
read status after each outcome (including a failed move), the folder matching
rules, the draft's content (with `Bcc`) and its local fallback, and each row of
the error table.
