"""Text the people around the assistant read, in Portuguese and English.

Every string follows the platform's customer-copy standards: written from the reader's side, one
idea per sentence, no dashes as punctuation, no internal vocabulary. A test scans them all.
"""

from __future__ import annotations

from typing import Literal

Lang = Literal["pt", "en"]

STRINGS: dict[str, dict[str, str]] = {
    "connected_number_warning": {
        "pt": (
            "O número conectado é o do celular, ou do WhatsApp Web, de quem atende os clientes. "
            "Se ele for administrador, qualquer atendente com o aparelho passa a ensinar o "
            "assistente, apagar clientes, mudar o modo e cadastrar outros administradores. "
            "O mais seguro é cadastrar como administradores os números pessoais de quem decide "
            "pelo negócio (o seu, por exemplo) e deixar o número conectado só para os "
            "atendentes. A escolha é sua. Cadastrar o número conectado como administrador?"
        ),
        "en": (
            "The connected number is the one on the phone, or WhatsApp Web, of the people who "
            "answer customers. If it is an admin, any attendant holding the device can teach the "
            "assistant, erase customers, change the mode and add other admins. The safer setup "
            "is to register as admins the personal numbers of the people who decide for the "
            "business (yours, for example) and keep the connected number for attendants. It is "
            "your call. Register the connected number as an admin?"
        ),
    },
    "connected_number_refused_over_whatsapp": {
        "pt": (
            "Esse é o número conectado. Quem está com o celular passaria a ter todos os poderes "
            "de administrador, por isso só quem configurou o assistente pode cadastrá-lo. "
            "Peça a essa pessoa."
        ),
        "en": (
            "That is the connected number. Whoever holds the phone would get every admin power, "
            "so only the person who set up the assistant can register it. Ask that person."
        ),
    },
    "update_notice": {
        "pt": "Há uma versão nova das skills do Turbo Notify: {latest} (a instalada é {installed}). Para atualizar: {command}",
        "en": "There is a new version of the Turbo Notify skills: {latest} (installed: {installed}). To update: {command}",
    },
    "update_hint_helper": {
        "pt": "{command} (um serviço instalado passa para a versão nova sozinho)",
        "en": "{command} (an installed service moves to the new version by itself)",
    },
    "update_hint_claude_code": {
        "pt": "claude plugin marketplace update turbo-notify && claude plugin update turbo-notify@turbo-notify (depois reinicie o Claude Code)",
        "en": "claude plugin marketplace update turbo-notify && claude plugin update turbo-notify@turbo-notify (then restart Claude Code)",
    },
    "update_hint_claude_desktop": {
        "pt": "no Claude Desktop ou no Cowork, o marketplace sincroniza pelo repositório; se a versão nova não aparecer, remova o marketplace turbo-notify em Plugins e adicione de novo",
        "en": "in Claude Desktop or Cowork, the marketplace syncs from the repository; if the new version does not show up, remove the turbo-notify marketplace under Plugins and add it again",
    },
    "update_hint_codex": {
        "pt": "codex plugin marketplace upgrade && codex plugin add turbo-notify@turbo-notify",
        "en": "codex plugin marketplace upgrade && codex plugin add turbo-notify@turbo-notify",
    },
    "update_hint_antigravity": {
        "pt": "agy plugin install https://github.com/turbo-notify/agent-skills",
        "en": "agy plugin install https://github.com/turbo-notify/agent-skills",
    },
    "draft_notice": {
        "pt": "Rascunho #{n} para {name} ({number}):\n{text}\nPara enviar: /enviar {n}. Para trocar o texto: /enviar {n} <novo texto>.",
        "en": "Draft #{n} for {name} ({number}):\n{text}\nTo send it: /send {n}. To change the text: /send {n} <new text>.",
    },
    "gap_notice": {
        "pt": "O assistente ficou fora do ar de {start} até {end}. Mensagens desse período podem ter se perdido: confira as conversas.",
        "en": "The assistant was offline from {start} to {end}. Messages from that period may be missing: check the conversations.",
    },
    "foreign_notice": {
        "pt": "Chegou um evento de outro número que não é o deste atendimento. Ignorei. Se isso se repetir, confira a configuração.",
        "en": "An event arrived from a number other than this service's. I ignored it. If it keeps happening, check the setup.",
    },
    "greeting_default": {
        "pt": "Olá! Sou o atendente virtual de {business}. Como posso ajudar?",
        "en": "Hi! I am the virtual attendant of {business}. How can I help?",
    },
    "pricing_page": {
        "pt": "Isso depende do plano. O que vale hoje está sempre aqui: {url}\nMe conta o que você quer fazer no WhatsApp que eu te explico como funciona.",
        "en": "That depends on the plan. What applies today is always here: {url}\nTell me what you want to do on WhatsApp and I'll explain how it works.",
    },
    "retention_line": {
        "pt": "O texto das mensagens fica guardado por um tempo limitado, contado em horas, que muda conforme o plano. Depois ele é apagado e o registro da mensagem continua. Quem administra a conta escolhe o prazo em Privacidade, no dashboard.\nO prazo de cada plano está na comparação dos planos: {url}",
        "en": "Message text is kept for a limited time, counted in hours, which changes with the plan. After that it is erased and the record of the message stays. An account administrator chooses the time in Privacy, on the dashboard.\nThe time for each plan is in the plan comparison: {url}",
    },
    "handoff_default": {
        "pt": "Entendido. Passei isso para a equipe e uma pessoa responde por aqui. Se houver algo a acrescentar, envie aqui e a equipe vê.",
        "en": "Understood. I've passed this to the team, and a person will answer you here. If there is anything to add, send it here and the team will see it.",
    },
    "handoff_followup": {
        "pt": "Certo, repassei isso para a equipe. Eles respondem por aqui.",
        "en": "Okay, I've passed that on to the team. They will answer you here.",
    },
    "handoff_quiet": {
        "pt": "Certo. Avisei uma pessoa da equipe, que responde por aqui.",
        "en": "Okay. I've told someone on the team, who will answer here.",
    },
    "ai_disclosure": {
        "pt": "Sou o assistente virtual deste negócio, uma inteligência artificial.",
        "en": "I am this business's virtual assistant, an AI.",
    },
    "pricing_again": {
        "pt": "Para valores, vale o que está em {url}. Se a dúvida for sobre como algo funciona, me conta o seu caso que eu explico.",
        "en": "For prices, go by what is at {url}. If you want to know how something works, tell me your case and I'll explain.",
    },
    "waiting_default": {
        "pt": "Não precisa enviar mais nada: a equipe já está com o seu caso e responde por aqui.",
        "en": "You don't need to send anything else: the team already has your request and will answer you here.",
    },
    "waiting_still": {
        "pt": "A equipe ainda não respondeu, o seu caso continua com ela. Você recebe a resposta aqui.",
        "en": "No answer from the team yet, your request is still with them. You will get it here.",
    },
    "waiting_open": {
        "pt": "A equipe tem o seu caso. Se tiver algo novo, escreva nesta conversa e ela vê.",
        "en": "The team has it. If you have something new, write it in this chat and they will see it.",
    },
    "waiting_sorry": {
        "pt": "Desculpe a demora. O seu caso está com a equipe e ainda não teve resposta. Eu não consigo acelerar nem decidir isso. A resposta vem por aqui.",
        "en": "Sorry for the wait. Your request is with the team and has not been answered yet. I can't speed it up or decide it myself. The answer will come here.",
    },
    "waiting_sorry_again": {
        "pt": "Sei que você está esperando, e peço desculpas. A equipe ainda não deu retorno; assim que responder, chega aqui.",
        "en": "I know you are waiting, and I'm sorry. Still nothing from the team; as soon as they answer, it will be here.",
    },
    "waiting_sorry_third": {
        "pt": "Agradeço a paciência. Por aqui nada mudou; a equipe segue com o seu caso e responde nesta conversa.",
        "en": "Thank you for your patience. Nothing has changed on my side; the team still has your request and replies in this chat.",
    },
    "answer_time_line": {
        "pt": "Em geral, respondem em até {hours} horas.",
        "en": "They usually answer within {hours} hours.",
    },
    "waiting_wrote": {
        "pt": "{name} ({number}) ainda espera uma pessoa e escreveu: {last}\nO assistente respondeu: {reply}\nPara assumir, escreva a esse número pelo telefone. Quando resolver, devolva ao assistente com /devolver {number}.",
        "en": "{name} ({number}) is still waiting for a person and wrote: {last}\nThe assistant answered: {reply}\nTo take over, write to that number from the phone. When it is solved, hand it back to the assistant with /handback {number}.",
    },
    "waiting_drafted": {
        "pt": "(nada ainda: deixei um rascunho esperando aprovação) {text}",
        "en": "(nothing yet: a draft is waiting for approval) {text}",
    },
    "reply_blocked_waiting": {
        "pt": "(a resposta pronta foi bloqueada: trazia {why})",
        "en": "(the prepared answer was blocked: it held {why})",
    },
    "waiting_nothing": {"pt": "(nada)", "en": "(nothing)"},
    "dnc_default": {
        "pt": "Tudo bem, não vou mais enviar mensagens por aqui.",
        "en": "Okay, I will not send you more messages here.",
    },
    "escalation_notice": {
        "pt": "{name} ({number}) precisa de uma pessoa.\nMotivo: {reason}\nResumo: {summary}\nÚltima mensagem: {last}\nO assistente segue atendendo até você escrever a esse número. Quando resolver, devolva ao assistente com /devolver {number}.",
        "en": "{name} ({number}) needs a person.\nReason: {reason}\nSummary: {summary}\nLast message: {last}\nThe assistant keeps answering until you write to that number. When it is solved, hand it back to the assistant with /handback {number}.",
    },
    "escalation_reminder": {
        "pt": "Lembrete: {name} ({number}) espera uma pessoa há {hours} horas.\nPara encerrar e devolver ao assistente: /devolver {number}.",
        "en": "Reminder: {name} ({number}) has been waiting for a person for {hours} hours.\nTo close it and hand it back to the assistant: /handback {number}.",
    },
    "auto_resumed": {
        "pt": "O atendimento de {name} ({number}) voltou para o atendente virtual: nenhuma pessoa escreveu há {minutes} minutos.",
        "en": "{name} ({number}) is back with the virtual attendant: no person has written for {minutes} minutes.",
    },
    "contact_paused": {
        "pt": (
            "Pausei o atendimento de {number}. Motivo: {reason}. "
            "Para devolver ao assistente: /devolver {number}."
        ),
        "en": (
            "I paused {number}. Reason: {reason}. To hand it back to the assistant: /handback {number}."
        ),
    },
    "send_failure_notice": {
        "pt": "Não consegui enviar mensagens: {cause}. Tentar de novo agora não adianta.",
        "en": "I could not send messages: {cause}. Trying again now will not help.",
    },
    "cause_contact_quota_exceeded": {
        "pt": "o limite de contatos diferentes do plano neste ciclo foi atingido",
        "en": "the plan's limit of different contacts for this billing cycle was reached",
    },
    "cause_messages_quota_exceeded": {
        "pt": "o limite de mensagens do plano neste ciclo foi atingido",
        "en": "the plan's message limit for this billing cycle was reached",
    },
    "cause_payment_required": {
        "pt": "há um pagamento pendente na conta",
        "en": "the account has a payment pending",
    },
    "cause_feature_not_available": {
        "pt": "este recurso não está incluído no plano",
        "en": "this feature is not included in the plan",
    },
    "cause_insufficient_scope": {
        "pt": "a chave não tem permissão para enviar mensagens",
        "en": "the key does not have permission to send messages",
    },
    "reason_repeated_messages": {
        "pt": "as mensagens se repetem, como as de um robô",
        "en": "the messages repeat, like a bot's",
    },
    "reason_rate_cap": {
        "pt": "passou do limite de respostas por período",
        "en": "too many replies in a short period",
    },
    "reply_blocked_notice": {
        "pt": "Bloqueei uma resposta para {number}: ela trazia {why}. Nada foi enviado.",
        "en": "I blocked a reply to {number}: it held {why}. Nothing was sent.",
    },
    "reason_reply_blocked": {
        "pt": "uma resposta foi bloqueada: trazia {why}",
        "en": "a reply was blocked: it held {why}",
    },
    "egress_other_contact": {"pt": "dados de outro cliente", "en": "another customer's data"},
    "egress_non_public": {"pt": "informação interna", "en": "internal information"},
    "egress_personal_data": {"pt": "dados pessoais", "en": "personal data"},
    "egress_credential": {"pt": "uma credencial", "en": "a credential"},
    "egress_platform_plan": {
        "pt": "uma menção ao plano da plataforma",
        "en": "a mention of the platform's plan",
    },
    "egress_price_figure": {
        "pt": "um número que pode ser valor ou limite",
        "en": "a number that could be a price or a limit",
    },
    "egress_window_link": {
        "pt": "o link das configurações da conta",
        "en": "a link to the account settings",
    },
    "blocked_draft": {"pt": "[bloqueado: {why}]", "en": "[blocked: {why}]"},
    "reason_decision_unreadable": {
        "pt": "a resposta do assistente não pôde ser lida duas vezes seguidas",
        "en": "the assistant's answer could not be read twice in a row",
    },
    "reason_not_delivered": {
        "pt": "a resposta não foi entregue: {cause}",
        "en": "the answer was not delivered: {cause}",
    },
    "resume_hint": {
        "pt": "Para encerrar e devolver ao assistente: /devolver {number}.",
        "en": "To close it and hand it back to the assistant: /handback {number}.",
    },
    "hand_back_button": {"pt": "Passar ao assistente", "en": "Back to assistant"},
    "media_image": {"pt": "[imagem]", "en": "[image]"},
    "media_audio": {"pt": "[áudio]", "en": "[audio]"},
    "media_video": {"pt": "[vídeo]", "en": "[video]"},
    "media_document": {"pt": "[arquivo]", "en": "[file]"},
    "media_sticker": {"pt": "[figurinha]", "en": "[sticker]"},
    "media_location": {"pt": "[localização]", "en": "[location]"},
    "media_contact_card": {"pt": "[contato]", "en": "[contact card]"},
    "media_other": {"pt": "[mensagem sem texto]", "en": "[message without text]"},
    "not_delivered_notice": {
        "pt": "A mensagem para {name} ({number}) não foi entregue: {cause}.",
        "en": "The message to {name} ({number}) was not delivered: {cause}.",
    },
    "number_back": {
        "pt": "O número voltou a funcionar. Enquanto ele esteve desconectado, {count} conversas ficaram sem resposta:\n{list}\nResponda a cada uma pelo celular. Se quiser que o assistente continue uma delas: /devolver <número>.",
        "en": "The number is working again. While it was disconnected, {count} conversations got no answer:\n{list}\nAnswer each one from the phone. To let the assistant go on with one of them: /handback <number>.",
    },
    "number_back_one": {
        "pt": "O número voltou a funcionar. Enquanto ele esteve desconectado, uma conversa ficou sem resposta:\n{list}\nResponda pelo celular. Se quiser que o assistente continue: /devolver <número>.",
        "en": "The number is working again. While it was disconnected, one conversation got no answer:\n{list}\nAnswer it from the phone. To let the assistant go on with it: /handback <number>.",
    },
    "number_back_more": {"pt": "e mais {count}", "en": "and {count} more"},
    "reason_automatic_failed": {
        "pt": "a resposta automática falhou",
        "en": "the automatic answer failed",
    },
    "reason_empty_decision": {
        "pt": "o assistente não soube como responder",
        "en": "the assistant did not know how to answer",
    },
    "reason_price_unsure": {
        "pt": "a conversa envolve preço, plano ou prazo e precisa de uma pessoa",
        "en": "the conversation involves price, plan or retention time and needs a person",
    },
    "reason_silence_refused": {
        "pt": "a mensagem do cliente tem mais do que um agradecimento e o assistente não respondeu",
        "en": "the customer's message has more than a thank you, and the assistant did not answer",
    },
}


def t(key: str, lang: Lang, **fields: str) -> str:
    """The text for ``key`` in ``lang`` with ``fields`` filled in."""
    return STRINGS[key][lang].format(**fields)


from tn_assist.i18n_console import CONSOLE_STRINGS  # noqa: E402
from tn_assist.i18n_doctor import DOCTOR_STRINGS  # noqa: E402

STRINGS.update(CONSOLE_STRINGS)
STRINGS.update(DOCTOR_STRINGS)
