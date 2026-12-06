"""Texts of the WhatsApp console (administrators and attendants). Same standards as i18n.py."""

from __future__ import annotations

CONSOLE_STRINGS: dict[str, dict[str, str]] = {
    "console_unreadable": {
        "pt": "Não consegui responder a essa mensagem. Tente de novo ou envie /ajuda para ver os comandos.",
        "en": "I could not answer that message. Try again, or send /help to see the commands.",
    },
    "help_header": {"pt": "Comandos que você pode usar:", "en": "Commands you can use:"},
    "help_help": {"pt": "/ajuda: mostra esta lista", "en": "/help: shows this list"},
    "help_status": {
        "pt": "/status: como está o atendimento",
        "en": "/status: how the service is doing",
    },
    "help_queue": {
        "pt": "/fila: conversas paradas e rascunhos",
        "en": "/queue: stopped conversations and drafts",
    },
    "help_send": {
        "pt": "/enviar <n> [texto]: envia o rascunho n, ou o seu texto no lugar",
        "en": "/send <n> [text]: sends draft n, or your text instead",
    },
    "help_resume": {
        "pt": "/devolver <n ou número> [o que fazer]: devolve ao assistente, e pode orientar (ex.: /devolver 1 ofereça entrega). Vários: /devolver 1 2. Todos que esperam: /devolver todos",
        "en": "/handback <n or number> [what to do]: hands back to the assistant, and may guide it (e.g. /handback 1 offer delivery). Several: /handback 1 2. Everyone waiting: /handback all",
    },
    "help_takeover": {
        "pt": "/assumir <n ou número>: você assume a conversa",
        "en": "/takeover <n or number>: you take the conversation",
    },
    "help_contact": {
        "pt": "/cliente <número ou nome>: ficha do cliente",
        "en": "/contact <number or name>: the customer's file",
    },
    "help_thread": {
        "pt": "/conversa <número> [n]: últimas mensagens",
        "en": "/thread <number> [n]: latest messages",
    },
    "help_note": {
        "pt": "/nota <número> <texto>: guarda uma anotação sobre o cliente",
        "en": "/note <number> <text>: saves a note about the customer",
    },
    "help_contacts": {
        "pt": "/clientes [filtro]: lista de clientes",
        "en": "/contacts [filter]: list of customers",
    },
    "help_admins": {"pt": "/admins: quem administra", "en": "/admins: who administers"},
    "help_admin_add": {
        "pt": "/admin adicionar <número> [nome]: cadastra um administrador",
        "en": "/admin add <number> [name]: registers an admin",
    },
    "help_admin_remove": {
        "pt": "/admin remover <número>: remove um administrador",
        "en": "/admin remove <number>: removes an admin",
    },
    "help_teach": {
        "pt": "/ensinar <tema>: ensina sobre o negócio. Termine com /pronto e diga quem pode ouvir: /publico ou /interno",
        "en": "/teach <topic>: teaches about the business. End with /done and say who may hear it: /public or /internal",
    },
    "help_kb": {
        "pt": "/conhecimento [tema]: o que o assistente sabe (/conhecimento remover <tema> apaga)",
        "en": "/kb [topic]: what the assistant knows (/kb remove <topic> deletes)",
    },
    "help_save": {
        "pt": "/gravar <n> [publico|interno]: grava no conhecimento o que o assistente propôs (/gravar mostra o que espera)",
        "en": "/save <n> [public|internal]: saves to the knowledge what the assistant proposed (/save shows what waits)",
    },
    "audience_public": {
        "pt": "o assistente pode contar a clientes",
        "en": "the assistant may tell customers",
    },
    "audience_internal": {
        "pt": "só para a equipe, o assistente não conta a clientes",
        "en": "for the team only, the assistant does not tell customers",
    },
    "keep_proposal": {
        "pt": 'Ainda não gravei. Proposta #{n} para o conhecimento:\n"{text}"\nArquivo: {file} ({audience}).\nPara gravar: /gravar {n}. Para mudar quem vê: /gravar {n} {other}.',
        "en": 'Not saved yet. Proposal #{n} for the knowledge:\n"{text}"\nFile: {file} ({audience}).\nTo save it: /save {n}. To change who sees it: /save {n} {other}.',
    },
    "keep_refused": {
        "pt": "Não vou gravar isso no conhecimento, porque contém {why}.",
        "en": "I will not save that to the knowledge, because it holds {why}.",
    },
    "keep_admin_only": {
        "pt": "Não gravei nada: só um administrador pode mudar o conhecimento. Peça a um administrador para me contar isso.",
        "en": "I saved nothing: only an administrator can change the knowledge. Ask an administrator to tell me this.",
    },
    "keep_saved": {
        "pt": "Gravado em {file} ({audience}):\n{line}",
        "en": "Saved in {file} ({audience}):\n{line}",
    },
    "keep_already": {
        "pt": "Isso já está gravado em {file}.",
        "en": "That is already saved in {file}.",
    },
    "keep_unknown": {
        "pt": "Não há proposta {n} esperando. Ela pode ter vencido (7 dias): peça de novo.",
        "en": "There is no proposal {n} waiting. It may have expired (7 days): ask again.",
    },
    "keep_none": {
        "pt": "Nenhuma proposta esperando para gravar.",
        "en": "No proposal is waiting to be saved.",
    },
    "keep_list_item": {"pt": "#{n} em {file}: {text}", "en": "#{n} in {file}: {text}"},
    "keep_usage": {
        "pt": "Use /gravar <número>, ou /gravar <número> publico|interno.",
        "en": "Use /save <number>, or /save <number> public|internal.",
    },
    "console_pages_unread": {
        "pt": "Não consegui consultar as páginas agora. Nada foi alterado. Tente de novo em instantes.",
        "en": "I could not read the pages just now. Nothing was changed. Try again in a moment.",
    },
    "help_sources": {
        "pt": "/fontes [nome classe]: outros sistemas que o assistente pode consultar",
        "en": "/sources [name class]: other systems the assistant may consult",
    },
    "help_pause": {
        "pt": "/pausar [número]: para o assistente, em tudo ou numa conversa",
        "en": "/pause [number]: stops the assistant, everywhere or in one conversation",
    },
    "help_forget": {
        "pt": "/esquecer <número>: apaga os dados do cliente",
        "en": "/forget <number>: erases the customer's data",
    },
    "help_mode": {
        "pt": "/modo assistido|automático: escolhe se o assistente espera aprovação",
        "en": "/mode assist|auto: chooses whether the assistant waits for approval",
    },
    "help_policy": {
        "pt": "/politica: números da memória do assistente",
        "en": "/policy: the assistant's memory numbers",
    },
    "help_lang": {
        "pt": "/idioma pt|en: idioma dos textos para a equipe",
        "en": "/lang pt|en: language of the texts to the team",
    },
    "refused_admin_only": {
        "pt": "Esse comando é só para administradores. Você pode usar:\n{allowed}",
        "en": "That command is for admins only. You can use:\n{allowed}",
    },
    "mode_assist": {"pt": "assistido", "en": "assisted"},
    "mode_auto": {"pt": "automático", "en": "automatic"},
    "paused_suffix": {"pt": " (pausado)", "en": " (paused)"},
    "status_text": {
        "pt": "Último ciclo: {last}\nMensagens a processar: {backlog}\nConversas paradas: {waiting}\nRascunhos: {drafts}\nClientes: {total}\nPediram para não receber mensagens: {dnc}\nModo: {mode}{paused}\nVersão: {version}",
        "en": "Last cycle: {last}\nMessages to process: {backlog}\nStopped conversations: {waiting}\nDrafts: {drafts}\nCustomers: {total}\nAsked not to be contacted: {dnc}\nMode: {mode}{paused}\nVersion: {version}",
    },
    "status_never": {"pt": "ainda nenhum", "en": "none yet"},
    "status_connected_admin": {
        "pt": "O número conectado também é administrador.",
        "en": "The connected number is also an admin.",
    },
    "queue_empty": {
        "pt": "Nenhuma conversa parada agora.",
        "en": "No conversation is stopped now.",
    },
    "queue_waiting": {
        "pt": "Conversas paradas:",
        "en": "Stopped conversations:",
    },
    "queue_entry": {
        "pt": "{n}. {name} ({number}): {reason}",
        "en": "{n}. {name} ({number}): {reason}",
    },
    "queue_drafts": {"pt": "Rascunhos:", "en": "Drafts:"},
    "queue_draft": {"pt": "#{n} para {name}: {text}", "en": "#{n} for {name}: {text}"},
    "resume_done": {
        "pt": "Pronto, {name} voltou para o assistente.",
        "en": "Done, {name} is back with the assistant.",
    },
    "resume_all_unpaused": {
        "pt": "A pausa geral foi desfeita.",
        "en": "The global pause was lifted.",
    },
    "resume_all_back": {"pt": "Voltaram ao assistente:", "en": "Back with the assistant:"},
    "resume_all_next": {
        "pt": "Ele responde a partir da próxima mensagem de cada conversa.",
        "en": "It answers from the next message of each conversation.",
    },
    "resume_all_nobody": {
        "pt": "Ninguém esperava uma pessoa.",
        "en": "Nobody was waiting for a person.",
    },
    "resume_all_stays": {"pt": "Continuam parados:", "en": "Still stopped:"},
    "resumed_line": {"pt": "- {name} ({number})", "en": "- {name} ({number})"},
    "stays_line": {"pt": "- {name} ({number}): {reason}", "en": "- {name} ({number}): {reason}"},
    "resume_one_hint": {
        "pt": "Para devolver um deles, envie /devolver <número>.",
        "en": "To hand one of them back, send /handback <number>.",
    },
    "resume_alone": {
        "pt": "{name} pediu para não receber mensagens e continua assim. Se for o caso, peça só essa conversa: /devolver {number}",
        "en": "{name} asked not to receive messages and stays that way. If you must, ask for that conversation alone: /handback {number}",
    },
    "resume_nothing_changed": {
        "pt": 'Nada foi alterado: não resolvi "{target}".',
        "en": 'Nothing changed: I could not resolve "{target}".',
    },
    "resume_all_extra": {
        "pt": "Nada foi alterado: /devolver todos não aceita outras palavras. Envie só /devolver todos, ou os números que quer devolver.",
        "en": "Nothing changed: /handback all takes no other words. Send only /handback all, or the numbers to hand back.",
    },
    "resume_still_paused": {
        "pt": "A pausa geral continua: o assistente não responde ninguém até um administrador enviar /ativar.",
        "en": "The general pause is still on: the assistant answers nobody until an admin sends /unpause.",
    },
    "unanswered_count": {"pt": "{count} sem resposta", "en": "{count} unanswered"},
    "unanswered_hint": {
        "pt": "Para responder o que ficou, peça aqui, por exemplo: responda o {number}",
        "en": "To answer what was left, ask here, for example: reply to {number}",
    },
    "room_contacts": {
        "pt": "Contatos no ciclo: {used} de {limit} usados. Cada administrador avisado conta como um contato.",
        "en": "Contacts this cycle: {used} of {limit} used. Each admin who gets a notice counts as one contact.",
    },
    "room_messages": {
        "pt": "Mensagens no ciclo: {used} de {limit} usadas.",
        "en": "Messages this cycle: {used} of {limit} used.",
    },
    "room_resets": {"pt": "Recomeça em {day}.", "en": "Starts again on {day}."},
    "draft_stale": {
        "pt": "Não enviei o rascunho #{n}: {name} escreveu depois que ele foi feito. Peça um novo: responda o {number}",
        "en": "I did not send draft #{n}: {name} wrote after it was made. Ask for a new one: reply to {number}",
    },
    "draft_closes": {
        "pt": "Ao enviar, a conversa volta ao assistente.",
        "en": "Sending it hands the conversation back to the assistant.",
    },
    "send_closed": {
        "pt": "A conversa voltou ao assistente.",
        "en": "The conversation is back with the assistant.",
    },
    "draft_refused": {
        "pt": "Não criei o rascunho para {number}: {why}.",
        "en": "I did not create the draft for {number}: {why}.",
    },
    "draft_holds": {"pt": "o texto traz {why}", "en": "the text holds {why}"},
    "draft_unknown": {
        "pt": "essa pessoa não escreveu para o número",
        "en": "that person has not written to the number",
    },
    "draft_team": {"pt": "é alguém da equipe", "en": "it is someone from the team"},
    "list_more": {"pt": "e mais {count}", "en": "and {count} more"},
    "queue_hint": {
        "pt": "Para encerrar e devolver ao assistente: /devolver 1 (vários: /devolver 1 2).",
        "en": "To close and hand back to the assistant: /handback 1 (several: /handback 1 2).",
    },
    "queue_hint_all": {
        "pt": "/devolver todos devolve todos que esperam uma pessoa.",
        "en": "/handback all hands back everyone waiting for a person.",
    },
    "why_takeover": {"pt": "uma pessoa assumiu", "en": "a person took over"},
    "why_paused_by_admin": {"pt": "um administrador pausou", "en": "an admin paused it"},
    "why_paused": {"pt": "pausado", "en": "paused"},
    "why_handoff": {"pt": "espera uma pessoa", "en": "waiting for a person"},
    "why_opted_out": {"pt": "pediu para não receber mensagens", "en": "asked to stop"},
    "resume_need_queue": {
        "pt": "Envie /fila para ver as posições e depois /devolver <posição>.",
        "en": "Send /queue to see the positions, then /handback <position>.",
    },
    "resume_nobody": {"pt": "Ninguém para devolver agora.", "en": "Nobody to hand back now."},
    "takeover_done": {
        "pt": "{name} fica com uma pessoa. O assistente não responde mais a essa conversa até /devolver {number}.",
        "en": "{name} stays with a person. The assistant stops answering this chat until /handback {number}.",
    },
    "not_found": {
        "pt": "Não encontrei esse cliente. Use o número com DDD ou parte do nome.",
        "en": "I did not find that customer. Use the number with area code or part of the name.",
    },
    "ambiguous": {
        "pt": "Mais de um cliente combina: {names}. Use o número.",
        "en": "More than one customer matches: {names}. Use the number.",
    },
    "contact_header": {
        "pt": "{name} ({number}) | estado: {state} | idioma: {language}",
        "en": "{name} ({number}) | state: {state} | language: {language}",
    },
    "contact_no_facts": {"pt": "Nenhum fato guardado.", "en": "No facts saved."},
    "contact_recent": {"pt": "Últimas mensagens:", "en": "Latest messages:"},
    "who_contact": {"pt": "cliente", "en": "customer"},
    "who_assistant": {"pt": "assistente", "en": "assistant"},
    "who_attendant": {"pt": "atendente", "en": "attendant"},
    "who_other": {"pt": "sistema", "en": "system"},
    "thread_empty": {"pt": "Nenhuma mensagem guardada.", "en": "No messages saved."},
    "note_saved": {"pt": "Anotação guardada para {name}.", "en": "Note saved for {name}."},
    "contacts_empty": {"pt": "Nenhum cliente ainda.", "en": "No customers yet."},
    "contacts_line": {"pt": "{name} ({number}): {state}", "en": "{name} ({number}): {state}"},
    "admins_list": {"pt": "Administradores:\n{lines}", "en": "Admins:\n{lines}"},
    "admin_added": {"pt": "{number} agora é administrador.", "en": "{number} is now an admin."},
    "admin_exists": {"pt": "{number} já é administrador.", "en": "{number} is already an admin."},
    "admin_removed": {
        "pt": "{number} deixou de ser administrador.",
        "en": "{number} is no longer an admin.",
    },
    "admin_unknown": {"pt": "{number} não é administrador.", "en": "{number} is not an admin."},
    "admin_last": {
        "pt": "Esse é o último administrador. Cadastre outro antes de remover.",
        "en": "That is the last admin. Register another before removing.",
    },
    "invalid_number": {
        "pt": "Esse número não parece certo. Use o número com DDD, só dígitos.",
        "en": "That number does not look right. Use the number with area code, digits only.",
    },
    "confirm_ask": {
        "pt": "Isso não pode ser desfeito. Para confirmar, envie /confirmar {code} em até 10 minutos.",
        "en": "This cannot be undone. To confirm, send /confirm {code} within 10 minutes.",
    },
    "confirm_resume": {
        "pt": "{name} ({number}) pediu para não receber mensagens. Para devolver o cliente ao atendimento, envie /confirmar {code} em até 10 minutos.",
        "en": "{name} ({number}) asked to stop receiving messages. To put the customer back in service, send /confirm {code} within 10 minutes.",
    },
    "confirm_invalid": {
        "pt": "Esse código não vale. Envie o comando de novo para receber outro.",
        "en": "That code is not valid. Send the command again to get a new one.",
    },
    "teach_started": {
        "pt": "Pode contar sobre {topic}. Quando terminar, envie /pronto.",
        "en": "Go ahead and tell me about {topic}. When you finish, send /done.",
    },
    "teach_none": {
        "pt": "Nada em andamento. Comece com /ensinar <tema>.",
        "en": "Nothing in progress. Start with /teach <topic>.",
    },
    "teach_got": {"pt": "Anotado.", "en": "Noted."},
    "teach_filed": {
        "pt": "Guardei em {path}, por enquanto só para uso interno. É para os clientes? Envie /publico ou /interno.",
        "en": "Saved in {path}, internal for now. Is it for customers? Send /public or /internal.",
    },
    "teach_public": {
        "pt": "Agora {path} faz parte do que o assistente diz aos clientes.",
        "en": "{path} is now part of what the assistant tells customers.",
    },
    "teach_internal": {
        "pt": "{path} fica só para uso interno.",
        "en": "{path} stays internal.",
    },
    "kb_header": {"pt": "O que o assistente sabe:", "en": "What the assistant knows:"},
    "kb_line": {
        "pt": "{path} ({visibility}): {description}",
        "en": "{path} ({visibility}): {description}",
    },
    "kb_public": {"pt": "clientes", "en": "customers"},
    "kb_internal": {"pt": "interno", "en": "internal"},
    "kb_missing": {"pt": "Não achei esse assunto.", "en": "I did not find that topic."},
    "kb_removed": {"pt": "{path} foi apagado.", "en": "{path} was deleted."},
    "sources_empty": {
        "pt": "Nenhum outro sistema foi encontrado.",
        "en": "No other systems were found.",
    },
    "sources_line": {"pt": "{name}: {cls} ({mode})", "en": "{name}: {cls} ({mode})"},
    "sources_changed": {"pt": "{name} agora é {cls}.", "en": "{name} is now {cls}."},
    "sources_unknown": {
        "pt": "Não conheço o sistema {name}.",
        "en": "I do not know the system {name}.",
    },
    "sources_write": {
        "pt": "Essa ferramenta altera dados e não pode ser usada.",
        "en": "That tool changes data and cannot be used.",
    },
    "sources_class_help": {
        "pt": "Classes: publica, interna, admin, desligada.",
        "en": "Classes: public, internal, admin, off.",
    },
    "cls_public": {"pt": "pública", "en": "public"},
    "cls_internal": {"pt": "interna", "en": "internal"},
    "cls_admin_only": {"pt": "só administradores", "en": "admins only"},
    "cls_off": {"pt": "desligada", "en": "off"},
    "paused_all": {
        "pt": "O assistente parou de responder. Para ele voltar, envie /ativar.",
        "en": "The assistant stopped answering. To bring it back, send /unpause.",
    },
    "paused_one": {
        "pt": "{name} está pausado. Para voltar, envie /devolver {number}.",
        "en": "{name} is paused. To bring it back, send /handback {number}.",
    },
    "forgotten": {
        "pt": (
            "Apaguei os dados de {number} que o assistente guardava. "
            "O que a plataforma ainda mantém segue o prazo do seu plano."
        ),
        "en": (
            "I erased the data the assistant kept about {number}. "
            "Whatever the platform still holds follows your plan's retention."
        ),
    },
    "mode_set": {"pt": "Modo {mode}.", "en": "Mode: {mode}."},
    "mode_help": {
        "pt": "Use /modo assistido (espera aprovação) ou /modo automático (responde sozinho).",
        "en": "Use /mode assist (waits for approval) or /mode auto (answers by itself).",
    },
    "mode_auto_unavailable": {
        "pt": "Neste aplicativo o atendente só funciona no modo assistido: uma pessoa aprova cada resposta. O modo automático é do Claude Code e do Codex, com o executor.",
        "en": "In this app the attendant only works in assisted mode: a person approves every answer. Automatic mode is for Claude Code and Codex, with the runner.",
    },
    "lang_set": {"pt": "Idioma: português.", "en": "Language: English."},
    "lang_help": {"pt": "Use /idioma pt ou /idioma en.", "en": "Use /lang pt or /lang en."},
    "policy_text": {
        "pt": (
            "Orçamento do pacote do cliente: {contact} tokens\nOrçamento do pacote do administrador: {admin} tokens\n"
            "Mensagens guardadas por {days} dias\nRespostas por hora: {per_hour}, por dia: {per_day}\n"
            "Lembrete de transferência: {reminder} horas\nDevolver ao atendente virtual sozinho: {resume}\nPropostas de melhoria: {proposals}"
        ),
        "en": (
            "Customer pack budget: {contact} tokens\nAdmin pack budget: {admin} tokens\n"
            "Messages kept for {days} days\nReplies per hour: {per_hour}, per day: {per_day}\n"
            "Hand-off reminder: {reminder} hours\nGive a conversation back by itself: {resume}\nImprovement proposals: {proposals}"
        ),
    },
    "resume_all_admin_only": {
        "pt": "Só um administrador pode voltar a atender todos de uma vez.",
        "en": "Only an admin can bring the assistant back for everyone at once.",
    },
    "dnc_admin_only": {
        "pt": "{name} pediu para não receber mensagens. Só um administrador pode desfazer isso.",
        "en": "{name} asked not to receive messages. Only an admin can undo that.",
    },
    "dnc_blocked": {
        "pt": "{name} pediu para não receber mensagens. Nada foi enviado.",
        "en": "{name} asked not to receive messages. Nothing was sent.",
    },
    "paused_admin_only": {
        "pt": "O assistente está pausado. Só um administrador pode enviar agora.",
        "en": "The assistant is paused. Only an admin can send right now.",
    },
    "suggest_command": {
        "pt": "Para fazer isso, envie você mesmo: {command}",
        "en": "To do this, send it yourself: {command}",
    },
    "suggest_yes": {
        "pt": "Faço isso agora para {name}? Responda *sim* (comando: {command}).",
        "en": "Shall I do it now for {name}? Reply *yes* (command: {command}).",
    },
    "or_yes": {
        "pt": "Ou responda *sim* que eu faço agora para {name}.",
        "en": "Or reply *yes* and I'll do it now for {name}.",
    },
    "note_yes": {"pt": "Gravo assim? Responda *sim*.", "en": "Save it like this? Reply *yes*."},
    "draft_yes": {"pt": "Envio assim? Responda *sim*.", "en": "Send it like this? Reply *yes*."},
    "answering_left": {
        "pt": "Estou respondendo agora o que ficou sem resposta.",
        "en": "I'm answering what was left unanswered now.",
    },
    "send_done": {"pt": "Enviando para {name}.", "en": "Sending to {name}."},
    "send_unknown": {
        "pt": "Não existe o rascunho {n}. Veja /fila.",
        "en": "There is no draft {n}. See /queue.",
    },
    "send_blocked": {
        "pt": "Esse rascunho foi bloqueado para proteger dados. Envie /enviar {n} com o seu texto no lugar.",
        "en": "That draft was blocked to protect data. Send /send {n} with your own text instead.",
    },
    "send_needs_number": {
        "pt": "Qual rascunho? Use /enviar <n>.",
        "en": "Which draft? Use /send <n>.",
    },
    "usage": {
        "pt": "Faltou algo nesse comando. Veja /ajuda.",
        "en": "Something is missing in that command. See /help.",
    },
    "help_more": {
        "pt": "Todos os comandos: /ajuda tudo",
        "en": "All commands: /help all",
    },
    "help_activate": {
        "pt": "/ativar: desfaz a pausa geral",
        "en": "/unpause: lifts the general pause",
    },
    "not_paused": {
        "pt": "O assistente não está em pausa geral.",
        "en": "The assistant is not on a general pause.",
    },
    "guidance_now": {
        "pt": "Estou respondendo agora, seguindo a sua orientação.",
        "en": "I'm answering now, following your instruction.",
    },
    "guidance_next": {
        "pt": "Guardei a orientação para a próxima mensagem dessa pessoa. Vale por 24 horas.",
        "en": "I kept the instruction for this person's next message. It lasts 24 hours.",
    },
    "guidance_one": {
        "pt": "Nada foi alterado: a orientação vale para uma conversa por vez.",
        "en": "Nothing changed: an instruction goes to one conversation at a time.",
    },
    "guidance_colon": {
        "pt": "Nada foi alterado. Para orientar, ponha dois-pontos antes do texto: /devolver {number}: texto",
        "en": "Nothing changed. To guide the assistant, put a colon before the text: /handback {number}: text",
    },
    "guidance_long": {
        "pt": "Nada foi alterado: a orientação passa de {limit} caracteres.",
        "en": "Nothing changed: the instruction is longer than {limit} characters.",
    },
    "guidance_hint": {
        "pt": "Para orientar o assistente, use /devolver <número>: texto",
        "en": "To guide the assistant, use /handback <number>: text",
    },
    "message_cut": {
        "pt": "Não consegui ler a mensagem inteira, então nada foi feito. Envie de novo.",
        "en": "I could not read the whole message, so nothing was done. Send it again.",
    },
    "teach_nothing": {
        "pt": "Não anotei nada novo sobre esse assunto.",
        "en": "I noted nothing new about that subject.",
    },
    "teach_added_public": {
        "pt": "Guardei o acréscimo. Os clientes continuam ouvindo o que já está em {path}. O acréscimo é para eles também? Envie /publico (junta) ou /interno (fica só com a equipe).",
        "en": "I saved the addition. Customers keep hearing what is already in {path}. Is the addition for them too? Send /public (merges it) or /internal (team only).",
    },
    "teach_name_it": {
        "pt": "Não publiquei nada. Para publicar, diga o assunto: /publico {name}",
        "en": "I published nothing. To publish, name the subject: /public {name}",
    },
    "teach_both": {
        "pt": "{path} já é público. A anotação interna com o mesmo nome continua só com a equipe.",
        "en": "{path} is already public. The internal note with the same name stays with the team.",
    },
    "kb_several": {
        "pt": "Mais de um combina: {paths}. Use o nome completo.",
        "en": "More than one matches: {paths}. Use the full name.",
    },
    "confirm_kb": {
        "pt": "Apagar {path} do que o assistente sabe? Não dá para desfazer. Envie /confirmar {code} em até 10 minutos.",
        "en": "Delete {path} from what the assistant knows? This cannot be undone. Send /confirm {code} within 10 minutes.",
    },
    "confirm_forget": {
        "pt": "Apagar o que o assistente guardou sobre {who}? Não dá para desfazer. Envie /confirmar {code} em até 10 minutos.",
        "en": "Erase what the assistant kept about {who}? This cannot be undone. Send /confirm {code} within 10 minutes.",
    },
    "confirm_admin_remove": {
        "pt": "Tirar {who} dos administradores? Envie /confirmar {code} em até 10 minutos.",
        "en": "Remove {who} from the admins? Send /confirm {code} within 10 minutes.",
    },
    "teach_added_internal": {
        "pt": "Guardei o acréscimo. O que já estava em {path} continua só com a equipe. O acréscimo é para os clientes? Envie /publico (publica só o acréscimo) ou /interno.",
        "en": "I saved the addition. What was already in {path} stays with the team. Is the addition for customers? Send /public (publishes only the addition) or /internal.",
    },
    "teach_old_filed": {
        "pt": "O acréscimo anterior, que ficou sem resposta, foi para {path}, só com a equipe.",
        "en": "The earlier addition, which nobody decided about, went to {path}, for the team only.",
    },
    "teach_changed": {
        "pt": "Não publiquei nada: depois do que você ensinou entrou mais coisa nesse assunto. Veja com /conhecimento {name} e, se for tudo para clientes, envie /publico {name}",
        "en": "I published nothing: more was written there after what you taught. Read it with /kb {name} and, if all of it is for customers, send /public {name}",
    },
    "teach_addition_internal": {
        "pt": "O acréscimo ficou só com a equipe. {path} continua público. Para esconder o assunto inteiro: /interno {name}",
        "en": "The addition stays with the team. {path} is still public. To hide the whole subject: /internal {name}",
    },
    "kb_kept_addition": {
        "pt": "O acréscimo que ainda não tinha sido publicado está em {path}, só com a equipe.",
        "en": "The addition not yet published is in {path}, for the team only.",
    },
    "confirm_kb_addition": {
        "pt": "Apagar {path}, junto com o acréscimo que espera resposta? Não dá para desfazer. Envie /confirmar {code} em até 10 minutos.",
        "en": "Delete {path}, together with the addition still waiting? This cannot be undone. Send /confirm {code} within 10 minutes.",
    },
    "teach_hidden": {
        "pt": "Os clientes não ouvem mais sobre {name}. O texto ficou guardado só para a equipe. Para voltar como estava: /publico {name}",
        "en": "Customers no longer hear about {name}. The text is kept for the team only. To bring it back as it was: /public {name}",
    },
    "teach_old_hidden": {
        "pt": "O que estava escondido antes não voltou: ficou só com a equipe, em {path}.",
        "en": "What had been hidden did not come back: it stays with the team, in {path}.",
    },
    "teach_left_open": {
        "pt": "O que ficou sem /pronto antes foi guardado só para a equipe, em {path}.",
        "en": "What was left without /done before was saved for the team only, in {path}.",
    },
}
