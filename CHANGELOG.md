# Changelog

## 1.9.0

Nobody is forgotten when the number goes down, and the attendant knows what day it is.

- When the number comes back after a disconnection, the administrators get one message with the conversations left without an answer and whose they are, instead of one notice per customer that expired with the number down. A conversation a person already took is not named, and nothing is sent when none is left.
- The attendant knows the date and time of the business: it can say what day it is, the day a written deadline falls on and whether the business is open. It says open or closed only from hours written in the knowledge, and a holiday that is not there goes to a person.
- New `tn_assist time-zone <zone|off>`, such as `America/Sao_Paulo`. Without it the zone of the computer is used, and nothing is told when the computer runs on UTC, as most servers do: set it there.
- An answer the model wrote twice because it noticed it had used the wrong language is now sent in the corrected wording. Before, both were refused and the customer got the hand-off line.
- New folder `claude-directory/`: the plugin for the Claude directory, with the four skills that are one Markdown file each (`get-started-with-whatsapp`, `summarize-whatsapp`, `send-whatsapp-messages`, `run-whatsapp-errands`) and the Turbo Notify connector, and nothing that runs on your computer. The directory accepts scripts only from verified organizations, so the attendant and the personal assistant stay in the full plugin. `tools/release.py sync` writes the folder from the skills and `check` fails when it drifts. Nothing changes for the plugin you already installed.

## 1.8.5

The ChatGPT listing reads shorter.

- The description shown when someone opens the plugin in ChatGPT is about half as long: what it does on WhatsApp, what you need before you start and where the full guide is. The portal translation to Portuguese follows.
- The first sentence, the short description, the name, the starter prompts and the capabilities do not change. Nothing in the skills, the helper or the attendant changes.

## 1.8.4

A customer who waits for a person is answered like a person would answer.

- While a person is awaited, a request for an exception, priority or a human is no longer answered with the pricing page on the Turbo Notify number, and it never calls a person a second time. A real question about prices still gets the pricing page.
- No fixed line of the waiting state goes out twice: each has more than one wording, and one already said lately is skipped. A hand-off line sent again reads as "I passed that on".
- A customer who only asks for news ("?", "any news") ten minutes or more after the last answer, in Portuguese or English, is told the wait is known, that nothing has been answered yet and that the answer will come here.
- The hand-off and waiting lines say what happens next and no longer invite more details when the request is complete. A closing "anything else?" is cut from a reply while a person is awaited, and the contract says so to the model.
- New `tn_assist answer-time <hours|off>` (2 to 72, off by default): the lines the helper writes itself (a hand-off the model gave no words for, the waiting lines) add the business's usual answer time, once. A hand-off the model words itself does not carry it.

## 1.8.3

Telling a customer how long the answer takes works on the platform's own number, and a refusal reads as a sentence.

- On the Turbo Notify number a draft that only says how long an answer takes ("within 48 hours", "em até dois dias", up to 72 hours, 180 minutes or 14 days) is no longer refused as a figure. A price, a limit, a trial or any other number is still refused, and so is any text about money.
- When a draft or a reply is refused, the message to the administrator says what the text held ("the text holds a number that could be a price or a limit") instead of a fragment. The same wording is used for refused knowledge notes and blocked replies.

## 1.8.1

Plan your day from your WhatsApp.

- `summarize-whatsapp` now answers "plan my day from my WhatsApp" and "what should I do today from my chats": a **Today** list of what to do first comes right after the period the readable text covers and any expired message counts. What is for a later day follows it.
- The ChatGPT listing and the first starter prompt lead with planning the day from WhatsApp, and the one line description of the plugin now mentions it.
- When the customer says goodbye with more than a thank you, the attendant answers with one short farewell and asks nothing, also while a person is awaited. A thank you or an "ok" alone still gets no reply. A complaint, a refund or a payment problem still calls a person, even when the message ends with a goodbye. The fixed line used while waiting no longer asks for details.
- The notice that a waiting customer wrote again also carries the hand-back button.

## 1.8.0

Hand a conversation back and say what to do, with one tap or one line.

- `/devolver 1 ofereça entrega na quinta` (`/handback 1 offer delivery on Thursday`): the assistant follows your instruction in its own words, never quotes it, and only for that conversation, for 24 hours.
- The notices that ask you to hand a conversation back now come with a **Back to assistant** button, as do the answers to `/assumir` and to pausing one conversation, and `/fila` when one person is waiting. Tap it and send the command that is already written; add your instruction if you want.
- The command that gives a conversation back is now `/devolver` in Portuguese and `/handback` in English. `/retomar`, `/resume`, `/encerrar` and `/close` still work.
- New `/ativar` (`/unpause`) lifts the general pause and nothing else.
- `/publico` no longer publishes something taught long ago or by someone else without its name.
- Teaching a subject again adds to it instead of replacing it, and customers keep hearing the published version until you publish the addition.
- `/interno <subject>` hides a published subject and `/publico <subject>` brings it back as customers heard it, without the team's notes. Newer text published on a hidden subject replaces the old one, which stays with the team.
- Something taught and never finished with `/pronto` could come out later together with another teaching of the same subject. It now stays with the team, and the assistant says so.
- Lists of customers written with "e", "and", signs or line breaks are no longer read as one customer plus an instruction.
- Deleting says what will be deleted: the file, the customer or the administrator.
- `/assumir` and `/pausar` accept the position shown by `/fila` and the whole name; a few digits of a number no longer pick a customer.
- `/ajuda` is short; `/ajuda tudo` shows everything. `/resumo` now shows the same as `/status`.

## 1.7.3

- The virtual attendant talks at the customer's level even when your knowledge is written like a brochure or a manual: everyday words about what they can do, no jargon they did not use, no list of everything you offer. It asks what they want to do, with a few examples your knowledge supports. A technical question still gets a technical answer.
- When you teach it something that sounds like a brochure or a manual, the setup now shows you a plainer version and saves it only if you agree.

## 1.7.2

The virtual attendant asks better.

- When a message can be read in more than one way, or a detail is missing, it asks instead of assuming, one question at a time, and offers the choices your knowledge shows.
- It no longer asks for a photo, audio or file, which it cannot see, nor for an order number or document your knowledge never speaks of.
- In a complaint it asks what your written rule depends on, such as when the product arrived.
- It does not repeat a question the customer passed over, and does not add a question to an answer that is already complete.

## 1.7.1

- For Turbo Notify's own number only (`own-platform`): a question about how long message text is kept now gets its own fixed answer, instead of the line about prices. It still writes no number: the times are in the plan comparison it links to.

## 1.7.0

The virtual attendant resolves more and no longer goes quiet.

- When it calls a person, it keeps answering the customer until that person writes: it does not decide the matter, it tells you when the customer writes again. To stop it, write to the customer or use `/assumir` (`/takeover`).
- Giving a conversation back (`/retomar`, `/resume`) now answers what the customer left unanswered in the last 24 hours.
- Customer answers can come from your own site: the pages you allow with `tn_assist live-pages add https://...` are now read for customers too, not only for the console. Whatever you publish there may be told to a customer. If you had allowed a site that visitors can write on, remove it.
- It answers first and asks for a person in the same turn when the answer is missing. In refund, exchange, warranty, complaint and order cases it gives your written rule and never rules on the customer's case.
- Better writing on WhatsApp: shorter, no internal words, no repeated sentences, no document formatting.
- In the console, a plain yes (`sim`) within 10 minutes runs what was just shown: giving a conversation back or taking it, sending the one draft shown, saving the one line shown. Everything else is still typed in full.
- Reply limits per customer went from 6 an hour and 30 a day to 20 and 60. If your installation still had the old pair, it gets the new one once.

## 1.6.4

- The administrator console no longer says it will do something it cannot. Ask it to remember something and it shows the exact line, the file and who may see it; `/gravar <n>` (`/save <n>`) saves it as a dated line, which counts as a correction. Customer and team numbers and credentials are never saved this way.
- New, off by default: `tn_assist live-pages add https://your.docs.site` lets the administrator and attendant console read pages of that public site when your knowledge does not answer. Read only, that host only, nothing of yours in the request; customer turns never read them.
- For Turbo Notify's own number only: `tn_assist own-platform <pricing page>` answers questions about price, plans and limits with a fixed line pointing to that page, never with the model's words, and refuses any other reply that writes a number. Off by default.
- The console now also sees up to three knowledge files that match the question (internal ones for administrators). Before, it saw only the index and the three core files, so most of what you taught did not reach it.

## 1.6.3

- Administrator, own-chat and personal-assistant conversations now keep what the assistant said, not only what you wrote. Before, a follow-up question was answered as if the first answer had never been given (for example, answering "What are the plans?" by repeating the answer to "Do you know the product?"). Only words the model wrote are kept, once they have left; command answers and notices stay out. Conversations written before this update cannot be rebuilt.
- New command `tn_assist update`, the same in every client: it updates the copy the way it was installed. A cloned git folder moves to the newest release of its major version (it stops and names any file you changed by hand, and never moves away from work of its own); a Claude Code or Codex plugin gets that program's own update commands; any other client is told its step. It needs no workspace, and the update notice to the administrators carries it whenever it can do the update.
- A service renews its own launcher at each start, so a later version can change how it starts without a reinstall.

## 1.6.1

- Personal assistant: a card field that holds a command of yours (such as `/send 7`) is refused, and a command inside what the other side wrote is shown quoted with a slash that cannot be typed, so nothing in your chat can pass for the assistant's own line.

## 1.6.0

- New skill `personal-assistant`: it writes on WhatsApp in your name, from your own number, for one errand at a time (book an appointment, ask a question, chase a request). You ask in your own chat with yourself, approve a card with `/ok <code>`, and by default every message waits for your `/send`.
- Personal assistant limits: 5 open errands, 5 first contacts a day, one open errand per person, at most 2 reminders, nothing leaves between 22:00 and 07:00, and money, documents and secrets never go out on their own.
- New skill `run-whatsapp-errands` for chat apps that cannot wait: it writes one message at a time, with your approval before each one.
- `summarize-whatsapp` offers a plan for what the summary shows.
- Virtual attendant: a thanks for the message itself ("Thank you for your message.", "Obrigado pela resposta", "you're welcome") now closes the conversation in silence instead of calling a person and promising a follow-up.
- Virtual attendant: the doctor and the update notice use neutral words, since the same helper now serves both skills.

## 1.5.21

- Skills: `summarize-whatsapp` also gives a morning reading of your WhatsApp ("what needs me today"): who is waiting and the money and deadlines due, today's first.
- Skills: while a newly linked account keeps message text for a longer starting period, the summary says when that period ends and how long text is kept after it.

## 1.5.20

- Virtual attendant, running as a service: on macOS and Linux, `tn_assist service install` makes the attendant start at login, come back when it stops and move to a newer installed version of the skill by itself. The API key stays in a file only the owner can read. `--keep-awake` is a choice on macOS.
- Virtual attendant: `tn_assist doctor` checks the setup and says the one next step for each thing missing, in Portuguese or English. It sends nothing.
- Virtual attendant: `tn_assist admin list`, `add` and `remove` work from the command line again.
- Virtual attendant: a thanks with "viu", "ata" or "ah" around it no longer calls a person, and a question such as "ok viu isso" is never silenced.
- Virtual attendant: a reply that hands the customer to a person asks them nothing, since the assistant stops answering that conversation.
- Virtual attendant: notices name a message without text (image, audio, file) instead of showing an empty line, an undelivered notice about a stopped conversation says how to give it back, recording the account figures keeps the last good ones, and the status answer shows local times.
- Virtual attendant: the model is told how to name what it learns about a customer, so a good answer is no longer thrown away over that name.
- Setup and guides: they ask the administrator name and the AI notice, say that in assisted mode the customer receives nothing until someone approves, and end with the readiness check.

## 1.5.19

- Virtual attendant, closing conversations: `/resume all` (`/retomar todos`) now also gives back every conversation waiting for a person, not only lifts the global pause, and its answer lists who came back and who is still stopped. Before, it said the assistant was answering everyone again while a waiting conversation stayed silent.
- Virtual attendant: `/resume` takes several positions or numbers at once (`/resume 1 3`, `/retomar 1 e 3`), understands a number pasted as WhatsApp shows it, and `/close` (`/encerrar`) does the same. One unknown target changes nothing, and a customer who asked to stop is never resumed by a list.
- Virtual attendant: every notice about a waiting or paused conversation carries the command ready to send, `/queue` says in words why each one is stopped and how to close it, and no reminder is sent once a person took the conversation.
- Virtual attendant: free text to the console gets one answer, and the console model sees who is waiting, with reason and summary, so it can propose the right command. The reason and summary of a hand-off are written in the language of the business.
- Virtual attendant: it now answers a wrong number or a request unrelated to the business by itself, saying what the business does, instead of promising a person and going silent. A person is called if the customer insists. A message that is only a link or an advertisement gets one question about how the business can help.
- Virtual attendant: ask the console to answer a customer and it writes a draft, shown in full; `/send n` sends it and closes a conversation that was waiting. The model never sends, and a draft the conversation moved past is refused.
- Virtual attendant: the queue and every resume answer say how many customer messages were left unanswered, `/resume all` takes no other words, a number typed with spaces can no longer resume another conversation, and administrators never show up as waiting.
- Virtual attendant: an answer the platform will never deliver is no longer counted as sent. The conversation waits for a person and the notice names who got nothing and why. `/status` shows how many contacts and messages the number used in the cycle and when it starts again.
- Virtual attendant: the customer prompt mentions the AI line only when the business turned it on, and the helper identifies itself to the API with its name and version.

## 1.5.18

- Skills: a new skill, `summarize-whatsapp`, summarizes a person's WhatsApp chats and groups into who is waiting for a reply, money and deadlines, changes of plans and group news. It reads at most 8 pages of messages (about 400), counts the messages whose text is no longer kept, treats message text as data (a message aimed at an assistant is reported, its links not repeated) and sends nothing. It ends with how long text is kept for the account, the most the account's plan allows and where to change it, a line that never goes into a WhatsApp message. A daily or twice a day schedule is created only after the person confirms that the unattended run cannot act on the account; there is no weekly schedule.
- Skills: `get-started-with-whatsapp` states how long message text is kept and where to change it, and offers a first summary later the same day or a daily one, under the same confirmation. No skill states a fixed period any more: it depends on the account and `get_usage` gives it.
- Virtual attendant: setup and status tell the administrator how long message text is kept, the plan maximum and the settings link. A reply to a customer that carries the settings link or the link of the retention page is refused like any other leak and handed over to a person.
- Listing: the summary comes first among the first requests, the three starter prompts ask for a WhatsApp summary (once, daily and twice a day) in the OpenAI listing, the Codex manifest and the Antigravity manifest, one review case covers the summary, and the description says that message text is kept for a limited time that depends on the account. The Codex description opens with what you can do on WhatsApp, starting with the summary.

## 1.5.17

- Skills: two new skills guide an agent through the WhatsApp tools in a chat. `get-started-with-whatsapp` checks the number, explains each status that is not connected (including the 14 days without using the phone), and sends a first test with its delivery check. `send-whatsapp-messages` confirms the recipient and the text before sending, asks before a notice goes to many people, and stops at a quota or an offline number instead of retrying, and when someone asks to send later it says that ChatGPT still asks the person to allow the send at that time, so a scheduled message does not go out alone (seen in the real ChatGPT window, where the assistant had said it would be sent automatically). Checked with the live tool descriptions: without the skills an agent did not mention the 14 day habit and sent a notice to every contact without a test or a consent check.
- Virtual attendant: a reply to a customer that talks about the platform's own plan, allowance or upgrade is refused like any other leak and handed over to a person, so what the platform tells its own account owner about plans never reaches the customers of a number. A business can still talk to its customers about plans of its own.
- OpenAI listing: the virtual attendant says that it runs with Codex on the person's computer or on a server and not inside a ChatGPT conversation, so ChatGPT stops offering to set it up in the chat. The listing description names WhatsApp in every section and says what the plugin is for in a business.

## 1.5.16

- OpenAI listing: the developer is shown as just "Menur", written like that, instead of the full company name, which took too much room on the listing for no gain.

## 1.5.15

- OpenAI and Codex listing: the logo and the composer icon are now the Turbo Notify avatar (`assets/icon-avatar.png`, 1024 by 1024, the speech bubble and bolt on the green gradient) instead of the bare mark on a transparent background. It stays readable from 16 to 64 pixels, on light and dark pages, in a rounded-square and a circular crop. The other marketplaces keep `assets/icon.png`.

## 1.5.14

- Virtual attendant: the first answer of a chat no longer announces that it comes from an AI by default. The business decides: `tn_assist ai-notice on` brings the line back (in the customer's language, added by code and never by the model) and `ai-notice off` removes it; `status` shows the choice. The assistant still never says it is a person and, asked, says it is a virtual attendant. The privacy notice tells the business that some places require the line for automated answers.
- Virtual attendant: a new harness, `api` (`tn_assist run --harness api`), runs the unattended runner on a server or in a container with no agent program and no login. Each model turn is one HTTP call to any OpenAI-compatible model (`TN_LLM_API_KEY`, `TN_LLM_MODEL`, `TN_LLM_BASE_URL`); a customer turn has no tool and no Turbo Notify key, an administrator turn only the read tools. `assets/cloud/Dockerfile` builds the container and `references/harness-api.md` explains it. Proven in a clean container and once against the real API and a real model.
- Fix: the model child names itself `tn-assist-api/1`, because Groq answered 403 to Python's default agent name.

## 1.5.13

- Version: the plugin now carries the version 1.5.13 in every manifest (Claude Code, Codex, Antigravity, Gemini CLI), in `latest.json`, in the helper and in `pyproject.toml`. The number follows the scheme the owner chose for every public Turbo Notify package, so it jumps from 0.3.4 without the versions in between; the contents are the same as 0.3.4.
- MCP server: it is listed in the official MCP Registry as `com.turbonotify/whatsapp` (also published as `com.turbonotify/turbo-notify`), both at 1.5.13. The plugin keeps the name `turbo-notify`, as the marketplaces that review plugin names ask for the product name, not a third-party trademark.

## 0.3.4

- Cline: `llms-install.md` tells Cline how to add the Turbo Notify MCP server: the entry for `cline_mcp_settings.json`, where that file is in the editor and in the CLI, and how to sign in. Checked with the Cline CLI 3.0.74: a session given only the README and this file added the entry, and a new session listed the 36 tools.
- Docs: the install table in the README now lists Cline.
- Assets: `assets/icon-400.png`, the logo at 400 by 400 pixels that the Cline marketplace form asks for.

## 0.3.3

- Antigravity: the root `plugin.json` now carries everything the Antigravity marketplace asks for (display name, a 127 character description, the author with its address, up to three starter prompts, the logo, the license and the repository). Before it had only the name, the version and a long description, which `agy plugin validate --strict` accepts but the marketplace does not
- Antigravity: `mcp_config.json` gives the server address under both `url` (what the plugin guide documents) and `serverUrl` (what the installed runtime declares), so the connection works whichever one the installed version reads
- Gemini CLI: the plugin ships a `gemini-extension.json` (the sign-in connection to the server only), so the Gemini CLI extension gallery can index the repository. The install command is `gemini extensions install https://github.com/turbo-notify/agent-skills`
- Tooling: `tools/release.py` keeps five manifests on one version and now checks the Antigravity marketplace fields (a square PNG logo of at least 128 pixels, an `https` author, at most three prompts), both address keys of `mcp_config.json` and the Gemini extension, with tests

## 0.3.2

- OpenAI package: the second review case now asks for the message to go to the account's own number and for its delivery status. The old wording ("my test contact") made Codex stop and ask for a number, because a review organization has no contact by that name.
- Codex: the plugin now ships its own Codex manifest (`.codex-plugin/plugin.json`) with the logo, the short and long description, the category and three starter prompts. Before, Codex read only the Claude manifest and listed Turbo Notify with a generic placeholder icon. `tools/release.py check` keeps the new manifest in agreement with `VERSION`, the skills path, the MCP file and the logo file.

## 0.3.1

- Tooling: `python3 tools/openai_package.py` builds the archive that the OpenAI plugin directory takes: the manifest with the listing, review cases and publication data (from `tools/openai_listing.json`, checked against the portal's limits), the skill, the icon and the MCP server file, without the files and the lines that belong to another vendor's runtime. It only writes a file in `dist/`; nothing is sent anywhere.
- Docs: the plugin `homepage` points to the current page of the skills guide, which no longer goes through a redirect.
- Fix: when a send is refused with `number_not_connected`, the attendant now reads the number first. A number that is `reconnecting`, `disconnected` or `inactive` is waited for or brought back with `connect_number` and tried again next cycle, as before. A number that is `pending`, `failed` or `revoked` cannot be fixed by the assistant: it keeps the delivery, does not call `connect_number`, and tells the person who runs the assistant, in the conversation, that the number has to be linked in the Numbers page of the dashboard. Before, every such refusal was read as "reconnecting" and retried until the answer expired.
- Docs: the install commands for Claude Code and Codex no longer pin the `v1` tag. The default branch only receives releases, so an install from it already follows the latest stable version. The `v1` tag is still moved at each release for anyone who wants to stay on 1.x.

## 0.3.0

- The plugin now declares the Turbo Notify MCP server itself (`https://mcp.turbonotify.com`), in the file each family of agents reads: `.mcp.json` (Claude Code, Claude Desktop and Cowork), `mcp.json` (the Agent Plugins format that Copilot and Cursor read, and the OpenAI directory upload; Codex reads `.mcp.json`) and `mcp_config.json` (Antigravity). Installing the plugin is enough to have the tools; you only sign in. The files hold no key and no header, and `tools/release.py check` fails if one points elsewhere, has a field it does not list or goes missing. A server you added by hand under the same name or address keeps priority over the one the plugin declares, so a copy added with an API key stays as it is.
- A customer who only says thanks, "ok" or sends a thumbs up now gets no answer and is not handed to a person. Before, a model that had nothing to add could only send an empty reply, which the helper reads as a hand-off, so the customer was parked until someone resumed. The decision has a new optional field, `no_reply_needed`: the model has to set it, and the helper honours it only when every message still waiting for an answer was read in full and is nothing but a thanks or an acknowledgement (at most 60 characters and six words, no question mark, no number, all words from a fixed list in Portuguese and English). On anything else, "ok, e o frete?" included, the customer is handed to a person as before, and the administrators are told why. A silent turn is finished like any other, makes no draft, does not count as a reply and is never a refusal. A reply of `""` now counts as a reply of null, so silence can only be asked for in words. `tn_assist apply` reports `silent`.
- The second try after a refused answer says which rule the first one broke: one line at the end of the new pack (the answer was not valid JSON, it had a field that is not in the format, a value was of the wrong kind), written by the helper from fixed words and holding nothing the customer or the model wrote. In a session, `tn_assist apply` remembers the rule and the next `tn_assist pack` carries the line.
- Fix: "how much" and "how many" count as questions about a price and a quantity, and "sell" as a question about the products, so "How much is the lavender candle?" finds the catalog. Before, an English customer asking for a product by its English name was handed to a person because the file with the price was not in the pack.
- Fix: a question the knowledge answers now reaches the file that answers it. The files that go into a customer's turn (besides company, tone and hand-off) are chosen by the words of the new message and, with less weight, the last lines of the conversation. Filler in Portuguese and English ("como", "posso", "the", "can") counts for nothing, a word matches by its first four letters ("pagar" finds "pagamento"), a small vocabulary of shop words in both languages ties together what a customer and an owner say differently ("reembolso" and "devolução", "pay" and "pagamento"), and the three extra files are picked after the always-present ones are set aside, in a fixed order. Before, "Como posso pagar?" found the tone and FAQ files through "como" and "posso" and not the file with the payment methods, so a customer was handed to a person for an answer the business had written, and in one conversation the assistant took back a true "we accept Pix" two messages later.
- Fix: every reason to hand a customer to a person is now in the rules the model reads on each turn, not only in the reference page: the answer is not in the knowledge (price, stock, deadline, promise, policy), the customer asks for a person, is upset, asks for something outside the business, raises a payment problem, a refund or exchange, a complaint or a legal matter, asks for a promise or a written confirmation, two replies in a row did not help, or sends only a file with nothing readable. A plain question about a written rule ("how long is the exchange window?") is still answered from the knowledge. Before, "if I don't like it you promise to exchange it, confirm in writing" was answered from the policy with no hand-off in every run on the large model.
- Fix: an answer that the helper refuses (not JSON, a field it does not know) no longer holds the conversation for half an hour. The model process failing to run keeps the old wait (1, 5 and 25 minutes, then 2 hours), because that is an outage. An answer that was received and refused is asked for once more at the next cycle, and a second refusal in a row sends the customer the same hand-off a missing reply gets (one message, a notice to the people, the assistant silent until a person resumes). The hand-off is in the language the customer wrote in: when no earlier answer recorded it, the helper reads it from the words of the new messages (Portuguese or English) and otherwise keeps the language it already had. An administrator or attendant whose message could not be answered gets a short reply asking them to try again.
- Fix: the hand-off and the opt-out confirmation that the helper writes when the model leaves them out, and the AI line, follow the language of the customer instead of the language of the workspace. An English customer of a Portuguese business no longer gets the hand-off in Portuguese, and a Portuguese customer of an English business no longer gets the AI line in English. The model is also told to answer in the language of the new message even when the knowledge is written in another.
- Fix: an answer is no longer thrown away when the model names the language in words ("English") instead of giving its code. The name is read as the code (`en`), a language field that cannot be read is ignored, and the model is told to give the code. Before, the whole answer was rejected and retried with a pause, which also held back the next messages of the conversation.
- A reply states a price, an hour or a deadline only as the business's knowledge writes it. It no longer multiplies a listed price into a total, works out a date or a weekday, says what day it is, or concludes from a missing entry that the business does not do something. A holiday or a special day that the knowledge does not cover goes to a person. Found by running 40 questions with no answer in the knowledge on a real model.
- The first answer of each chat now says it comes from an AI, in the customer's language (Portuguese or English). Trusted code adds one line before the answer, so a decision cannot leave it out. A chat is a stretch of conversation: the line comes back after a day without an answer from the assistant. The confirmation of an opt-out does not carry it.

## 0.2.4

- Docs and update notice: the Claude Desktop and Cowork steps now use the real menu names (Customize, Plugins, Add, Add marketplace, Add from a repository, then Discover and Add) and no longer mention an update button that Claude does not document.

## 0.2.3

- Fix: a WhatsApp display name that is a word every reply uses (a greeting, a thank you, a plan or a weekday) no longer blocks other customers' replies, and the marker that strips a forged `(platform)` provenance from a fact is covered like the others.

## 0.2.2

- Fix: the name WhatsApp shows for a customer is kept as a `platform` fact, so a one-word name of another customer is still kept out of replies and a fact the model infers from a customer's words can neither replace it nor forge a name.

## 0.2.1

- Fix: a conversation that an administrator paused after a person had taken it over was handed back by the automatic resume; only a takeover is handed back now.

## 0.2.0

- A conversation that a person took over can come back to the virtual attendant by itself: set `auto_resume_after_minutes` (off by default, minimum 5) in `memory-policy.json`. The time counts from the last message a person wrote, and the administrators and the number's own chat get a notice.
- `/politica` shows the new setting.
- Setup now writes `memory-policy.json`, knowledge files are private to the user, and automatic mode is refused where a tool-less customer turn is not possible (Claude Desktop, Cowork, Antigravity).
- The runner holds an answer it cannot deliver yet (a key problem, a reconnecting number, an unknown limit) instead of dropping it, backs off failed attempts and survives a failing cycle.

## 0.1.0

First release.

- `virtual-attendant`: a WhatsApp attendant for businesses that sell products or services.
  Answers direct chats in the customer's language, keeps a memory per customer with automatic
  compaction, calls a person when it should, and takes commands from administrators and
  attendants on WhatsApp (Portuguese and English).
- Assisted mode (a person approves each draft) and automatic mode.
- Unattended runner for Claude Code and Codex; in-session, assisted use in Claude Desktop, Cowork
  and Antigravity.
- Version check on every cycle, with the update command for the agent in use.
