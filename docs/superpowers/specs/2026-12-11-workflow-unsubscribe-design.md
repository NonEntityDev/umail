# Unsubscribe in `umail email workflow`: design

## Intent
Offer the unsubscribe link while going through unread mail, then let the person
still delete, move or otherwise act on the same message.

## Goals
- `(u)nsubscribe` in the workflow menu, for every message.
- Show what `umail email unsubscribe` shows for that message.
- Then show the menu again for the same message.
- It is not an action on the message: the message stays unread.
- No link, or a message that cannot be searched: say so and show the menu.

## Non-goals
Opening the link, sending anything, showing the key only on some messages.

## Approaches
One shared flow, `email/unsubscribe_flow.py`, used by the command and the
workflow (chosen). Commands may not import each other, and repeating the lookup
in the workflow would let the two drift apart.
