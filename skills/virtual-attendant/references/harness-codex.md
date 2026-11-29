# Codex

Codex can run the attendant **unattended** (recommended) or in session in assisted mode only.

## Install and keep it current

```
codex plugin marketplace add turbo-notify/agent-skills
codex plugin add turbo-notify@turbo-notify
```

Codex does not update plugins on its own. Each cycle checks the version and tells the administrators when a new one exists; to update, run:

```
codex plugin marketplace upgrade
codex plugin add turbo-notify@turbo-notify
```

## Connect Turbo Notify

The plugin already declares the server (`.mcp.json`). Check it with `codex mcp list` and sign in with `codex mcp login turbo-notify`. The unattended mode below uses an API key instead.

## Unattended (recommended)

```
export TURBO_NOTIFY_API_KEY=tn_live_…
export TN_ASSIST_BASE=~/.turbo-notify/attendant TN_ASSIST_ORG=org_… TN_ASSIST_NUMBER=num_…
python3 <skill folder>/scripts/tn_assist run --harness codex
```

- Needs: Codex logged in on this machine, Python 3.9 or newer, the computer on and online.
- Each model turn runs in a fresh `codex exec` process in a read-only sandbox, with no shell, no connectors and no plugins, in an empty folder, and with a **private copy of the Codex home that holds only the login**. This matters: Codex still reads the `AGENTS.md` of its home when it is asked to ignore user configuration, so a customer's process would otherwise see your personal instructions.
- A customer's process has no tools and no key. An administrator's process gets only the read tools of Turbo Notify.
- Idle cycles cost no model tokens. Interval, logs and stopping work as in [harness-claude-code.md](harness-claude-code.md).

## As a service (recommended)

On macOS and Linux one command makes the attendant start at login, restart when it ends and move to a newer version of the skill by itself. In a terminal where the two `export` lines above (the key and the workspace) are set:

```
python3 <skill folder>/scripts/tn_assist service install --harness codex
python3 <skill folder>/scripts/tn_assist service status
python3 <skill folder>/scripts/tn_assist doctor
```

- The key is kept in a file only you can read, inside the data folder (`service/<num_…>/`). It is not written to the service definition or to a log.
- At every start the service runs the newest installed copy of the skill: the folder you installed from and the folders where your agent programs keep installed plugins.
- `--keep-awake` (macOS) keeps the computer from sleeping on its own while the attendant runs on mains power. Closing the lid of a laptop still puts it to sleep, and a computer that sleeps stops answering. Ask the person before using it.
- `--interval <seconds>` and `--model <model>` work as with `run`. To change them, run `service install` again.
- On Linux the service belongs to your login session. To keep it running after you log out, an administrator of the machine runs `loginctl enable-linger <user>`.
- `service uninstall` removes the service and the stored key. Windows is not supported: run the command of the previous section.

## In session

Codex cannot give a conversation with no tools, so work in **assisted mode only**: every answer is a draft that a person approves. Follow [tick.md](tick.md) and [contact-turn.md](contact-turn.md), one customer at a time, and say this limit to the person who set it up.

## What it cannot do

It does not run when the computer is off or Codex is not logged in.
