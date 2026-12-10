# `umail email unsubscribe` design

## Intent
Find the unsubscribe link of one message and show it as a clickable link, so
the person can open it themselves.

## Goals
- `umail email unsubscribe UID [--folder/-f FOLDER]`, folder `INBOX` by default.
- Show the mailbox, the sender, the subject and the link or links.
- Look at the `List-Unsubscribe` header first; look at the body only if the
  header has no usable link.
- Header: show every web (`http`, `https`) and `mailto:` link.
- Body: show the single best match, labelled as a guess. English and
  Portuguese wording, in HTML links, or next to a URL in a plain-text part.
- Print the full address and make it clickable.
- Nothing found: say so and exit 0.

## Non-goals
Unsubscribing, opening a browser, sending mail, one-click POST, several UIDs,
other languages.

## Anti-goals
Never open, fetch or send anything. Never mark the message as read. Never let
message text send control characters to the terminal.

## Constraints
- Only `http`, `https` and `mailto` addresses; an address with whitespace or
  control characters is rejected (whitespace from header folding inside `<...>`
  is removed first, as RFC 2369 says).
- The `U` flag is unchanged: it reflects the header only.

## Approaches
1. **A pure module that finds the links in the fetched message (chosen):**
   reuses the existing fetch, testable without a server, and leaves room to act
   on the links later.
2. Fetch only the header and, when needed, the HTML part: less to download for
   one message, much more IMAP parsing. Rejected.
