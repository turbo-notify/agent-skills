# WhatsApp skills for Claude, with Turbo Notify

Use your own WhatsApp number from Claude: summarize the chats and groups you missed, send a message or run an errand
(book an appointment, ask someone a question, follow up and bring the answer back), always with your approval before
anything is sent. The skills work with the Turbo Notify connector, which this plugin adds to Claude and which you sign in
to with your Turbo Notify account. You link your own WhatsApp number to Turbo Notify from your phone, the same way you
link WhatsApp Web.

This folder is the plugin for the Claude directory. It holds four skills, each one Markdown file, and nothing that runs on
your computer. The virtual attendant and the personal assistant, which run a helper program, are in the full repository
([turbo-notify/agent-skills](https://github.com/turbo-notify/agent-skills)).

## Skills

| Skill | What it does |
|---|---|
| `get-started-with-whatsapp` | Checks that a number is linked and tells you what to do next. |
| `summarize-whatsapp` | Summarizes your WhatsApp chats and groups into who is waiting for a reply, money and deadlines, changes of plans and group news. It only reads. |
| `send-whatsapp-messages` | Sends a WhatsApp message from your number and checks that it was delivered. |
| `run-whatsapp-errands` | Runs an errand for you on WhatsApp from your own number. You approve each message and come back to read the answer. |

## What it reaches and what it sends

- The Turbo Notify connector at `https://mcp.turbonotify.com`, declared in `.mcp.json`. It holds no key and no header: you
  sign in with your Turbo Notify account and choose which organization to allow.
- Nothing else. The plugin has no script, no program and no hook, and installs no package. Claude reads the skills and
  calls the connector's tools; what a tool sends or reads goes to your Turbo Notify account and to the people you write to.
- Messages you ask Claude to send leave your own WhatsApp number and reach the recipient. Deleting one removes it for
  everyone in the chat. The text of the messages Claude reads goes to Claude, under your account with Anthropic.
- Turbo Notify keeps no copy of your conversations beyond the retention window of your plan, which you set in the
  dashboard. See the [privacy policy](https://turbonotify.com/en/legal/privacy-policy).

Turbo Notify is an independent service and is not affiliated with WhatsApp or Meta.

## Support and security

Questions and problems with the plugin or the account: [support@turbonotify.com](mailto:support@turbonotify.com), or the
[support page](https://docs.turbonotify.com/en/help/support/). To report a security vulnerability, write to
[security@turbonotify.com](mailto:security@turbonotify.com); the policy is in
[security.txt](https://turbonotify.com/.well-known/security.txt).

## License

MIT. See [LICENSE](LICENSE).
