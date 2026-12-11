# umail

A simple CLI utility to read, reply and forward emails from IMAP accounts.

> Status: early development. Today it can create its configuration file, list,
> create, rename and delete the folders of an IMAP account, list and search
> emails, move them to another folder or to Trash or delete them, list and save
> their attachments, read them in your editor (as a Markdown note, ready for
> Obsidian) and write, send, reply to and forward emails.

## Commands at a glance

| Command | What it does |
| --- | --- |
| `umail version` | Print the installed version. |
| `umail config init [path]` | Create the settings file ([section 1](#1-create-the-settings-file)). |
| `umail folder list` | List the IMAP folders ([section 3](#3-list-create-rename-and-delete-folders)). |
| `umail folder create PATH` | Create a folder and its missing parents ([section 3](#3-list-create-rename-and-delete-folders)). |
| `umail folder delete PATH` | Delete a folder and its messages, after confirming ([section 3](#3-list-create-rename-and-delete-folders)). |
| `umail folder rename PATH NEW_PATH` | Rename a folder or move it to another parent, with its subfolders ([section 3](#3-list-create-rename-and-delete-folders)). |
| `umail email list` | List messages, newest first by default, unread by default; filter by folder, status and received dates, sort by date, sender or subject ([section 4](#4-list-and-search-emails)). |
| `umail email search TERM` | Find messages by sender, recipients, subject, body or attachments, in the All Mail folder by default ([section 4](#4-list-and-search-emails)). |
| `umail email move UID... FOLDER` | Move messages to another folder ([section 5](#5-delete-and-move-emails)). |
| `umail email delete UID...` | Move messages to Trash, or `--hard` delete them ([section 5](#5-delete-and-move-emails)). |
| `umail email read UID` | Open a message in `$EDITOR` and mark it as read ([section 6](#6-read-an-email)). |
| `umail email unsubscribe UID` | Show the unsubscribe link of a message ([section 6](#find-the-unsubscribe-link)). |
| `umail attachment list UID` | Show the name, size and type of a message's attachments ([section 8](#8-list-and-save-attachments)). |
| `umail attachment save UID NAME TARGET` | Save one attachment to a file ([section 8](#8-list-and-save-attachments)). |
| `umail email reply UID` | Reply to a message, threaded with the original ([section 10](#10-reply-to-an-email)). |
| `umail email forward UID` | Forward a message, inline or as an attachment ([section 9](#9-forward-an-email)). |
| `umail email new` | Write a Markdown message in `$EDITOR` and send it ([section 7](#7-write-a-new-email)). |
| `umail email workflow` | Go through unread messages one by one and act on each ([section 11](#11-work-through-your-unread-mail)). |

Global options, before the command: `-c/--config PATH` uses another settings file
and `-m/--mailbox NAME` another mailbox than the first one in it
([More than one mailbox](#more-than-one-mailbox)). Set `UMAIL_LOGGING_LEVEL=DEBUG` for diagnostics ([Logging](#logging)). Every
command has `--help`.

A typical session:

```sh
umail config init                  # once, then edit ~/.umail.yaml
umail folder list                  # which folders exist
umail folder create Work/Clients   # make a new one
umail folder rename Work/Clients Work/Customers   # change its name
umail folder delete Work/Customers   # remove it again, after confirming
umail email list                   # what is unread; note the UIDs
umail email search netflix         # find mail about it, in all your mail
umail email read 123               # read it (Vim: :w ~/notes/ to keep a copy)
umail attachment list 123          # which files does it carry
umail attachment save 123 "Budget 2027.pdf" ~/Downloads   # keep one of them
umail email move 123 Folders/Receipts   # file it away
umail email delete 124             # move it to Trash, after confirming
umail email new --to ana@x.com --subject "Hello"
umail email reply 123                  # answer it (add --all for everyone)
umail email forward 123 --to bob@x.com    # pass an email on
```

## Install

Requires Python 3.14 or newer. The command you type is just `umail`.

**For everyday use**, install it with [pipx](https://pipx.pypa.io/), which keeps
it in its own environment and puts `umail` in `~/.local/bin`:

```sh
# from a GitHub release (replace 0.2.0 by the version you want)
pipx install https://github.com/NonEntityDev/umail/releases/download/v0.2.0/umail-0.2.0-py3-none-any.whl
pipx install .                           # or from a clone of the repository
pipx install dist/umail-0.2.0-py3-none-any.whl   # or from a wheel you built
umail --help
```

Every merge to `main` publishes a release (see [Releases](#releases)); the
versions are listed on the repository's
[Releases page](https://github.com/NonEntityDev/umail/releases), and the wheel
URL is `.../releases/download/v<version>/umail-<version>-py3-none-any.whl`.
To get the newest one without
knowing its number, download it with the GitHub CLI and install the file:

```sh
gh release download --repo NonEntityDev/umail --pattern '*.whl' --dir /tmp/umail
pipx install /tmp/umail/umail-*.whl
```

Installing from the source with `pipx install git+https://github.com/NonEntityDev/umail.git@v0.2.0`
also works, but the version it reports is the one in `pyproject.toml`, not the
release number.

umail is not on PyPI, so `pip install umail` does not work; use a URL or a file.
`pip install --user` with the wheel puts `umail` in `~/.local/bin`, and a plain
`pip install` inside a virtual environment puts it in that environment's `bin/`
folder, so activate the environment to use it. Make sure `~/.local/bin` is
on your `PATH` (it normally is on Fedora and Ubuntu; otherwise add
`export PATH="$HOME/.local/bin:$PATH"` to your shell's startup file).
`python -m umail ...` works too, wherever the package is installed.

**For development**, from a clone, with [Poetry](https://python-poetry.org/):

```sh
poetry install
poetry run umail --help
```

The examples in this document use `umail ...`; when working from a clone, put
`poetry run` before it.

## 1. Create the settings file

```sh
umail config init
```

This writes `~/.umail.yaml` with every expected attribute and placeholder
values. The file is created with mode `0600`.

- To write somewhere else, pass a path: `umail config init ~/mail/umail.yaml`.
- An existing file is never overwritten unless you pass `--force`.

Then edit the file. It holds one entry per mailbox, named as you like (the
template calls it `mailbox`), and each has one section for IMAP and one for SMTP:

```yaml
mailbox:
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

Replace every placeholder (`Your Name`, `you@example.com`) in **both** sections of
each mailbox.
In particular `smtp.name` and `smtp.email` are the sender of the messages you
write; `umail email new` refuses to run while `smtp.email` is still
`you@example.com`.

To use a different file for a single run, put `-c/--config` before the command:

```sh
umail -c ~/mail/umail.yaml folder list
```

`umail` refuses to read a configuration file that is owned by another user or
is writable by group or others, because the file names a command that gets
executed. If it complains, run `chmod 600 ~/.umail.yaml`.

### More than one mailbox

Add an entry per mailbox. **The first one in the file is the default**: it is used
when you do not say which one you want.

```yaml
protonmail:
  imap:
    host: 127.0.0.1
    port: 1143
    username: you@proton.me
    password_command: gpg -qd ~/.umail.proton.gpg
    security: starttls
    name: Your Name
    email: you@proton.me
  smtp:
    host: 127.0.0.1
    port: 1025
    username: you@proton.me
    password_command: gpg -qd ~/.umail.proton.gpg
    security: starttls
    name: Your Name
    email: you@proton.me

work:
  imap:
    host: imap.work.example.com
    port: 993
    username: you@work.example.com
    password_command: gpg -qd ~/.umail.work.gpg
    security: ssl
    name: Your Name
    email: you@work.example.com
  smtp:
    host: smtp.work.example.com
    port: 587
    username: you@work.example.com
    password_command: gpg -qd ~/.umail.work.gpg
    security: starttls
    name: Your Name
    email: you@work.example.com
```

```sh
umail email list                   # protonmail, the first one
umail --mailbox work email list    # work
umail -m work folder list          # the same, short form
```

- `--mailbox/-m` goes **before** the command, like `--config`.
- Every `email`, `folder` and `attachment` command starts by saying which mailbox
  it uses (`Using mailbox work.`). With `--output uid` that line goes to stderr.
- UIDs belong to one mailbox. In a pipe, give **both** commands the same `-m`,
  otherwise the second one acts on your default mailbox:
  `umail -m work email list --output uid | xargs umail -m work email delete --force`
- Every mailbox in the file is checked, so a mistake in one stops all commands.
  A name that YAML does not read as text (`2024`, `on`) must be quoted, and a name
  cannot be used twice.

### Upgrading from 0.1

The old file, with `imap:` and `smtp:` at the top level, is refused. Put the two
blocks under a mailbox name, indented one level more:

```yaml
mailbox:        # any name you like
  imap:
    ...         # your old imap block
  smtp:
    ...         # your old smtp block
```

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

## 3. List, create, rename and delete folders

```sh
umail folder list
```

This connects to the `imap` server from the settings file, logs in using the
`password_command`, and prints a table of the account's folders with their IMAP
flags, followed by how many were found. Folder names are decoded, so
`Entrada &AOc-&APU-es` shows as `Entrada ções`.

```
Using mailbox mailbox.
Folder         Flags
─────────────────────────────
Entrada ções
INBOX          \HasNoChildren
Sent           \Sent
Trash          \Trash
Work           \HasChildren
Work/Clients   \HasNoChildren
─────────────────────────────
6 folders found.
```

The header is cyan, special folders (`\Sent`, `\Trash`, ...) have their flag in
green and the count line is gray.

Errors such as a wrong host, a failed login or a failing password command are
shown as a single `Error: ...` line with exit code 1.

### Create a folder

```sh
umail folder create Work                 # top level
umail folder create Work/Clients/Acme    # nested
umail folder create "Contas/Faturação"   # accents are fine
```

```
Using mailbox mailbox.
Created folder Work/Clients
Created folder Work/Clients/Acme
```

Each folder name is shown in purple.

- **Always write `/` between levels**, whatever separator your server uses (some
  use `.`). `umail` reads the server's real separator and converts, so you never
  need to know it. On a `.` server a name that itself contains a dot, such as
  `Version 1.2`, is refused instead of being split into two folders.
- **Missing parents are created** (like `mkdir -p`); parents that already exist
  are left alone, and one `Created folder` line is printed for each folder made.
- If the folder **already exists**, nothing is created and the command fails with
  `Folder Work/Clients already exists`. `INBOX` always exists, in any letter case.
- New folders are **subscribed to**, so mail apps that only show subscribed
  folders display them. If the server refuses the subscription, the folder is
  still created and a warning is logged.
- Empty levels (`Work//Acme`, a leading or trailing `/`), `.` and `..`, control
  characters and the wildcards `*` and `%` are rejected.
- Some servers keep user folders under a prefix such as `INBOX.`; `umail` does not
  guess it. If the server refuses a name, its reason is shown, for example
  `Cannot create Work: [CANNOT] Permission denied`.

### Delete a folder

```sh
umail folder delete Folders/Receipts
umail folder delete Work --recursive      # and its subfolders
umail folder delete Folders/Old --force   # no question
```

```
Using mailbox mailbox.
Folder:   Folders/Receipts
Messages: 42
These messages will be deleted permanently (they do not go to Trash).
Delete this folder? [y/n] (n):
```

**Deleting a folder deletes every message in it for good.** There is no Trash step,
so move anything you want to keep first with `umail email move`.

- It shows the folder and its message count and asks for confirmation (the default
  is no). `--force` skips the question. Declining changes nothing and exits with
  status 1, like `email delete`.
- The path is written with `/`, like in `folder create`, and the folder must exist.
- **Refused, with no way to override:** `INBOX`, and any folder the server marks as
  special (`\Trash`, `\Sent`, `\Drafts`, `\Junk`, `\Archive`, `\All`, `\Flagged`,
  `\Important`), because servers and mail apps depend on them.
- A folder with **subfolders** is refused, and the subfolders are listed, unless
  you pass `--recursive`. Then every folder is listed with its message count in
  the question, and they are deleted deepest first.
- If the server refuses one folder partway through a `--recursive` delete, it stops
  there and says which folders were already deleted. Nothing after it is touched.
- The message count is read with `STATUS`, without opening the folder, so no
  message is marked as read. The folder is unsubscribed before it is deleted, so
  your mail apps do not keep a dead entry.

### Rename or move a folder

```sh
umail folder rename Work/Clients Work/Customers   # rename
umail folder rename Work/Clients Archive/Clients  # move
umail folder rename Work/Clients Archive/2026/Clients
```

```
Using mailbox mailbox.
Renamed folder Work/Clients to Archive/Clients (with 2 subfolders).
```

The second argument is the **whole new path**. Changing only the last part
renames the folder; changing the parents moves it. Both are the same operation,
so one command does both. The folder names are shown in purple.

- The folder **keeps its messages**, and its **subfolders go with it** (the line
  above says how many). After a move, run `umail email list --folder ...` rather
  than reuse UIDs you noted before: servers differ in whether they keep them.
- **Missing parents of the new path are created**, like in `folder create`, and
  one `Created folder` line is printed for each.
- Like in `folder create`, write `/` between levels whatever the server uses, and
  the same names are rejected (empty levels, `.`, `..`, control characters, `*`
  and `%`).
- **Refused:** `INBOX`, special folders such as Trash, Sent and Drafts (also when
  one is a subfolder of the folder you are renaming), a new path that **already
  exists**, the **same** name, and moving a folder **into itself**
  (`Work` to `Work/Clients/Work`). Nothing is changed in any of these cases.
- A server can refuse for its own reasons; its reason is shown, for example
  `Cannot rename Work to Jobs: [CANNOT] Permission denied`.
- Subscriptions follow the folder, so mail apps that only show subscribed folders
  keep showing it.
- There is **no confirmation**: renaming loses nothing and can be undone by
  renaming back.

## 4. List and search emails

```sh
umail email list                      # unread messages in INBOX
umail email list --status all         # every message
umail email list --folder "Work" --status read
umail email list --status all --limit 20   # the 20 newest
umail email list --sort-by from --order asc   # A-Z by sender
umail email list --sort-by subject --limit 10
umail email list --status all --after 2026-12-01 --before 2026-12-08
```

| Option | Default | Meaning |
| --- | --- | --- |
| `-f/--folder` | `INBOX` | Folder to list. Use the names shown by `folder list`. |
| `-s/--status` | `unread` | `unread`, `read` or `all`, according to the IMAP `\Seen` flag. |
| `--sort-by` | `date` | `date` (when the message was received), `from` (the sender's address) or `subject`. Case does not matter. `--sort_by` works too. |
| `--order` | `desc` | `desc`: newest first, Z to A. `asc`: oldest first, A to Z. |
| `--after YYYY-MM-DD` | no start | Only messages received **on this day or later**. |
| `--before YYYY-MM-DD` | no end | Only messages received **before** this day (the day itself is out). |
| `-n/--limit` | no limit | Show at most this many messages: the first ones in the sort order, so the newest by default. |
| `--output` | `summary` | `summary` shows each message; `uid` prints only the UIDs, one per line ([below](#piping-the-result-into-another-command)). |

The options combine: `--status all --limit 5` lists the five newest messages,
read or not, and `--order asc --limit 5` the five oldest. The limit is applied
after sorting, as on a page of a web list. Messages with the same sender or
subject (upper and lower case count as the same) are ordered by date, then UID,
in the direction you chose. `email list` only filters by folder, status, received
dates and count; to find messages by what they say, use `email search` (below).

**Date range.** `--after` and `--before` together are a "between": the first day
is in and the last day is out, so `--after 2026-12-01 --before 2026-12-08` is the
seven days from 1 to 7 December. Windows placed one after the other
(`--before 12-08`, then `--after 12-08 --before 12-15`) leave no gap and no
overlap, and one whole day is `--after 2026-12-09 --before 2026-12-10`. Either
option can be used alone. The range is applied first, then sorting and
`--limit`, so `--after 2026-12-01 --limit 20` is the 20 newest of December. The
dates must be written `yyyy-mm-dd`; another format or an impossible date
(`2026-02-30`) is refused, and so is a range that is empty (`--after` on or after
`--before`). The date is the one the server recorded when the message was
received, compared without the time of day: a message received a few hours
after midnight at one edge of the range can be on the other side of it than the
local time shown in the table suggests.

Without `--limit` the command lists every message with
the chosen status, so `--status all` on a large folder can take a while. With
`--limit` and the default `--sort-by date` it first fetches only the received
dates of the matching messages and then the headers of the first N, so it stays
fast on large folders. Sorting by `from` or `subject` needs the headers of every
matching message, so combine them with `--limit` on a large folder knowing that
the whole folder is read first.

The first line says what is being listed, with the limit and the date range
when you gave them (they and the folder and status are shown in purple;
`Listing up to 20 emails on ...` with `--limit 20`, and
`..., received from 2026-12-01 before 2026-12-08` with a range), then comes a
table, newest
message first:

```
Using mailbox mailbox.
Listing emails on INBOX with status unread...

UID   Flags   Message
───────────────────────────────────────────────────────
123           Dec, 10th of 2026 - 12:42am
              FWD: Take a look on that
              andre@example.com
              Attachments: 2 application/zip, 1 application/pdf
              On INBOX

124     U     Dec, 9th of 2026 - 09:42am
              50% off ends tonight
              deals@shop.example
              On INBOX
```

| Part | Meaning |
| --- | --- |
| `UID` | The message's unique id in that folder (see below). |
| `Flags` | `U`: the message has a `List-Unsubscribe` header, so the sender offers a way to unsubscribe. Mailing lists and notifications often have it too, so it does not mean the message is marketing. The HTML body is not checked. |
| Date | When the server received it, in your local time and a 12-hour clock: `Dec, 10th of 2026 - 12:42am`. |
| Subject | The subject, with encoded words decoded. |
| Sender | The sender's address. |
| `On` | The folder(s) the message is stored in, in purple, always the last line. In a normal folder that is the folder you listed. In a folder that only **shows** other mail, such as Proton's All Mail (`\All`) and Starred (`\Flagged`), it is the real place: `On INBOX (UID 42), Folders/Receipts (UID 7)`. A message can be in several folders, and the UID is the one in that folder, so you can use it with `--folder`, for example `email read 42 --folder INBOX`. `On (not found)` means no real folder holds it (or it has no `Message-ID` to find it by). The same summary is shown by `email search` and by the list `email delete` is about to remove. |
| `Attachments` | The attachments, counted by MIME type (`2 application/zip, 1 application/pdf`), most frequent first. The line only appears when there is at least one. |

A part counts as an attachment when its `Content-Disposition` is `attachment`, or
when it has a file name and no disposition at all. Images embedded in an HTML
body (`inline`) are not counted, and a forwarded message attached as `.eml`
counts as one (`message/rfc822`). The MIME types are the ones the sender declared, so a
file can show up as `application/octet-stream`. The count comes from the message's MIME structure, so no
attachment content is downloaded.

**Colours.** An unread message has a white UID and flag, a yellow date, a green subject,
an orange sender and a purple `On` line. Everything of a read message is gray, so unread mail
stands out. When the output is piped or redirected the colours are dropped.

The folder is opened read-only, so searching never marks anything as read.

**Message ids.** The `UID` is the identifier to use for a message: it is unique
inside a folder and is not reused, unlike the sequence number, which shifts when
mail is deleted. A message is therefore identified by its folder plus its UID.
The `Message-ID` header is also unique, but it is not guaranteed to be present
and the server cannot use it as a key.

### Search emails

```sh
umail email search netflix                  # anywhere
umail email search from:andre
umail email search "subject:*invoice*" --after 2026-01-01
umail email search "subject:/^invoice \d+$/" --limit 10
umail email search attachment:pdf --folder Work
```

`email search TERM` finds the messages whose content matches `TERM` and shows
them in the same table as `email list`, newest first:

```
Using mailbox mailbox.
Searching up to 10 emails on All Mail for "from:andre"...

UID   Flags   Message
───────────────────────────────────────────────────────
...
```

| Option | Default | Meaning |
| --- | --- | --- |
| `TERM` | required | What to look for (see below). |
| `-f/--folder` | the folder the server marks `\All` | Folder to search. On Proton Bridge that is "All Mail". With a server that has no `\All` folder you must pass `--folder`. |
| `--after`, `--before` | none | Only messages received in this range of days, as in `email list` (first day in, last day out). |
| `--sort-by`, `--order` | `date`, `desc` | As in `email list`. |
| `-n/--limit` | no limit | Show at most this many matches: the first ones in the sort order. |
| `--output` | `summary` | As in `email list`. |

There is no `--status`: a search looks at read and unread messages alike.

**The term.** It is `text` or `field:text`:

| Field | What it looks at |
| --- | --- |
| `from:` | The sender, name and address (`Ana <ana@claro.com.br>`). |
| `to:` | The `To` recipients. |
| `cc:` | The `Cc` recipients. |
| `subject:` | The subject. |
| `body:` | The text of the message (the HTML is converted to text when there is no plain part). |
| `attachment:` (or `attachments:`) | The **file names and the MIME types** of the attachments, each one separately (`attachment:pdf` finds `application/pdf` and `report.pdf`). |
| no field | Any of the above: the message matches if one of them does. |

The text after the colon is matched ignoring upper and lower case, anywhere in
the field:

| Written as | Means | Example |
| --- | --- | --- |
| plain text | that text, as it is | `subject:netflix` |
| text with `*` or `?` | wildcards: `*` is any text, `?` any one character | `subject:*netflix*`, `attachment:*.xlsx`, `from:ana*@claro.com.br` |
| text between slashes | a regular expression (Python syntax) | `subject:/net.?flix/`, `subject:/^invoice \d+$/` |

Plain text and wildcards are not anchored (`from:claro` finds `ana@claro.com.br`);
in a regular expression use `^` and `$` to anchor, which match at the start and the
end of each line. A word before a colon that is not one of the fields above is
just text (`http://x.com`, `re: hello`). Write the term in quotes when it has
spaces or characters the shell would take for itself (`*`, `?`, `\`).
A term with only a field (`from:`), an invalid regular expression or an empty term
is refused before anything is searched.

**How it works, and what it costs.** IMAP can only search for plain substrings and
knows nothing about attachment names, so `umail` downloads the messages and
matches them itself. The first line says what is being searched; a spinner with
the number of messages looked at is shown on a terminal while it runs.

- Only the headers are downloaded when the term is about `from:`, `to:`, `cc:`
  or `subject:`. Anything else (`body:`, `attachment:` or no field) downloads
  every message in the range.
- Sorted by date (the default), the messages are looked at from the newest, and
  the search **stops as soon as `--limit` matches are found**. With `--limit 10`
  it usually reads a few batches, not the whole folder.
- Without a limit, or sorted by `from` or `subject`, every message in the range
  is looked at before the first can be shown.
- So on a big mailbox, narrow the search with `--after`/`--before` and
  `--limit`, or use a field. The folder is opened read-only and nothing is
  marked as read.
- Finding where each message really is (the `On` line) is done for the messages
  shown only, after sorting and the limit, by looking up their `Message-ID` in each
  real folder: a few hundred milliseconds for a screenful, longer if you list or
  search thousands of messages in All Mail without a limit.

### Piping the result into another command

With `--output uid` the announcement and the table are left out and only the
UIDs are printed, one per line, in the sort order, and nothing at all when there
are none. Both `email list` and `email search` take it:

```sh
umail email list --status read --before 2026-01-01 --output uid
umail email list --before 2026-01-01 --output uid | xargs umail email delete --force
umail email search "from:newsletter" -f INBOX --output uid | xargs umail email delete -f INBOX --force
```

The UIDs are those of the folder that was listed or searched, so give the next
command the same folder (`--folder`). `xargs` takes the place of the terminal, so
`email delete` cannot ask for confirmation there: read the list first, then add
`--force`. A search in All Mail prints the UIDs of All Mail, which are not the
ones of the real folders (those are in the `On` lines of the summary).

## 5. Delete and move emails

```sh
umail email delete 123                  # move to Trash
umail email delete 123 124 130          # several at once
umail email delete 123 --folder Work
umail email delete 123 --hard           # delete permanently
umail email delete 123 --force          # no confirmation
```

The arguments are the `UID`s shown by `email list`, separated by spaces (for a
message found in All Mail by `email search`, use the folder and the UID of its
`On` line instead), and
`--folder` (default `INBOX`) is the folder that holds them. The command first
says which folder it is working on (the folder name is purple), shows every
message in the same table as `email list`, and then asks **once** for
confirmation, defaulting to "no":

```
Using mailbox mailbox.
Deleting emails from INBOX...

UID   Message
───────────────────────────────────────────────────────
123   Dec, 10th of 2026 - 12:42am
      FWD: Take a look on that
      andre@example.com
      On INBOX

124   Dec, 9th of 2026 - 09:42am
      To be archived.
      patricia@example.com
      On INBOX

Move these 2 messages to Trash? [y/n] (n):
```

After you confirm, a line such as `Moved 2 messages (123, 124) from INBOX to Trash.`
or `Permanently deleted 2 messages (123, 124) from INBOX.` says what was done.

| Option | Meaning |
| --- | --- |
| *(none)* | Move the messages to the Trash folder. |
| `--hard` | Delete them permanently, bypassing Trash. This cannot be undone. |
| `--force` | Do not ask for confirmation. |

Details:

- All UIDs are checked before anything is changed. If one of them does not exist
  the command stops and names the missing UIDs, and nothing is moved or deleted.
- Repeated UIDs are ignored, and the messages are shown in the order you gave.
- The Trash folder is the one the server marks with the `\Trash` attribute (you
  can see it in `folder list`). If the server does not mark one, the command
  stops with an error and suggests `--hard`; it never guesses a folder name.
- Messages that are already in the Trash folder cannot be "moved to Trash", so
  use `--hard` to remove them for good.
- Moving copies the messages to Trash first and removes the originals only if
  the copy worked, so a failure can leave duplicates but never loses mail.
- Messages are removed with `UID EXPUNGE`, which only touches the given
  messages. On a server without that extension the command refuses to continue
  if other messages in the folder are already flagged as deleted, because a plain
  `EXPUNGE` would remove them too.
- Large lists are sent to the server in batches of 200 UIDs.
- If you answer no, nothing is changed and the exit code is 1.

### Move messages to a folder

```sh
umail email move 123 Folders/Receipts
umail email move 123 124 130 Folders/Receipts
umail email move 123 Archive --folder Work    # from another folder
```

```
Using mailbox mailbox.
Moved message 123 from INBOX to Folders/Receipts.
Moved 3 messages (123, 124, 130) from INBOX to Folders/Receipts.
```

The UIDs are shown in cyan and the two folder names in purple.

Write the UIDs first and the destination folder last.

- The destination is written with `/` between levels, whatever separator the
  server uses, like in `folder create`. It must already exist; if not, nothing is
  changed and the error tells you to create it with `umail folder create`.
- If any UID does not exist in the source folder (`--folder`, default `INBOX`),
  nothing is moved. Moving a message to the folder it is already in is refused.
- Nothing asks for confirmation, because a move can be undone by moving the
  messages back.
- Each message is copied first and removed from the source only if the copy
  worked, so a failure can leave a duplicate but never loses a message.
- **UIDs are per folder:** after a move the messages have new UIDs in the
  destination; use `umail email list --folder ...` to see them.

## 6. Read an email

```sh
umail email read 123                  # open message 123 and mark it as read
umail email read 123 --folder Work
umail email read 123 --keep-unread    # do not change the read state
umail email read 123 --format raw     # the original .eml
```

The message is written to a temporary file and opened in your editor, and `umail`
waits until you close it. The editor is taken from `$EDITOR`, then `$VISUAL`, and
falls back to `vi`. Arguments are allowed (`EDITOR="code --wait"`) and the command
is run without a shell. Use a terminal editor such as Vim, or a GUI editor with
its "wait" option, otherwise `umail` cannot tell when you have finished.

When the editor closes normally the message is marked as read. If it fails (a
non-zero exit status), nothing is changed. `--keep-unread` never marks it.

### Formats

`--format frontmatter` (the default) shows a Markdown note, ready for Obsidian:

```markdown
---
from: Patricia Ludwig <patricia.ludwig@protonmail.com>
to:
  - Andre <andre.lmsilva@protonmail.com>
subject: 'FWD: Take a look on that'
date: 2026-12-10T00:42:11
message-id: <abc@mail.proton.me>
uid: 123
folder: INBOX
tags:
  - email
---

Hi Andre,

Please check this document (https://example.com/doc) (ticket \#4821).

- Budget
- Timeline

Thanks,
Pat

### Find the unsubscribe link

```sh
umail email unsubscribe 123                  # a message in INBOX
umail email unsubscribe 123 --folder Work
```

```
Using mailbox mailbox.
From:    deals@shop.example
Subject: 50% off ends tonight

Unsubscribe link (from the List-Unsubscribe header):
  https://shop.example/u/abc123
```

The `List-Unsubscribe` header is looked at first, and every web and `mailto:`
link in it is shown. Without one, the body is searched for English or Portuguese
wording ("unsubscribe", "opt out", "descadastrar", "cancelar inscrição", ...)
and the single best match is shown, labelled as a guess. Check the address
before you open it. The `U` flag of `email list` reflects the header only, so a
link may be found in a message without it.

The address is printed whole and is clickable in terminals that support links; a
`mailto:` link opens your system's default mail app. umail opens and sends
nothing, and the message stays unread.

## Attachments

- Budget 2027.pdf (application/pdf, 19.5 KB)
- photos.zip (application/zip, 600 B)
```

- **Properties:** `from`, `to`, `cc`, `reply-to`, `subject`, `date`, `message-id`,
  `in-reply-to`, plus `uid`, `folder` and `tags: [email]`. Properties the message
  does not have are left out. Addresses are lists and are shown as `Name <address>`.
  `date` is the `Date` header in your local time, written so Obsidian reads it as a
  date. The YAML is generated by a YAML library, so subjects with colons, quotes or
  `#` are quoted correctly.
- **Body:** the `text/plain` part when the message has one, otherwise the HTML part
  converted to text (scripts, styles and hidden preheader text are dropped, lists
  get bullets, links are written as `text (url)`). Nothing is downloaded from the
  web.
- **Attachments:** listed at the end with name, MIME type and size, using the same
  rule as `email list`. Their contents are not included.
- **Safe for a vault:** email is untrusted, so what Obsidian or its plugins could
  act on is escaped with a backslash: backticks and `~~` (code blocks such as
  Dataview JS), `<` (raw HTML and remote images), `[[ ]]` (links and embeds),
  `%%` (hidden comments) and `#tag`. The text stays readable, and quoted lines
  starting with `>` are left alone.
- The suggested file name is `YYYY-MM-DD Subject.md`, without characters Obsidian
  does not allow.

`--format raw` opens the original message as an `.eml` file instead.

### Saving a copy

The file is a private, read-only temporary copy that is deleted when the editor
closes. To keep it, save it somewhere else from the editor, for example in Vim
`:w ~/notes/inbox/` followed by the file name, or `:saveas path`. Details:

- The temporary directory is created with mode `0700` and the file is `0400`. It is
  deleted when the editor closes, after an error, on Ctrl-C, and when `umail`
  receives `SIGHUP` (the terminal was closed) or `SIGTERM`: the editor is stopped
  too and `umail` exits with status 128 plus the signal number. Only `SIGKILL`
  (`kill -9`) cannot be caught and leaves a `/tmp/umail-*` directory behind, which
  can be deleted by hand.
- The message is downloaded with `BODY.PEEK[]`, so reading it never marks it as
  read by itself.
- The connection to the server is closed while the editor is open and opened
  again afterwards to mark the message, so a long reading session does not hit
  the server's idle timeout.
- If the message cannot be converted to Markdown, the command stops with an error
  and suggests `--format raw`.

## 7. Write a new email

```sh
umail email new
umail email new --to ana@x.com --to bob@x.com --subject "Plans"
umail email new --to "ana@x.com, bob@x.com" --cc carol@x.com \
    --bcc dave@x.com --attach ~/docs/budget.pdf --attach photo.png
```

`--to`, `--cc`, `--bcc` and `--attach` can be repeated, and address options also
accept several addresses separated by commas (a comma inside a quoted name, such
as `"Doe, Jane" <jane@x.com>`, does not split). The editor opens a Markdown note
with the values filled in:

```markdown
---
to:
  - ana@x.com
cc: []
bcc: []
subject: Plans
attach: []
---

Write the **message** here in Markdown.
```

- `to`, `cc`, `bcc` and `attach` are lists. A single text value (`cc: carol@x.com`)
  is accepted as a list of one. At least one `to` address is required.
- Attachments are file paths (`~` is expanded); they must exist and be readable.
- The sender is the `name` and `email` of the `smtp` section.
- The message is sent as `multipart/alternative`: your Markdown as the plain text
  part and its HTML rendering as the second part (a single line break in your text
  stays a line break in the HTML). Raw HTML you type is shown as
  text, not interpreted. `Bcc` addresses are only given to the server and are
  never written in the message headers.
- If the note has a problem (a bad address, a missing file, no `to`), the editor
  opens again with your text kept and a `<!-- ERROR: ... -->` line at the top.
  Closing it without changing anything cancels.
- When the editor closes you are asked to review the message: a table in the
  style of `email list` lists the fields in this order (cc, bcc and attachments
  only when there are some), and you must answer `y` to send. The default is no,
  and there is no option to skip the question. An empty message or an unchanged
  note cancels.
- **Answering no saves a draft.** The message goes to your server's Drafts folder
  (the one marked `\Drafts`), attachments and hidden `Bcc` recipients included,
  and `Saved to Drafts. Not sent.` is printed. `umail` cannot reopen a draft, so
  finish it in another mail client. If it cannot be saved there, your text is kept
  in a local file (see below) and the path is shown. To throw a message away
  instead, close the editor without changing anything, or empty the file. Ctrl-C
  at the question sends nothing and keeps your text in a local file.

  ```
  Using mailbox mailbox.
  Sending email. Please review and confirm.

  Field        Value
  ─────────────────────────────────────────
  From         Andre Silva <andre@example.com>
  To           ana@x.com
  Cc           carol@x.com
  Bcc          dave@x.com
  Subject      Plans
  Attachments  Budget 2027.pdf (2.0 KB)

  Send this message? [y/n] (n): y

  Sending email...
  Message sent to 3 recipients.
  ```

  The colours: From is purple, To yellow, Attachments gray, Cc cyan, Bcc red and the
  subject green. While the message is being sent, `Sending email...` has a
  spinner (on a terminal; piped or redirected, it is plain text).
- If the server refuses the message, your text is saved to
  `~/.cache/umail/draft-<date>-<time>.md` (mode `0600`, in a `0700` directory;
  `$XDG_CACHE_HOME` is honoured) and the path is shown, so a long message is not
  lost. Copy it back into a new message to try again.
- No copy is saved in the Sent folder by `umail`; servers such as Gmail and Proton
  Bridge already do that for mail sent through SMTP.
- The temporary file follows the same safety rules as `email read`: a private
  directory, removed when the editor closes (also on Ctrl-C, SIGHUP and SIGTERM).

## 8. List and save attachments

```sh
umail attachment list 123
umail attachment list 123 --folder Work
```

Shows a table without borders, in the order the attachments appear in the message.
`#` is the attachment number:

```
Using mailbox mailbox.
# Name                Size  Type
1 Budget 2027.pdf  19.5 KB  application/pdf
2 photos.zip        2.9 MB  application/zip
3 notes.txt            2 B  text/plain
```

- The UID is the one shown by `umail email list`; `--folder`/`-f` defaults to
  `INBOX`.
- Sizes are those of the decoded files (what you would get when saving them), in
  powers of 1024. To know them, the whole message is downloaded, so a message with
  large attachments takes a moment.
- The message is not marked as read.
- The same rule as `email list` decides what is an attachment: a part marked as
  an attachment, or with a file name and no disposition. Inline images are not
  listed, and an attached `.eml` counts as one attachment. A part without a name is
  shown as `(unnamed)`.
- A message without attachments prints `Message 123 has no attachments.`

### Save an attachment

```sh
umail attachment save 123 "Budget 2027.pdf" ~/Downloads          # keeps its name
umail attachment save 123 "Budget 2027.pdf" ~/docs/budget.pdf    # chooses the name
umail attachment save 123 photo.jpg ~/pics --folder Work
umail attachment save 123 photo.jpg ~/pics/a.jpg --index 3       # equal names
umail attachment save 123 notes.txt ~/notes.txt --force          # overwrite
```

`NAME` is written exactly as shown by `attachment list` (quote it if it has
spaces). `TARGET` is either an existing directory, where the file is saved under
the attachment's own name, or the path of the new file, whose directory must
already exist (`~` is expanded).

- If the message has no attachment with that name, the error lists the names it
  does have.
- If several attachments share a name, nothing is saved; choose one with
  `--index N`, using the `#` number from `attachment list`.
- An existing file is never overwritten unless you pass `--force`, and a symbolic
  link at the target is never followed.
- The file is created with mode `0600` (readable only by you); change it with
  `chmod` if you need to share it.
- Names come from the email, so they are not trusted: when saving into a
  directory only the last part of a name such as `../../.bashrc` is used, and a
  name with no usable file name (`..`) needs a full file path as target.
- Like `list`, it downloads the message without marking it as read.
- Saving is only the copy: `umail` never opens or runs the file.

## 9. Forward an email

```sh
umail email forward 123 --to ana@x.com
umail email forward 123 --as-attachment
umail email forward 123 --folder Work --no-attachments
```

It works like `email new` (same editor, confirmation and options: `--to`, `--cc`,
`--bcc`, `--subject`, `--attach`), but the note is prefilled from the original
message. The recipients are left empty unless you give `--to`/`--cc`/`--bcc`:

```markdown
---
to: []
cc: []
bcc: []
subject: 'Fwd: Take a look on that'
attach: []
---

(your comment goes here)

> ---------- Forwarded message ----------
> From: Patricia Ludwig <patricia@protonmail.com>
> Date: 2026-12-10 00:42
> Subject: Take a look on that
> To: Andre <andre@example.com>
>
> Hi Andre, ...
```

- **Inline (default):** the original text is quoted with `>` below your comment. It
  is the plain text of the message, or the HTML converted to text, as in `email
  read`. The original's attachments are re-attached and shown in the confirmation
  summary; `--no-attachments` leaves them out. You can edit or delete any of the
  quoted text.
- **`--as-attachment`:** the whole original is attached as `<subject>.eml`
  (`message/rfc822`) and the body is just `See the attached message.`, which you
  can change. The original's own attachments travel inside the `.eml`.
- The subject is `Fwd: ` plus the original subject; an existing `Fwd:` or `Fw:` is
  not repeated. `--subject` replaces it.
- It is not a reply, so no `In-Reply-To` or `References` header is set, and the
  original is not marked as read, answered or forwarded.
- Closing the editor without changes cancels, so a forward with no recipient is not
  sent by accident. Everything else (the error banner for bad input, the
  confirmation that cannot be skipped, the draft saved when you answer no, no
  copy in the Sent folder, the local file after a failed send) is as in section 7.
  The re-attached files are part of a draft saved on the server but not of the
  local file; run the command again to resend.
- An attachment that cannot be decoded is skipped with a warning.

## 10. Reply to an email

```sh
umail email reply 123
umail email reply 123 --all
umail email reply 123 --no-quote --folder Work
```

It works like `email new` (same editor, confirmation and options: `--to`, `--cc`,
`--bcc`, `--subject`, `--attach`; values you pass are added to the prefilled
ones), but the note is prefilled from the original message. Write your answer at
the top, above the quoted original:

```markdown
---
to:
  - Patricia Ludwig <patricia@protonmail.com>
cc: []
bcc: []
subject: 'Re: Take a look on that'
attach: []
---

(your reply goes here)

> On 2026-12-10 00:42, Patricia Ludwig <patricia@protonmail.com> wrote:
>
> Hi Andre, ...
```

- **Who gets it:** the `Reply-To` address if the original has one, otherwise its
  `From`. If the original was sent by you, the reply goes to the people you sent it
  to. `--all` also copies everyone else on the `To` and `Cc` lines, never your own
  addresses (`smtp.email` and `imap.email`) and nobody twice. When the original has
  a `Reply-To`, the sender is reached through it and is not copied separately.
  Change any of it in the note; if the original has no usable address, `to` is
  empty. Mailing-list headers such as `List-Post` are not used.
- **Subject:** `Re: ` plus the original subject; an existing `Re:` is not
  repeated. `--subject` replaces it.
- **Quoting:** the original text (plain text, or the HTML converted to text) is
  quoted with `>` under an attribution line. `--no-quote` leaves it out. Its
  attachments are not included; use `forward` for that.
- **Threading:** `In-Reply-To` is the original's `Message-ID` and `References` is
  the original's `References` plus that ID, so mail apps show the reply in the same
  conversation. They are set from the original, not from the note. Without a
  `Message-ID` in the original, neither header is set.
- **After a successful send** the original is marked as answered and read (flags
  `\Answered` and `\Seen`). If the server refuses that, you get a warning, since
  the reply has already gone out. Answering no (a draft is saved), cancelling or a
  failed send leave the original untouched.
- Everything else (the error banner for bad input, the confirmation that cannot
  be skipped, the draft saved when you answer no, no copy in the Sent folder, the
  local file after a failed send,
  cancelling by closing the editor without changes) is as in section 7.

## 11. Work through your unread mail

```sh
umail email workflow                       # unread messages of INBOX
umail email workflow --folder Work -n 10   # at most 10 of them
```

A focus session: each unread message opens in `$EDITOR` (as `email read` shows
it), and when you close it you choose one thing to do with it. Then the next one
opens.

```
Using mailbox mailbox.

[1/3] UID 482 · Alice <alice@x.com> · Quarterly report
(r)eply  (f)orward  (m)ove  s(p)am  (d)elete  (u)nsubscribe  (s)kip  (q)uit
>
```

Type the letter and press Enter.

| Key | What happens |
|-----|--------------|
| `r` | Reply. If replying to all would reach more people, you are asked `(s)ender or (a)ll?` first (Enter: the sender). The original is quoted; recipients, subject and attachments are edited in the note. |
| `f` | Forward inline, with the original's attachments. Add the recipient under `to`. |
| `m` | Move to a folder: type any part of its name. One match moves at once; several are numbered; `?` lists them all; an empty line goes back. |
| `p` | Move to the Junk (spam) folder, without asking. |
| `d` | Move to Trash, without asking. The workflow never deletes permanently. |
| `u` | Show the unsubscribe link, as `email unsubscribe` does, and return to the same choices, so you can still delete or move the message. Nothing is opened or sent, and the message stays unread. |
| `s` | Skip to the next message. |
| `q` | End the session (Ctrl-C at the menu does the same). |

- **Moving on:** only a completed action opens the next message. If you leave a
  reply or forward unchanged, or something fails, you are back at the menu.
- **Attachments:** `r` and `f` ask `Attach file (Enter to continue):` before
  the editor opens. Type one path per line, with Tab completing names (`~` works,
  spaces need no quoting), and press Enter on an empty line when done. The files
  are listed under `attach` in the note, where you can still remove one; a forward
  keeps the original's attachments as well. Ctrl-C goes back to the menu.
- **Sending** asks for confirmation as in sections 7, 9 and 10; answering no
  saves a draft, which also counts as done.
- **Unread:** a message you act on is marked as read. One you skip, or quit on,
  stays unread and shows up again next time.
- **Which messages:** the unread ones are listed once, at the start, newest
  first. Mail arriving during the session waits for the next one. `--limit`/`-n`
  also counts the messages you skip.
- For other forward options (`--as-attachment`, `--no-attachments`), quit and use
  `umail email forward` with the UID shown above the menu.

## Logging

Only results and errors are printed by default. For diagnostics (which config
file is used, the connection steps, the number of folders found), set the
logging level:

```sh
UMAIL_LOGGING_LEVEL=DEBUG umail folder list
```

Accepted values are the standard level names (`DEBUG`, `INFO`, `WARNING`,
`ERROR`, `CRITICAL`, in any case) or a number. Passwords and the output of the
password command are never logged.

## Test and build locally

Everything below runs from a clone of the repository, with Python 3.14 or newer
and [Poetry](https://python-poetry.org/) installed.

```sh
git clone <repository-url> umail
cd umail
poetry install                 # the app and the development tools
```

**Run the tests.** The suite never touches a real mail server or your settings
file; it runs in a few seconds.

```sh
poetry run poe test            # the tests only
poetry run poe check           # lint, types, security scan and the tests with coverage
poetry run poe coverage        # tests, coverage report and the thresholds
```

Coverage counts lines and branches (both sides of every `if`, loop and
`except`) and the two are checked apart: `poe check` fails if lines are under
95% or branches under 92% (`scripts/check_coverage.py`). Raise the numbers there
as the tests improve, never lower them to get a change through.

**Build the package.** This creates a wheel and a source archive in `dist/`:

```sh
poetry build
```

**Try the built package** in a clean environment, as a user would install it:

```sh
python3 -m venv /tmp/umail-try
/tmp/umail-try/bin/pip install dist/umail-0.2.0-py3-none-any.whl
/tmp/umail-try/bin/umail --help
```

The same wheel can be installed for everyday use with
`pipx install dist/umail-0.2.0-py3-none-any.whl`, which puts `umail` on your
`PATH` (create the settings file with `umail config init`, as in section 1).

## Development

```sh
poetry run poe check     # ruff, mypy, basedpyright, bandit and pytest
poetry run poe test      # just the tests
poetry run poe format    # format with ruff
```

### Architecture

Every command is split in three layers, and `tests/test_architecture.py` fails
if a rule is broken:

| Layer | Where | Does | Never |
| --- | --- | --- | --- |
| Command | `<group>/<command>/command.py` | validates arguments, calls services in the required order, calls views, asks for confirmations | speaks IMAP/SMTP, builds output |
| Service | `services/` | the mailbox actions (search, delete, move, create a folder, send, ...) over the IMAP/SMTP libraries; returns immutable DTOs | prints, prompts, imports `typer`/`rich` |
| View | `views/` | shows a DTO (a pure `render_*` plus a printing `show_*`) | decides anything, calls a service |

- `models.py` holds the frozen DTOs (collections are tuples).
- Services raise the errors of `errors.py` (`NotFound`, `Refused`, ...); the
  `@handled` decorator of `boundary.py` is the one place that prints
  `Error: ...` and exits with 1. Put it on every command function.
- Services get their connections and the cached passwords from
  `services/container.py`; a command reaches them with
  `cast(AppContext, ctx.obj).services()`. The `password_command` runs at most
  once per command and the configuration is read on first use.
- Actions that need a confirmation are two calls: `plan_*` (changes nothing,
  returns a plan DTO), then, after the view and the prompt, the action itself
  with that plan. Prompts go through `prompts.confirm`.
- The editor flow shared by `email new`, `forward` and `reply` is
  `email/compose_flow.py`. The options `email list` and `email search` have in
  common (sorting, dates, limit) are defined once in `email/options.py`.
- Below the services, `imap/` talks to the server: `client.py` (connection and
  folders), `messages.py` (listing, sorting, moving, deleting), `content_search.py`
  (the scan behind `email search`) and `locate.py` (finding the real folders of a
  message listed in All Mail). `search/` is pure: `query.py` parses and matches a
  search term, `haystack.py` extracts the text of a message to match it against.

To add a command: a service method and its DTO, a view, the command (with
`register(app)`) and tests: a fake service for the command, fake connections for
the service, DTOs for the view. See `src/umail/folder/` for an example.

### Releases

Every push to `main` (a merged pull request) runs `.github/workflows/release.yml`:
it runs `poetry run poe check`, picks the next version, builds the wheel and
the source archive, and creates a GitHub Release `vX.Y.Z` with both attached and
generated notes. If the check fails, nothing is released.

The version is `pyproject.toml`'s major and minor with the next free patch: while
the file says `0.1.0`, the merges release `0.1.0`, `0.1.1`, `0.1.2`, and so on
(`scripts/next_version.py` reads the existing `v*` tags). To start a new line,
raise the version in `pyproject.toml` (`0.2.0`, `1.0.0`) in a pull request. The
patch is set at build time, so `pyproject.toml` keeps the base version, and a
clone reports it in `umail version`; an installed release reports its own.

Install a release with `pipx install` and the URL of its wheel (see
[Install](#install)).

### Golden output tests

`tests/golden/` runs every command through the real CLI with only the IMAP,
SMTP and editor functions faked, and compares stdout, stderr and the exit code
with `tests/golden/expected/*.txt`. A difference there means what the program
says changed. If the change is intended, regenerate the files and review the diff:

```sh
UMAIL_UPDATE_GOLDEN=1 poetry run pytest tests/golden
```

**Tests do not check the layout.** Colours, alignment, table rules and borders,
column widths and blank lines are presentation, and are free to change. The
golden files, and the tests of views and commands, compare only the text, in
order, with runs of blanks collapsed and blank and rule-only lines dropped
(`content()` in `tests/helpers.py`). When you add a test for output, use it and
assert on what is said, not on how it is arranged.

## License

umail is released under the [MIT License](LICENSE): you can use, copy, modify
and distribute it, as long as the copyright notice and the license text are kept.
It comes with no warranty.
