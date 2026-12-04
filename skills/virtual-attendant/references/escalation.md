# Hand-off, takeover and resuming

## When the assistant escalates

The knowledge does not answer a question about a price, stock, a deadline, a promise, a commitment or a policy of something the business does, the customer asks for a person, is upset or hostile, the customer insists on something unrelated to the business after you said what the business does, brings up a payment problem, a refund or exchange, a complaint or a legal matter (or asks the assistant to promise or confirm something in writing), two replies in a row did not get the customer closer to what they need, or the message is a file with no text that cannot be read. The decision carries `escalate`; the helper does the rest:

- the customer gets one message saying a person was called (in their language, from the decision or a default). In assisted mode that message is a draft too: the customer receives nothing until someone approves it;
- the conversation waits for a person (state `handoff`), and **the assistant keeps serving it** until that person writes: it answers the next messages, other questions included, decides and promises nothing about the matter handed over, never sends the same sentence twice, and opens no second call;
- the administrators hear that a waiting customer wrote again, with the words and the answer, at most every 10 minutes;
- the administrators and the number's chat with itself receive one notice with the reason, a short summary and the last message;
- after four hours without action, one reminder.

## When it says nothing

A message plainly unrelated to what the business does (a wrong number, a service of another kind, an unexpected story or offer) is answered by the assistant itself: what the business does, that this is not something it handles, and whether it can help with the business. A person is called only if the customer insists. Something within the business that the knowledge does not answer still goes to a person.

A message that is only a link, or advertising or forwarded content that asks nothing, is not handed over at first: the assistant asks once how it can help, and calls a person if the next message still asks nothing the business handles.

A customer whose new message only closes the conversation (a thank you, an "ok", a thumbs up) is not answered and is not handed to a person: the assistant stays active for their next message. The decision carries `no_reply_needed` for that, and the helper checks the customer's words before it agrees ([contact-turn.md](contact-turn.md)). A `reply` of null without the flag still hands the customer over, and so does the flag on a message that is more than a thanks.

A goodbye that says more than a thanks ("nothing else, I'll wait, see you") gets one short goodbye with no question and no offer, also while a person is awaited, and calls nobody. A message that also reports a problem or brings up a payment, a refund or exchange, a complaint, a cancellation or a legal matter is not a goodbye, even when it ends with one: follow the other rules for it. If the assistant instead marks a goodbye as needing no answer, the helper stays silent only when its words are all on its short list of closings (such as "thanks, bye"). Otherwise the customer gets a short fixed line saying the team was told (a person is called first when none was), which asks for nothing unless the message has a question mark.

## Takeover by the phone

Any message that a person writes to a customer from the connected phone or WhatsApp Web pauses the assistant for that customer (state `paused`). It stays paused until someone resumes it. There is no automatic resume.

## Giving it back by itself

If `auto_resume_after_minutes` is set in `memory-policy.json` (off by default, minimum 5), a conversation that a person took over comes back to the assistant after that many minutes without a message from a person, and the administrators and the number's own chat get one notice. It never applies to an administrator's pause, to a conversation still waiting for a person (state handoff) or to a customer who asked to stop. `tn_assist reminders` does it, together with the escalation reminders.

## What stops the assistant

A person writing from the connected phone or WhatsApp Web, a person answering with their own words from the console, `/assumir`, a pause, an opt-out, and the reply limits. While a customer waits, a reply limit or a message loop makes the assistant quiet without closing the call.

## Resuming answers what was left

Giving a conversation back (by command or by the automatic return) queues an answer to the customer's messages that nobody answered, when they are no older than 24 hours. A customer who had asked to stop is not written to until they write.

## Who can hand it back

An administrator (`/devolver` from their number) or an attendant (`/devolver` in the number's chat with itself). Never the customer, never you. Give it back by the position shown in `/fila` or by the customer's number, one or several at once; `/devolver todos` (administrators) gives back everyone waiting for a person. For one conversation the person may add what the assistant should do ([admin-console.md](admin-console.md), "Guiding the assistant on a hand-back"): `/devolver 1 ofereça entrega na quinta`. In English the commands are `/handback`, `/queue` and `/handback all` ([admin-console.md](admin-console.md)). The reminder is sent only while the conversation still waits: not after a person takes it or it is paused.

## Customers who asked to stop

A customer who asks to stop receiving messages is marked `do_not_contact` and gets one confirmation. After that the assistant stays silent, and neither a takeover, a pause nor `/devolver` by an attendant changes it. Only an administrator, with a confirmation code, can undo it. Drafts prepared before the request are discarded.

## Loops and abuse

Two near-identical long messages in a row from the same number look like an automatic reply: the customer is paused and the administrators are told. A customer who receives more than the allowed replies per hour or per day is paused the same way (the numbers are in `/politica`).

## Plan and quota refusals

If the platform refuses a send for quota, plan or connection reasons, do not retry. An answer to a customer that will never be delivered is not counted as said: the conversation waits for a person and the notice names the customer and the cause (the runner does it; in a session run `tn_assist undelivered`, [tick.md](tick.md)). `tn_assist report-failure` tells the administrators once per cause and billing cycle about the other refusals.
