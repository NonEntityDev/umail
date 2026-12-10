# Multiple mailboxes in the configuration

## Intent

Andre has more than one mailbox (e.g. Proton and a work account) and wants one
umail configuration file that knows all of them, choosing one per command.

## Goals

- The configuration file holds any number of mailboxes, each with its own `imap`
  and `smtp` blocks (the blocks keep today's keys).
- Each command works on exactly one mailbox. A global option picks it.
- With no option, the **first mailbox declared in the file is the default**. This
  is a documented convention, not a setting.

## Non-goals

- No command that searches or lists across mailboxes.
- No several identities inside one login (ruled out earlier).
- No compatibility with the old flat file: it is refused with a message that says
  how to migrate (early development, agreed).
- No `default:` key, no environment variable, no per-mailbox cache folders.

## File format

```yaml
protonmail:            # the mailbox name; the first one is the default
  imap: { host: ..., port: 993, username: ..., password_command: ..., security: ssl, name: ..., email: ... }
  smtp: { ... }
work:
  imap: { ... }
  smtp: { ... }
```

- The top level is a mapping; each key is a mailbox name (non-empty text), each
  value a mapping with exactly the sections `imap` and `smtp`, validated as today
  and reported as `'work.imap.port' ...`.
- YAML mappings keep their order, so "first declared" is the first key.
- A file at the old layout (top-level `imap`/`smtp` blocks that have a `host`) is
  refused: "this file uses the old layout; put its `imap` and `smtp` blocks under a
  mailbox name, e.g. `mailbox:`".
- An empty file, or one with no mailbox, is an error.

## Choosing the mailbox

- Global option `--mailbox NAME` / `-m NAME`, next to `--config`, before the
  command: `umail --mailbox work email list`.
- An unknown name is a configuration error listing the names that exist.
- `config init` ignores the option and writes one example mailbox named `mailbox`, with a
  comment saying that the first mailbox in the file is the one used when
  `--mailbox` is not given and that the name is theirs to change. The name is a
  neutral placeholder with no special meaning: the position decides.

## Saying which mailbox is used

- Every command that uses a mailbox starts its output with the line
  `Using mailbox work.`, with the name highlighted like folder names. That is all
  the `email`, `folder` and `attachment` commands; not `version` or `config init`.
- It is printed always, also when the file has one mailbox, and before the
  command's own announcement, editor or table.
- It comes after the arguments are checked (a refused date range still prints only
  the error) and before any password command runs.
- With `--output uid` it goes to stderr, so stdout stays only the UIDs.

## Approaches considered

1. **Nested file + global `--mailbox`** (chosen): one file, one switch, downstream
   code unchanged.
2. One file per mailbox, picked with the existing `--config`: needs no change, but
   keeps the accounts apart and gives no "default" convention.
3. Selection only through an environment variable: hidden, hard to see in a script.

## Shape of the change

- `config/settings.py`: `load_config(path, mailbox=None) -> Config`; `Config` keeps
  `imap` and `smtp` and gains `mailbox: str` (the name that was chosen). Parsing of
  a server block is unchanged apart from the error prefix.
- `Credentials` and `build_services` and `AppContext` carry the optional mailbox
  name; services, IMAP and SMTP do not change. One view (`views/mailbox.py`) prints
  the line; each command calls it.
- `cli.py`: the `--mailbox/-m` option; debug log names the mailbox used.
- Template, README (section 1, new "More than one mailbox", a note about the
  break), and the version of this change goes into 0.2.0 (branch `rel0.2.0`).

## Tests

Parsing (one, several, order, old layout, bad names and blocks), selection (default
= first, by name, unknown name lists the names), `Credentials` passwords per chosen
mailbox, the CLI option end to end with a fake service, a golden scenario with two
mailboxes, `config init` output. The shared `VALID` test config moves to the new
layout.

## Left to the builder

Exact wording of the error messages and of the template comment.
