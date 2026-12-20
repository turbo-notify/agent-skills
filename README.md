# WhatsApp skills for AI agents, with Turbo Notify

Use your own WhatsApp number from your AI agent: summarize your chats and plan your day, run errands for you (book an
appointment, ask someone a question, follow up and bring the answer back), and run a virtual attendant that answers your
customers. Works with Claude Code, Claude Desktop and Cowork, Codex and the Antigravity CLI, and with any agent that
reads the Agent Skills format. The Turbo Notify MCP server ([docs](https://docs.turbonotify.com/en/agents/mcp-server/))
connects the agent to your number.

In ChatGPT, the tools are in the plugin directory: search for Turbo Notify under Plugins, install it and sign in
([guide](https://docs.turbonotify.com/en/agents/chatgpt/)). ChatGPT gets the tools and the chat skills: summaries and
plans, and (from version 1.6.0, once the directory has it) errands you approve message by message. The personal assistant that waits for answers and the virtual attendant
run on your computer in Claude Code or Codex, or on a server.

## Skills

| Skill | What it does |
|---|---|
| `summarize-whatsapp` | Summarizes your WhatsApp chats and groups into who is waiting for a reply, money and deadlines, changes of plans and group news. It only reads. If your assistant can schedule tasks, it can set the summary once or twice a day, after you confirm that the run cannot act on your account. |
| `run-whatsapp-errands` | Runs an errand for you on WhatsApp from your own number: book an appointment, ask a question, follow up. You approve each message and come back to read the answer. Works in a chat with no helper, ChatGPT included. |
| `personal-assistant` | The same errands, on their own: it writes to the one person you name, waits for the answer, reminds twice at most and tells you the result in your own chat with yourself. You approve the errand and, by default, each message. Runs with the helper in Claude Code, Codex or on a server. |
| `virtual-attendant` | Serves a business's customers on WhatsApp: answers in the customer's language, remembers each customer, calls a person when it should, and takes commands from administrators and attendants on WhatsApp itself. |

Customer guides (Portuguese and English): [WhatsApp virtual attendant](https://docs.turbonotify.com/en/guides/virtual-attendant/),
[personal assistant](https://docs.turbonotify.com/en/guides/personal-assistant/),
[Agent skills](https://docs.turbonotify.com/en/agents/skills/) and
[AI agents](https://docs.turbonotify.com/en/agents/overview/), with one page per agent.

## Install

| Agent | Commands |
|---|---|
| Claude Code | `claude plugin marketplace add turbo-notify/agent-skills` then `claude plugin install turbo-notify@turbo-notify` |
| Claude Desktop and Cowork | Customize, Plugins, Add, Add marketplace, Add from a repository: `turbo-notify/agent-skills`; then Discover, `turbo-notify`, Add |
| Codex | `codex plugin marketplace add turbo-notify/agent-skills` then `codex plugin add turbo-notify@turbo-notify` |
| Antigravity | `agy plugin install https://github.com/turbo-notify/agent-skills` |
| Gemini CLI | `gemini extensions install https://github.com/turbo-notify/agent-skills` (the connection to the tools only; we have not run the Gemini CLI, and the virtual attendant is not included) |
| Hermes Agent | `hermes skills install turbo-notify/agent-skills/skills/virtual-attendant`, then add the MCP server `https://mcp.turbonotify.com` in Hermes (not run end to end) |
| OpenCode | `npx skills add turbo-notify/agent-skills -a opencode` (project folder `.agents/skills/`, or `-g` for `~/.config/opencode/skills/`), then `opencode mcp add --global --url https://mcp.turbonotify.com turbo-notify` and `opencode mcp auth turbo-notify` to sign in (only the MCP sign-in and a `list_numbers` call were run; the skill install and the attendant were not run in OpenCode). Guide: [Turbo Notify in OpenCode](https://docs.turbonotify.com/en/agents/opencode/) |
| Cline | Add the MCP server `https://mcp.turbonotify.com` to `cline_mcp_settings.json` (steps for the editor and the CLI in [`llms-install.md`](llms-install.md); checked with the CLI, the editor steps were not run) |
| Other agents that read the Agent Skills format (for example Cursor and Copilot; not tested by us) | `npx skills add turbo-notify/agent-skills`, then add the MCP server `https://mcp.turbonotify.com` in that agent's own settings |

The unattended runner exists for Claude Code and Codex only. In the other agents the attendant runs in
assisted mode: a session you keep open, where a person approves each draft.

The plugin rows above already declare the Turbo Notify MCP server (`https://mcp.turbonotify.com`), so
there is nothing to add. Sign in with your Turbo Notify account the first time the agent uses it (Claude Code:
`/mcp`; Codex: `codex mcp login turbo-notify`; Antigravity: Agent settings, Customizations, Authenticate next to the server), then ask it to "set up the
Turbo Notify virtual attendant". No account yet? Create one at https://dashboard.turbonotify.com/auth/signup?locale=en. For anything
that runs alone, use an API key instead (see the guide for your agent in `skills/virtual-attendant/references/`).

## Update

The skill checks its version on every cycle and messages the administrators when a new one exists,
with the command for the agent in use. After the update,
a running service moves to the new version by itself. A runner you started in a terminal keeps the old version until you stop it and start it again.

| Agent | Command |
|---|---|
| Claude Code | `claude plugin marketplace update turbo-notify` then `claude plugin update turbo-notify@turbo-notify` |
| Claude Desktop and Cowork | The marketplace syncs from the repository; if a new version does not show up, remove the marketplace and add it again |
| Codex | `codex plugin marketplace upgrade` then `codex plugin add turbo-notify@turbo-notify` |
| Antigravity | Run the install command again |
| Gemini CLI | `gemini extensions update turbo-notify` |
| Any client, from 1.6.3 | `python3 <folder of the skill>/scripts/tn_assist update` (the notice carries the exact command). It updates the copy the way it was installed: a cloned git folder is moved to the newest release (`--track v1.6.3` picks one, `--discard-local-changes` drops files you changed by hand), and a Claude Code or Codex plugin gets that program's own update commands. For any other client it prints the step above. Before 1.6.3: `git -C <folder> fetch --tags --force && git -C <folder> checkout v1` for a clone, the commands above for the rest |

## What it reaches

- The Turbo Notify MCP server at `https://mcp.turbonotify.com`, which the plugin declares in `.mcp.json`, `mcp.json` and `mcp_config.json` (one file for each family of agents; none holds a key or a header). You sign in with your account, or you connect your own with an API key. It runs with your account or API key permissions.
- One folder on your computer (by default `~/.turbo-notify/attendant`) holding, for each customer, the conversation (kept 90 days by default, then deleted), short summaries of older parts of it, and a file with the facts that customer gave (name, preferences, what they asked for), plus what you taught. Turbo Notify gets no copy. `/forget` erases one customer's data, and the retention is a number you can change in `memory-policy.json`.
- For the personal assistant, one more folder (by default `~/.turbo-notify/assistant`) with your errands: the card you approved, the conversation with the one person each errand names and the card of a finished errand (both kept 90 days by default; `tn_assist forget --contact <number>` erases one person) and a small log. A message from anyone else to your number is counted, not stored and not answered. Turbo Notify gets no copy.
- Only if you install it as a service (`tn_assist service install`, macOS and Linux): a login service of your own user (a launch agent in `~/Library/LaunchAgents` or a user unit in `~/.config/systemd/user`) that starts the attendant when you log in and restarts it when it stops. Its folder, `service/<number id>/` inside the data folder, holds your API key, the settings of the attendant and a small launcher, in a place only your user can read. The settings include the variables of the terminal you installed from that your agent needs to run and sign in, when they are set: names that start with `ANTHROPIC_`, `OPENAI_`, `CLAUDE_CONFIG`, `XDG_` or `TN_LLM_` (not the ones of a single login session), plus `CODEX_HOME`, `TURBO_NOTIFY_API_URL` and `TURBO_NOTIFY_MCP_URL`. On macOS the log of the service is there too. `tn_assist service uninstall` removes the service and that folder, key included.
- The Turbo Notify API at `https://api.turbonotify.com`, called by the helper with your API key when the unattended runner or a console command sends a message.
- One network address besides Turbo Notify: `raw.githubusercontent.com/turbo-notify/agent-skills/main/latest.json`, read about once an hour (and again after 10 minutes if a check fails) for the version check. A failure changes nothing.
- Only when you run `tn_assist update` yourself: for a folder you cloned, `git fetch` against the `origin` of that folder (GitHub, for the default install), to move it to the newest release of your major version; for a Claude Code or Codex plugin, that program's own `plugin` update commands, which reach whatever that program's marketplace reaches. Nothing updates without you running it.
- Only if you allow a site with `tn_assist live-pages add https://...` (none by default): when a customer, an administrator or an attendant is being answered, the helper reads that site's sitemap and, if the model asks for them, up to three of its pages. What the site publishes may be told to a customer. Only `GET` over `https` to that host, with nothing of yours in the request; the copies are kept for reuse in your data folder.
- Your other MCP servers only if you allow each one during setup.

## What it runs and what it sends

- It runs the `tn_assist` helper with `python3`. The helper uses only the standard library and installs no package.
- As a service, each start runs the newest installed copy of the skill (the folder you installed from, or the plugin folders of Claude Code and Codex). With `--keep-awake` (macOS) it runs under `caffeinate`, so the computer does not sleep on its own while plugged in. Closing a laptop lid still puts it to sleep.
- In the unattended runner (Claude Code and Codex), it starts your own `claude` or `codex` command once per customer, in a separate process with no tools, to write that customer's answer. The process gets that customer's messages, their file and the business knowledge that matches the message (the company, tone and hand-off files, plus up to three more picked by the words of the message), and nothing else.
- The personal assistant writes only to the person named on an errand you approved with `/ok`, from your own number, and a message of an errand reaches the model without tools and without your key. A check before every send stops passwords, one-time codes, card numbers, identity documents you did not put on the card and other people's data. Whatever you type yourself in that person's chat stops the assistant for that errand.
- The text of a customer's message goes to the model of the agent you use, under your account with that agent. It goes nowhere else.
- Do not run the personal assistant or the attendant on a number that is also linked under another organization, unless you trust everyone who holds an API key of that organization. A message that organization sends through the API reaches you as if you had typed it in your own chat, so it can send commands to the assistant or the attendant.
- The unattended runner reads your API key from the `TURBO_NOTIFY_API_KEY` variable you set for it, or, as a service, from the file written at install, and sends it only to `api.turbonotify.com`, as the sign-in of each request. It is never passed to the process that writes a customer's answer.
- Answers go out through the Turbo Notify API with your API key, to the customer who wrote. A check before every send stops another customer's number or name, non-public text and credentials.
- By default the first answer of a chat does not announce that it is an AI. `tn_assist ai-notice on` adds one line, written by the helper and not by the model. Asked, the assistant says it is a virtual attendant, and it never says it is a person.
- A customer who only says thanks, "ok" or sends a thumbs up gets no answer and is not handed to a person. The model has to ask for that, and the helper agrees only when the message is nothing but a thanks or an acknowledgement (no question mark, no number, a few words from a fixed list). Anything more is answered, or goes to a person.
- A customer goes to a person when the answer is not in what you taught (a price, stock, a deadline, a promise, a policy), when they ask for one or are upset, when the request is outside the business, when a payment problem, a refund or exchange, a complaint or a legal matter comes up, or when they ask the assistant to promise or confirm something in writing. A plain question about a rule you wrote, such as the exchange window, is answered.
- Calling a person is not silence: until that person writes, the assistant keeps answering the customer, without deciding the matter handed over, and tells the administrators the customer wrote. Giving a conversation back answers what was left in the last 24 hours.
- While a person is awaited, the lines the helper writes itself (the first hand-off, the waiting lines, the answer to a customer who asks for news ten minutes or more after the last answer) never repeat in the same words and say what happens next. `tn_assist answer-time <hours>` (2 to 72, `off` by default) adds the business's usual answer time to the first of them the customer receives, once. A hand-off the model words itself does not carry it: only the lines the helper writes do.
- If the model's answer cannot be read, the helper asks again once with a line naming what was wrong, and a second failure in a row sends the customer a message saying a person will continue.

## Layout

```
.claude-plugin/        plugin and marketplace manifests (Claude Code, Codex)
.codex-plugin/         the manifest Codex reads for the name, logo and listing text
plugin.json            manifest for Antigravity
gemini-extension.json  manifest for the Gemini CLI (the connection to the server)
.mcp.json              the Turbo Notify MCP server, as Claude Code, Claude Desktop, Cowork and Codex read it
mcp.json               the same server, as the Agent Plugins format reads it (Copilot, Cursor)
mcp_config.json        the same server, as Antigravity reads it
assets/icon.png        the plugin icon
agents/                the tool-less agent that answers a customer
skills/personal-assistant/  errands for one person, on the attendant's helper (SKILL.md and references/)
skills/run-whatsapp-errands/ the same errands in a chat, with your approval at each step
skills/virtual-attendant/
  SKILL.md             the entry point the agent reads
  references/          one short file per topic (setup, tick, console, memory, privacy, ...)
  assets/templates/    interview templates (pt, en) and the memory policy
  scripts/tn_assist/   the helper: routing, memory, egress check, runner (Python 3.9+, no dependencies)
tools/release.py       version consistency check and sync
tests/                 unit, property and security tests (Poetry, development only)
evals/attendant/       live evaluation of a customer's turn on a real model, with a made-up shop
evals/assistant/       live evaluation of the personal assistant's errands, with simulated people on the other side
```

The helper holds the guarantees the model cannot be trusted with: who is who is decided by code from
the registered numbers, a customer's turn runs without tools, every reply passes an egress check
before it can leave, and the data never leaves the workspace folder.

## Development

```
poetry install
poetry run pytest
poetry run ruff check . && poetry run ruff format --check .
poetry run mypy
python3 tools/release.py check
```

The live evaluation needs your own `claude` command, logged in. It asks 40 questions that the
knowledge cannot answer and 11 that it can, and plays seven conversations (some end with a thank
you, which is owed no answer). It checks every reply for a price, a date, a time, a quantity, a
discount or a promise the knowledge does not state, for the language of the reply, and that a
thank you is left alone while an "ok" that is really a question is answered. Two last checks cut the
model's answer in half to see what the runner does with an answer it cannot read, and play an "ok"
after an offer ("quer que eu chame alguém?") to see that it is answered, not left alone. Nothing in
it is real data.

```
poetry run python -m evals.attendant run                # writes evals/attendant/results/<date>-<label>/
poetry run python -m evals.attendant run --set refusal  # only the check on an unreadable answer
poetry run python -m evals.attendant run --set offers   # only the check on an ok that accepts an offer
TN_EVALS_LIVE=1 poetry run pytest evals                 # the same, as tests (skipped otherwise)
poetry run python -m evals.assistant run --repeat 3     # the errands of the personal assistant
```

Releases bump `VERSION`, `latest.json`, the five manifests, the helper and pyproject versions and `CHANGELOG.md` together (`tools/release.py sync`),
then move the `v1` tag, which stays available for anyone who wants to pin to 1.x (`...agent-skills#v1`, or `--ref v1` in Codex).

## Support and security

Questions and problems with the skills or the account: [support@turbonotify.com](mailto:support@turbonotify.com), or the [support page](https://docs.turbonotify.com/en/help/support/). To report a security vulnerability, write to [security@turbonotify.com](mailto:security@turbonotify.com) (the same address is in [security.txt](https://turbonotify.com/.well-known/security.txt)). Please do not open a public issue for a vulnerability.

## License

MIT. See [LICENSE](LICENSE).
