# Knowledge

One folder per number: `knowledge/`. `INDEX.md` lists every file in one line, `- path: what it covers`. Files under `knowledge/internal/` are for the team and are never given to a customer's turn, and their wording cannot leave in a reply. Everything else is public: customers may be told it.

## Suggested files

`company.md` (who the business is, hours, address), `offers.md`, `pricing.md`, `faq.md`, `policies.md` (refunds, delivery, warranty), `tone.md` (how to talk), `handoff.md` (when to call a person), `products/<name>.md`. The templates in `assets/templates/<lang>/` have the questions to ask for each.

## Writing it

- The configurator: `tn_assist kb-write --path pricing.md --visibility public|internal --description "..." --from-file <file>`.
- Administrators, later, from WhatsApp: `/ensinar <topic>`, then plain messages, then `/pronto`, then `/publico` or `/interno`. The text is stored word for word. Teaching an existing subject again adds dated lines to it; to replace it whole, remove it first (`/conhecimento remover <subject>`). `/publico` without a name works only for 10 minutes after `/pronto`, for the person who taught.
- Administrators can also just ask the console to remember something. It shows the line it would save, and `/gravar <n>` (`/save <n>`, optionally `publico`/`interno`) appends it to the topic file as `- (date) line`. A dated line corrects what the file said before; tidy the file by hand when it grows.

## Rules

- Customers hear what is written here. Public files read best in the words a customer would use, saying what the customer can do. When a text the person gave sounds like a brochure or a manual, show them a plainer version and save it only if they agree.
- Write the person's words, not your guess. Do not fill gaps. A missing price is a reason to escalate, not to invent.
- Ask "is this for customers?" for every topic. A margin, a supplier cost or an internal rule is `internal`.
- Prices have a date or a condition when the person gives one ("until 31/10", "for new customers").
- One topic per file keeps the pack small. The pack always carries `company.md`, `tone.md` and `handoff.md`. Of the other public files it carries the three that share the most words with the customer's new message (and, with less weight, the last lines of the conversation). Words match by their first four letters, so "pagar" finds "pagamento", and filler such as "como" or "can" counts for nothing. Put the words a customer would use in the description on the file's line in `INDEX.md`.
- A contradiction (two files give different prices for the same thing) is worth telling an administrator about.

## Checking

`/conhecimento` lists the files with who can read each. `/conhecimento <topic>` shows one.
