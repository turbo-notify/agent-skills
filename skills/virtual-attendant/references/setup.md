# Setup

Run this once per number, in a conversation with the person setting it up (the configurator). Talk to them in their language. Ask one thing at a time, and keep each message short.

## 1. Check what is needed

1. Call `list_numbers`. If the tool is missing or refused, the Turbo Notify server is not connected or the key lacks permissions. Tell the person to connect it (the guide on the Turbo Notify documentation site, page "MCP server") and to use the API key template **AI agent (MCP)**, which has the scopes `messages:send`, `messages:read`, `contacts:read`, `groups:read`, `numbers:read` and `events:read`. Stop until it works.
2. Run `python3 --version`. It must be 3.9 or newer. If not, see "Without Python" below.
3. Say in one sentence what is about to happen: you will ask a few questions about the business, then answer customers on WhatsApp in a safe way, starting in **assisted mode** (drafts wait for a person to approve).

## 2. Ask

- The business name, as customers know it.
- The language for the people who run it: Portuguese (`pt`) or English (`en`).
- "Is it just you?" If yes, this person will be administrator and attendant too. If not, ask who the administrators are (numbers with area code) and tell them the attendants need no registration: they use the phone or WhatsApp Web of the connected number.
- The name of each administrator, for `--admin-name` and `--name`.
- Which number to use. Show the result of `list_numbers` (alias, number, status) and let them choose. Keep the number's `id` (`num_…`) and its digits. If the list has no connected number (a new account), stop here: a number is paired in the Turbo Notify dashboard, with the phone at hand, and the MCP tools cannot do it. Tell the person to pair one there (the guide "Quickstart" on the Turbo Notify documentation site, step "Connect your main number"), and to come back when it shows as connected.

## 3. Find the organization id

The workspace is named after the organization, which only events carry.

1. Call `list_events` with `limit` 1 and the chosen `number_id`. Save the raw result to a file. If it has an event, read `organization_id` from it.
2. If there is none (a new account), call `send_text` to the connected number itself (`number` = `+` and its digits) with the text "Configurando o atendente virtual" (or "Setting up the virtual attendant" in English), wait a few seconds, and call `list_events` again. Say what you did and why.

## 4. Create the workspace

Choose a folder to keep the data, by default `~/.turbo-notify/attendant`, and tell the person where it is. Then export:

```
export TN_ASSIST_BASE=~/.turbo-notify/attendant
export TN_ASSIST_ORG=org_…
export TN_ASSIST_NUMBER=num_…
```

If the variables do not persist between commands (each shell call may start fresh), pass them as global flags before the subcommand instead: `tn_assist --base <folder> --org org_… --number num_… status`.

and run `tn_assist init --connected <digits> --business "<name>" --lang <pt|en> --harness <claude-code|claude-desktop|codex|antigravity> --admin <digits> --admin-name "<name>"`.

- **If the administrator number is the connected number**, `init` answers with exit code 2 and a `warning`. Read that warning to the person in their language, in your own words but with every idea in it, and ask whether to register it anyway. Only if they say yes, run the same command again with `--confirm-connected`. Their answer is final. If they say no, ask for another number.
- Prime the cursor so that old messages are not answered: `tn_assist cursor --from-page <file with the list_events result of step 3>`.
- To add more administrators: `tn_assist admin add --number <digits> --name "<name>"`.

## 5. Teach the basics

Use the templates in `assets/templates/<lang>/` as an interview guide: company, offers, pricing, frequent questions, policies, tone, hand-off. Ask for each topic in plain words, write what the person says into a file, and store it with:

```
tn_assist kb-write --path pricing.md --visibility public --description "plans and prices" --from-file <file>
```

For every topic ask "is this for customers to read, or only for the team?" Public files may be said to customers. Internal files (margins, supplier terms, staff rules) must be `--visibility internal`. Never publish something the person did not say is for customers. Details: [knowledge.md](knowledge.md).

Then ask for the business's own public site (a help center, a catalog or a documentation site), the one thing that most reduces how often a person has to be called. If there is one and they agree, run `tn_assist live-pages add https://<its address>` (at most three sites). Tell them: with the unattended runner the assistant reads pages of that site to answer customers and the team, and whatever is published there may be told to a customer. Add only a site the business writes itself, never one where visitors can publish. In a session you read pages with your own tools.

## 6. Other systems

If the harness has other MCP servers installed (a catalog, a CRM, an agenda), follow [integrations.md](integrations.md) now.

## 7. Privacy and mode

Tell the person the message window (the section below). Give the person the privacy notice from [privacy.md](privacy.md). Confirm that the mode is **assisted** (`tn_assist status` shows it) and explain that the assistant prepares answers and a person approves them with `/enviar` (or `/send`) until they switch to automatic (only Claude Code and Codex with the runner: in Claude Desktop, Cowork and Antigravity the command is refused and the mode stays assisted) with `/modo automático` (or `/mode auto`). Recommend at least the first week in assisted mode.

## How many customers the account can answer

During setup call `get_contact_quota` and `get_message_quota` for the number and tell the administrator how many different contacts and messages were used and how many the current cycle allows, and when it starts again. Say that every number the attendant writes to counts, each administrator who gets a notice included, except the connected number itself. In a one person business, say that the connected number's own chat receives every notice without using a contact. State the figures only: no price, no offer, nothing about changing the plan. The status answer repeats them: the runner keeps them up to date, and in a session you record them with `tn_assist room` ([tick.md](tick.md)). If an answer cannot be delivered for this or any other reason, the conversation waits for a person and the notice names who got nothing.

## The message window

During setup, and every time the administrator asks for the status, call `get_usage` and tell the administrator how many hours Turbo Notify keeps the text of a received message (`content_retention_hours`), the plan maximum (`content_retention_max_hours`, or that this is it) and where to change it (`content_retention_settings_url`). Without `content_retention_max_hours`, say only that the period depends on the account. Only if the administrator asks to keep text longer than the maximum and `longer_retention_on_other_plans` is true, add that other plans keep text longer (`plans_info_url`). Never mention amounts or offer a plan change. All of this is for the administrator and never to a customer: put none of it in the business knowledge or in a reply (`tn_assist` refuses a customer reply that carries one of the two links). Give only addresses that `get_usage` returned: without `content_retention_settings_url`, leave the link out; without `plans_info_url`, leave out the other plans sentence. Never write an address yourself.

## 8. The AI line

Ask whether the first answer of each chat should carry one line saying it comes from an AI. It is off by default and the assistant never says it is a person; some places require the notice for automated answers, so the business decides. If yes, run `tn_assist ai-notice on`.

Ask whether the business has a usual time to answer a customer who was handed to a person. If so, run `tn_assist answer-time <hours>` (2 to 72; `off` removes it): the lines the helper writes itself (a hand-off the model gave no words for, and the answers to a customer who waits) add "they usually answer within N hours", once. A hand-off the model words itself does not carry it. Leave it off when the time varies.

Tell the assistant which clock the business follows: `tn_assist time-zone <zone>`, such as `America/Sao_Paulo` (it answers with the time there: confirm it with the person). With it the assistant may say what day it is, the day a written deadline falls on and whether the business is open, always from the hours in the knowledge. Without it, the zone of this computer is used, and nothing when the computer runs on UTC, as most servers do. `off` keeps the date out of the answers. Then ask for the opening hours of **each** day of the week and the holidays the business opens or closes on, and write them in the knowledge: a holiday that is not there goes to a person.

## 9. First run

Ask the person to write "oi" to the number from a phone that is **not** a registered administrator (a friend, a second SIM): an administrator is never treated as a customer, so their "oi" would be read as a command. Then run one cycle ([tick.md](tick.md)). In assisted mode a draft arrives in the chat of the number with itself and to the administrators. Show it and explain `/enviar`. Say that in assisted mode the customer receives nothing until someone approves, a customer who needs a person included.

## 10. Keep it running and check

Choose how to keep it running, with the file for the harness: [Claude Code](harness-claude-code.md), [Claude Desktop or Cowork](harness-claude-desktop.md), [Codex](harness-codex.md), [Antigravity](harness-antigravity.md). Say plainly what that harness can and cannot do (for example, Claude Desktop cannot run while the app is closed). Where that file offers a service, install it (`tn_assist service install`).

Finish with `tn_assist doctor`: it lists what is ready and the one next step for each thing missing, in the language of the business. Read its `lines` to the person and solve each item marked as missing.

## Without Python

The deterministic guarantees (confinement to the workspace, routing by code, the check on what may leave, caps) come from the helper. Without it you are in **manual mode**: follow the same steps with your file tools, keep to the workspace folder, store every message before answering, never include another customer's data, and use assisted mode only. Say this limit to the person before starting, and recommend installing Python 3.9 or newer.
