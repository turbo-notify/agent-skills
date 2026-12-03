# Updates

The skill checks its own version on every cycle (`tn_assist version-check --announce`, cached for an hour, or ten minutes after a failed check). When a newer version exists, the administrators get one message with the installed and new versions and the exact command for the harness. A failed check says nothing and never stops service.

## Commands, by harness

| Harness | Update |
|---|---|
| Claude Code | `claude plugin marketplace update turbo-notify`, then `claude plugin update turbo-notify@turbo-notify`, then restart. With auto-update on for the marketplace (`/plugin`, Marketplaces tab, Enable auto-update), it happens by itself when Claude Code starts. |
| Claude Desktop or Cowork | The marketplace syncs from the repository; Claude's documentation describes no manual update button, so if the new version does not show up, remove the `turbo-notify` marketplace on the Plugins page and add it again. A plugin uploaded by hand as a file does not update; install it from the marketplace instead. |
| Codex | `codex plugin marketplace upgrade`, then `codex plugin add turbo-notify@turbo-notify`. |
| Antigravity | `agy plugin install https://github.com/turbo-notify/agent-skills` again, over the installed one. |
| Any of the above, from 1.6.3 | `python3 <folder of the skill>/scripts/tn_assist update`. The notice carries the exact command when this helper can do the update for the copy that is running. |

### `tn_assist update`

One command, whatever the client, and it never depends on which agent program runs it. What it does follows from where the running copy lives:

- **A git folder** (the install from a clone): fetches the release tags of the folder's `origin` and moves the folder to the newest release of the same major version (a folder on a branch fast-forwards the branch instead). `--track v1.6.3` follows that release. If tracked files were changed by hand it stops and names them; `--discard-local-changes` throws those changes away. Nothing is thrown away or moved until every check has passed, and a folder on a commit of its own, or ahead of the newest release, is left alone unless you name a release with `--track` and add `--discard-local-changes`.
- **A plugin installed by an agent program's command line** (the copy lives in that program's plugin folder): runs that program's own documented update commands, the ones in the table above, and reports the version that is installed afterwards. A program that loads plugins when it starts needs a restart, and the answer says so.
- **Anything else** (a client with no plugin command line, or a copy made by hand): changes nothing and prints the step of each client.

It needs no workspace, runs nothing from the new copy and is never run by the skill itself: a person types it, so a new version never reaches a running attendant unasked. Its answer says `from`, `to` and whether anything moved. A running service moves into the new copy by itself at the end of its cycle.

Versions before 1.6.3 do not have this command. For a clone on one of them, the first move is by hand: `git -C <folder> fetch --tags --force` and `git -C <folder> checkout v1` (if you changed files there, `git -C <folder> checkout -- .` first). For a plugin, use the command of the table. From 1.6.3 on, the notice carries the command.

## A running service

A service installed with `tn_assist service install` looks for a newer installed copy after each cycle and restarts into it, so updating the plugin (or the folder the service was installed from) is enough. `tn_assist service status` shows the running version and the newest installed one.

A runner started by hand in a terminal keeps the old version until you stop it and start it again.

## After an update

Run `tn_assist migrate`. If the new version needs a newer workspace layout, it makes a backup in `backup/` first, migrates, and puts everything back if a step fails. Running it again changes nothing. A workspace written by a newer version is left alone, with a message: update the skill instead.

Never edit the files of the installed skill. Local changes are lost on update; the policy and the knowledge in the workspace are yours and are kept.
