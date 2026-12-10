# `umail email new` design

## Intent
Send a new email from the terminal: write it in `$EDITOR` as a Markdown note
with YAML frontmatter, review a summary, confirm, send. It is the sending half
that `reply` and `forward` will reuse later.

## Goals
- `umail email new [--to] [--cc] [--bcc] [--attach] [--subject]`; the list
  options repeat and also accept comma-separated values.
- The editor opens a frontmatter note (`to`, `cc`, `bcc`, `subject`, `attach`)
  filled from the options; the body below is Markdown.
- The message is `multipart/alternative`: Markdown text plus safe-mode HTML.
- After the editor closes a summary (from, to, cc, bcc, subject, attachments
  with sizes) is shown and `Send? [y/N]` must be answered. There is no
  `--force`.

## Non-goals
Reply, forward, signatures, address book, saving to the Sent folder (the
server already does it), drafts management.

## Anti-goals
Never lose a written message; never leak Bcc in headers; never send without
the explicit confirmation; never let message text run code.

## Constraints
- Send with `smtplib`, using the `smtp` config section and its
  `password_command` (no shell); `From` is `smtp.name <smtp.email>`.
- Bcc only in the SMTP envelope. `Date` and `Message-ID` are added.
- The temporary file reuses the private (0700 dir) handling and the
  SIGHUP/SIGTERM cleanup of `infra.editor`, but is writable and read back.
- Markdown to HTML with `markdown-it-py` (already installed via rich), raw
  HTML disabled.

## Approaches
1. **smtplib + Markdown note (chosen):** uses the existing `smtp` section and
   renders in-process.
2. Pipe to `msmtp`: leaves the `smtp` section unused. Rejected.
3. Interactive prompts instead of an editor note: loses Markdown writing.
   Rejected.

## Behaviour decisions (by the user)
- `to`, `cc`, `bcc`, `attach` are YAML lists.
- No Sent-folder append.
- Confirmation cannot be skipped.

## Builder's calls
- A scalar string in frontmatter is accepted as a one-item list.
- Invalid address, missing `to`, or missing attachment reopens the editor with
  the text kept and an error comment at the top.
- Empty body or an unchanged blank note cancels with a message.
- If sending fails, the text is saved to a private
  `~/.cache/umail/draft-<time>.md` (0600) and its path is printed.
- MIME type of attachments is guessed from the file name
  (`application/octet-stream` as fallback).
