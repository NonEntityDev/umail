# umail

A simple CLI utility to read, reply and forward emails from IMAP accounts.

> Status: early development. Today it can create its configuration file, list
> the folders of an IMAP account and search a folder for recent emails.

## Install

Requires Python 3.14 or newer and [Poetry](https://python-poetry.org/).

```sh
poetry install
poetry run python -m umail --help
```

`umail` is also installed as a console script, so `poetry run umail ...` works
the same way as `poetry run python -m umail ...`.

## 1. Create the settings file

```sh
poetry run python -m umail config init
```

This writes `~/.umail.yaml` with every expected attribute and placeholder
values. The file is created with mode `0600`.

- To write somewhere else, pass a path: `umail config init ~/mail/umail.yaml`.
- An existing file is never overwritten unless you pass `--force`.

Then edit the file. It has one section for IMAP and one for SMTP:

```yaml
imap:
  host: imap.example.com
  port: 993
  username: you@example.com
  password_command: gpg -qd ~/.umail.imap.gpg
  security: ssl            # none | ssl | starttls
  name: Your Name
  email: you@example.com

smtp:
  host: smtp.example.com
  port: 587
  username: you@example.com
  password_command: gpg -qd ~/.umail.smtp.gpg
  security: starttls
  name: Your Name
  email: you@example.com
```

| Key | Meaning |
| --- | --- |
| `host`, `port` | Server address. IMAP is usually 993 (`ssl`) or 143 (`starttls`). |
| `username` | Login name. |
| `password_command` | Command that prints the password on stdout (see below). |
| `security` | `ssl` (TLS from the start), `starttls` (upgrade the connection), or `none` (clear text, not recommended). |
| `name`, `email` | Your identity for this account. |

There is deliberately no plain-text `password` field.

To use a different file for a single run, put `-c/--config` before the command:

```sh
umail -c ~/mail/umail.yaml folder list
```

`umail` refuses to read a configuration file that is owned by another user or
is writable by group or others, because the file names a command that gets
executed. If it complains, run `chmod 600 ~/.umail.yaml`.

## 2. Encrypt your password with GPG

The password is not stored in the settings file. Instead `password_command`
names a command that prints it, and `umail` runs that command when it needs to
log in. The command is run **without a shell** (no pipes, `;` or `$(...)`), and
a leading `~` in an argument is expanded. Its output is never logged.

The steps below use GPG so the password is encrypted at rest.

**Create a key pair** (skip this if you already have one):

```sh
gpg --quick-generate-key "Your Name <you@example.com>" default default 2y
gpg --list-secret-keys --keyid-format long
```

A pinentry window asks for a passphrase. That passphrase protects everything
encrypted to the key.

**Encrypt the password** (zsh). This prompts without echoing and keeps the
password out of your shell history:

```sh
read -rs "pw?IMAP password: " && print -rn -- "$pw" | gpg --encrypt --recipient you@example.com --output ~/.umail.imap.gpg; unset pw
chmod 600 ~/.umail.imap.gpg
```

Repeat with `~/.umail.smtp.gpg` for the SMTP password, or point both sections at
the same file if the passwords are the same.

**Check that it decrypts:**

```sh
gpg -qd ~/.umail.imap.gpg
```

You are asked for your key passphrase once; `gpg-agent` then caches it for a
while, so you are not prompted on every run.

**Point the settings at it** (as in the example above):

```yaml
password_command: gpg -qd ~/.umail.imap.gpg
```

Notes:

- The passphrase prompt needs a `pinentry` program. On Fedora, install
  `pinentry-gnome3` or `pinentry-qt` if a command appears to hang with no
  prompt. `umail` waits 60 seconds for the command before giving up.
- Back up your secret key
  (`gpg --export-secret-keys --armor you@example.com > key.asc`) and keep it
  somewhere safe. Without the key the encrypted file cannot be read, though the
  password itself can always be re-encrypted.
- Any command that prints the password works, for example `pass show mail/imap`.

## 3. List the IMAP folders

```sh
poetry run python -m umail folder list
```

This connects to the `imap` server from the settings file, logs in using the
`password_command`, and prints a table of the account's folders with their IMAP
flags. Folder names are decoded, so `Entrada &AOc-&APU-es` shows as
`Entrada ções`.

Errors such as a wrong host, a failed login or a failing password command are
shown as a single `Error: ...` line with exit code 1.

## 4. Search emails

```sh
poetry run python -m umail email search                          # INBOX, since yesterday
poetry run python -m umail email search --folder "Work" --after 2026-12-01
poetry run python -m umail email search --unread                 # only unread messages
```

| Option | Default | Meaning |
| --- | --- | --- |
| `-f/--folder` | `INBOX` | Folder to search. Use the names shown by `folder list`. |
| `-a/--after` | yesterday | Only messages received **on or after** this date (`YYYY-MM-DD`). |
| `-u/--unread` | off | Only unread messages (those without the IMAP `\Seen` flag). |

Each message is printed as a block, oldest first, separated by `---`:

```
---
UID: 123
From: andre@example.com
Subject: FWD: Take a look on that
Received: 2026-12-10 00:42
---
UID: 124
From: patricia@example.com
Subject: To be archived.
Received: 2026-12-09 09:42
```

| Field | Meaning |
| --- | --- |
| `UID` | The message's unique id in that folder (see below). |
| `From` | The sender's address. |
| `Subject` | The subject, with encoded words decoded. |
| `Received` | When the server received it, in your local time, as `YYYY-MM-DD HH:MM`. |

Unread messages are shown in **green** and read messages in gray; the `---`
separators are always gray. When the output is piped or redirected the colours are dropped.

The date filter works on whole days, because that is what IMAP supports, and the
day boundaries are the server's. The folder is opened read-only, so searching
never marks anything as read.

**Message ids.** The `UID` is the identifier to use for a message: it is unique
inside a folder and is not reused, unlike the sequence number, which shifts when
mail is deleted. A message is therefore identified by its folder plus its UID.
The `Message-ID` header is also unique, but it is not guaranteed to be present
and the server cannot use it as a key.

## Logging

Only results and errors are printed by default. For diagnostics (which config
file is used, the connection steps, the number of folders found), set the
logging level:

```sh
UMAIL_LOGGING_LEVEL=DEBUG poetry run python -m umail folder list
```

Accepted values are the standard level names (`DEBUG`, `INFO`, `WARNING`,
`ERROR`, `CRITICAL`, in any case) or a number. Passwords and the output of the
password command are never logged.

## Development

```sh
poetry run poe check     # ruff, mypy, basedpyright, bandit and pytest
poetry run poe test      # just the tests
poetry run poe format    # format with ruff
```

Each command lives in its own package with a `command.py` that exposes a
`register(app)` function; groups such as `folder` and `config` do the same for
their own sub-commands. See `src/umail/folder/` for an example.
