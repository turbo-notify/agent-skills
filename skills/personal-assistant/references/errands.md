# How an errand works

An errand is one goal with one named person, approved by the owner before anything is sent.

## The card

The owner writes what they need in their chat with themselves. The helper turns it into a card and sends it back for approval. The card says:

- the **goal**, in one sentence, and **who** to talk to (name and number with the country code, shown as the helper will use it: read the number back before you approve);
- what the assistant **may say**, what it **may accept**, and what it **never** does (a payment, a document, a call, a contract);
- a sensitive value the owner wants shared (for example a date of birth for a clinic), by exact value and with the reason: nothing else of that kind ever leaves;
- the **deadline** (at most 30 days, 7 by default) and how long to wait before a reminder (24 hours by default, at most two reminders);
- the **level**.

The owner approves with `/ok <code>` typed in their own chat (the code is on the card and expires after 24 hours). A card that is not approved sends nothing.

## Levels

| Level | What happens |
|---|---|
| 0 | the assistant writes a draft and the owner sends it from the other person's chat; that send pauses the errand, so give it back with `/continue <n>` before the next draft |
| 1 (default) | each message leaves only after the owner types `/send <n>` |
| 2 | after the first message, which the owner always approves, the assistant answers on its own inside the card, up to 10 messages per errand in all (the first and the reminders count). Not allowed when the card mentions money, a document or a secret |

## States

waiting for `/ok`, approved, my turn to answer, waiting for an answer, waiting for the owner, paused, done, canceled, expired, failed. `/errands` lists them.

## When it goes back to the owner

The assistant stops and tells the owner in their chat when the other side asks for money, a document, a password or code, a call, a contract or anything the card does not cover, when its own message would break the card (the helper refuses it and says why), when a message cannot be delivered, and when nobody answers after two reminders. The owner decides with `/continue <n>` and what to do next, or `/cancel <n>`. When the deadline passes the errand ends as expired and the owner is told; to try again, ask for a new errand.

## Limits that the helper enforces

At most 5 open errands and 5 new chats a day, one open errand per person, and nothing leaves between 22:00 and 07:00 on the clock of the machine that runs the assistant (on a server, the server's clock): no first message, no reminder, and a message the owner releases at night, a reply included, waits and leaves at 07:00 on the first cycle after that, and no message to anyone but the errand's person. The owner can lower the limits in the workspace's `config.json` (`errand_max_open`, `errand_max_first_contacts`), never raise them.

## What the first message says

One line saying it is the assistant of the owner, by name, writing on their behalf. The owner can switch the line off with `/intro off`; the assistant still never claims to be the person, and says it is an assistant if asked.
