# Setup

Run this once per number, in a conversation with the person who owns it. Talk to them in their language, one question at a time, short.

## 1. Check what is needed

1. Call `list_numbers`. If the tool is missing or refused, the Turbo Notify server is not connected or the key lacks permissions. Use the API key template **AI agent (MCP)**, and stop until it works.
2. Run `python3 --version`: 3.9 or newer.
3. Say in one sentence what is about to happen: the person asks for an errand in their own WhatsApp chat with themselves, the assistant proposes a card, and nothing leaves until they approve.

## 2. Ask

- The name to put in the first message ("the assistant of ...").
- Portuguese (`pt`) or English (`en`) for the texts the assistant writes to the owner.
- Which number. Show the result of `list_numbers` and let them choose. Keep the number's `id` (`num_...`) and its digits. This must be the owner's own WhatsApp number, and it must not already run the virtual attendant: one number runs one of the two skills, and the helper only refuses the second inside the same workspace folder.

## 3. Find the organization id

Only events carry it. Call `list_events` with `limit` 1 and the chosen `number_id`. If there is none, call `send_text` to the connected number itself with "Setting up the assistant", wait a few seconds and call `list_events` again. Say what you did. If there is still no event after a minute, ask the person to write one message to the number from another phone and try again.

## 4. Create the workspace

Choose a folder, by default `~/.turbo-notify/assistant`, and tell the person where it is. Then:

```
export TN_ASSIST_BASE=~/.turbo-notify/assistant
export TN_ASSIST_ORG=org_...
export TN_ASSIST_NUMBER=num_...
tn_assist init --profile assistant --connected <digits> --owner "<name>" --lang <pt|en> --harness <your agent program>
tn_assist cursor --from-page <the file with the list_events result of step 3>
```

The cursor step keeps old messages from being read as new. If the variables do not persist between commands, pass `--base`, `--org` and `--number` before the subcommand. To run `tn_assist` many times, define a shell function (`tn_assist() { python3 <folder>/scripts/tn_assist "$@"; }`), not a variable that holds the command: zsh does not split it into words. `tn_assist init --help` lists the harness names; a chat app that does not run in the background uses its own, and `api` is for a server.

## 5. Tell the owner how it works

Read them [errands.md](errands.md) in your own words: they write what they need in their own chat with themselves ("message yourself"), read the card, send `/ok <code>`, and approve each message with `/send <n>`. Tell them to write the other person's number with the country code (a number without it is not accepted). Say that anything they type in the other person's chat stops the assistant for that errand until they send `/continue <n>`. Give them the status of the limits: at most 5 open errands and 5 new chats a day, no first message between 22:00 and 07:00.

## 6. How long the text of a message is kept

Call `get_usage` and tell the owner in plain words: the text of a received message stays readable for `content_retention_hours` hours, the account can choose up to `content_retention_max_hours`, and the page to change it is `content_retention_settings_url`. The assistant needs the text of what it must answer, so a runner that is stopped for longer than that loses it.

## 7. First run

Ask the owner to write `/help` in their chat with themselves. Run one cycle ([tick.md](tick.md)): the answer arrives in that chat. Then a first small errand with a person they trust, at level 1.

## 8. Keep it running and check

Choose how with [harness.md](harness.md). Finish with `tn_assist doctor`: read its `lines` to the person and solve each item marked as missing.
