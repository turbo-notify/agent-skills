# Privacy

Tell the owner this in plain words at setup.

- The assistant writes from the owner's own WhatsApp number, to the person named on each approved errand. It never writes first to anyone else and never in a group.
- A message from anyone else to the number is not answered and not stored. The helper only counts it.
- Everything the assistant keeps is in the workspace folder on the owner's computer or server: the cards, the conversation of each errand and a small log. Turbo Notify keeps no copy of it. The raw conversation is removed after 90 days, and so is the card of a finished errand (counted from when it was created); `tn_assist forget --contact <number>` erases every errand and conversation with one person and stops an open one (the `memory-policy.json` in the folder sets it).
- The model provider that runs the assistant sees the card and the messages of the errand it is working on, and the owner's requests. The step that reads the owner's request can also read their WhatsApp through the Turbo Notify read tools, for example to find a number. The step that writes to the other person has no tools at all.
- Passwords, one-time codes, card numbers and identity documents are never sent. A sensitive value leaves only if the owner put that exact value on the card.
- The owner can end any errand at any time with `/cancel`, and anything they type in the other person's chat stops the assistant for that errand.
- Whoever holds the phone, or a WhatsApp Web session of that number, is the owner for the assistant. Close sessions you do not use.
