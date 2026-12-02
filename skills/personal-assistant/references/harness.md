# Where it runs

| Where | What it can do |
|---|---|
| Codex, or another agent program that has an unattended mode, on the owner's computer, with the runner | waits for answers, sends at most two reminders, reports the result. The owner's turn reads only the Turbo Notify tools, so a calendar is reachable only in a session. Needs the computer on and the agent program signed in |
| A server or container, harness `api` | the same, with a model reached over HTTP. The owner gives their free times in the request |
| A chat app that does not run in the background | in session only: follow [tick.md](tick.md) while the app is open. Nothing happens when it is closed |
| ChatGPT | not this skill. Use `run-whatsapp-errands`: the person approves each message and comes back to read the answer |

The harness names, the install commands and the limits of each agent program are in the `harness-*.md` files of the virtual-attendant skill. The assistant uses the same runner and the same service.

## Start the runner

```
export TURBO_NOTIFY_API_KEY=tn_live_...
tn_assist run --harness <the name of your agent program, or api>
```

Each model turn runs in a fresh process in an empty folder. The turn that writes to the other person has no tools and no key. The owner's turn gets only the read tools of Turbo Notify. Idle cycles cost no model tokens.

## As a service

`tn_assist service install --harness <the name of your agent program>` makes it start at login and move to a newer installed copy of the skill by itself, as it does for the virtual attendant. `tn_assist service status` and `tn_assist doctor` say what is running. The details and the limits (the computer sleeping, Linux sessions, Windows) are the attendant's: see its reference for the same harness.

## Other servers

A calendar or another MCP server can inform the owner's request in a session: read it, then put the free times on the card. Creating or changing something in another system is a separate step that only the owner confirms in their chat, and never happens in the turn that writes to the other person.
