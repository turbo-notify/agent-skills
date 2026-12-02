# One cycle

Run this to catch up with the number. In a session it runs every minute or so; with the runner it runs by itself (see [harness.md](harness.md)). Each step is one command; read its JSON before the next.

## 1. Fetch the new events

1. `tn_assist cursor` gives `params`.
2. Call `list_events` with `event_types` = `message.received`, `message.replied`, `message.sent`, `number_id` = the bound `num_...` and those params. Save the raw result to `page1.json`.
3. `tn_assist fetch-plan --page page1.json`. If `done` is false, fetch again with the returned `params`, save `page2.json`, and run `fetch-plan` with every page so far. Never stop at one full page.
4. `tn_assist ingest --file page1.json --file page2.json`. Carry out the `deliveries` it returns: send each one, then run `tn_assist delivered --key <idempotency_key>`.

## 2. Work through the queue

Repeat `tn_assist next` until `item` is null (the kinds follow the profile: `owner` and `errand`). For each item:

1. **Hydrate.** For each event in `item.hydrate`, with the message id at the same position of `item.message_ids`, call `get_message` and run `tn_assist set-text --item <id> --event <event> --file <text file>` (`--unreadable` when the id is null). The file holds the message text and nothing else, not the whole answer of the tool. A text is stored once: a second `set-text` for the same event changes nothing.
2. If the item has `on_hold` set, the errand is closed, paused or waiting for the owner and there is nothing to decide: store the text with `set-text` as above, then run `tn_assist complete --item <id>` and go to the next item.
3. By `item.kind`:
   - `owner`: `tn_assist run-console --item <id>`. Commands run without a model. If `needs_model` is true, there is free text: `tn_assist pack --item <id>`, answer the pack as the owner turn (the format is in the pack), save the answer and run `tn_assist apply --item <id> --decision-file <file>`.
   - `errand`: `tn_assist pack --item <id>`. Decide in a fresh context that holds only that pack and no tools, save the answer and run `tn_assist apply`.
4. Carry out every delivery that `apply` or `run-console` returned, in order: `send_text` with `number` = `+` and `to`, `text`, `idempotency_key` and `number_alias` = the `num_...`. If a delivery has `not_before`, send it only after that time. Do not edit, skip or add one. After every `send_text`, run `tn_assist delivered --key <idempotency_key>`: a delivery stays queued until then (so a crash loses nothing and the same key is never sent twice), and an errand moves on only then.
5. If a delivery is refused for pacing, wait the "Retry after" seconds and send the same delivery again with the same `idempotency_key`. If it is refused for good, run `tn_assist delivered --key <idempotency_key> --refused <the error code>` and carry out the delivery it returns: the owner is told and the errand waits for them.

## 3. The clock

`tn_assist reminders` runs the follow-ups (a reminder to an errand's person, a silence, a deadline) and returns the messages that were held for the morning and may leave now. Carry out its deliveries (send each one, then run `tn_assist delivered --key <idempotency_key>`: until then it is handed out again), and run `tn_assist next` again, because a reminder is queued as a turn of the errand. A message the owner released at night waits for 07:00, and only this command hands it out then: in a session, run it every cycle.

## 4. Housekeeping

Once a day: `tn_assist purge` (conversations and finished cards past the retention window) and, after an update, `tn_assist migrate`. `tn_assist version-check --announce` tells the owner about a new version once.

## Timing

Run a cycle every 20 to 60 seconds, and never leave more than 10 minutes between cycles: the platform deletes message text after a period that depends on the account.

## What you must not do here

- Do not call `get_message` for anything but the ids the item lists, and do not read other chats to "get context".
- Do not answer an item whose `kind` you do not know. Leave it leased; it comes back.
- An item you cannot handle (a text you cannot read, a decision the helper keeps refusing) blocks the ones behind it. Close it with `tn_assist complete --item <id>` and tell the owner what you could not do.
- Do not answer for the owner when an errand is on hold: the helper already told them.
