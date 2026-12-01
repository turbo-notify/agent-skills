# The owner's commands

The owner types them in their own WhatsApp chat with themselves, on the phone or on WhatsApp Web. They run without a model. Everything else the owner writes is a request: the assistant reads it and proposes a card.

| Command | What it does |
|---|---|
| `/ok <code>` | approves the card with that code and starts the errand |
| `/send <n>` (`/enviar`) | releases message `n` to the other person |
| `/errands` (`/tarefas`) | lists the open errands |
| `/pause <n>` (`/pausar`) | stops one errand; with no number, stops everything |
| `/continue <n> <instruction>` (`/continuar`) | gives the errand back to the assistant, with an optional instruction; with no number, ends the general pause |
| `/cancel <n>` (`/cancelar`) | ends an errand and drops what was waiting to leave |
| `/level <n> <0, 1 or 2>` (`/nivel`) | sets how much the assistant does on its own; 2 is refused when money or a document is involved |
| `/intro on` or `off` (`/apresentacao`) | the introduction line in the first message |
| `/status` | the summary |
| `/help` (`/ajuda`) | the list |

A command typed by anyone else, or sent through the API, does nothing: the helper only trusts a message typed on the device. The assistant never writes `/ok`, `/send` or `/continue` for the owner.
