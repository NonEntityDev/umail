# Unsubscribe flag design

## Intent
Show, in the message table, which emails can be unsubscribed from. This is the
first of the unsubscribe features.

## Goals
- A `Flags` column right after `UID` in the message table, values centered.
- The flag `U` on messages that have a non-empty `List-Unsubscribe` header.
- The same in `email list`, `email search` and the table `email delete` shows
  before asking for confirmation.

## Non-goals
- Looking for links in the HTML body.
- Telling marketing apart from other mail with the header: GitHub
  notifications and mailing list posts get `U` too.
- Showing the link or unsubscribing.
- Other flags.

## Anti-goals
No extra IMAP requests, no body downloads, nothing marked as read.

## Constraints
- `--output uid` is unchanged.
- `U` is gray on read messages, like the rest of the row.
- The header name is matched ignoring case. A header with only blanks does not
  count.
- The value of the header is not validated and not followed.

## Approaches
1. **Add `LIST-UNSUBSCRIBE` to the header fetch both commands share (chosen):**
   no extra round trips.
2. A separate request, or IMAP `SEARCH HEADER`, for the flag: more requests for
   the same answer. Rejected.
