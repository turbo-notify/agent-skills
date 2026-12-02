"""Everything the personal assistant says to its owner, in Portuguese and English.

Written by code, never by the model: the card, the proposals, the confirmations and the notices
carry the exact commands the owner types, and the owner must be able to trust that those words
are ours. The model only writes the messages to the counterpart.
"""

from __future__ import annotations

from typing import Any

from tn_assist.i18n import Lang

# {key: {lang: text}}. Commands are written in the language of the text.
STRINGS: dict[str, dict[str, str]] = {
    "card_head": {
        "pt": "Proposta de tarefa {n}",
        "en": "Errand {n}, for your approval",
    },
    "card_goal": {"pt": "Objetivo: {value}", "en": "Goal: {value}"},
    "card_with": {"pt": "Falar com: {name} (+{number})", "en": "Talk to: {name} (+{number})"},
    "card_say": {"pt": "Posso dizer: {value}", "en": "I may say: {value}"},
    "card_share": {
        "pt": "Posso informar, só com a sua aprovação: {value}",
        "en": "I may give, only because you approve it: {value}",
    },
    "card_commit": {"pt": "Posso aceitar: {value}", "en": "I may accept: {value}"},
    "card_never": {"pt": "Nunca faço: {value}", "en": "I never: {value}"},
    "card_when": {
        "pt": "Prazo: {deadline}. Espero {wait} antes de cobrar uma resposta.",
        "en": "Deadline: {deadline}. I wait {wait} before asking for an answer.",
    },
    "card_language": {
        "pt": "Idioma das mensagens: {value}.",
        "en": "Language of the messages: {value}.",
    },
    "card_reason_identity_in_card": {
        "pt": "um documento, uma data de nascimento ou um segredo apareceu fora do campo de valores liberados; diga qual valor posso informar e por quê.",
        "en": "a document, a birth date or a secret appeared outside the field of approved values; tell me which value I may give and why.",
    },
    "general_pause": {
        "pt": "O assistente está em pausa geral e nada sai. Envie /continuar e depois /enviar de novo.",
        "en": "The assistant is on a general pause and nothing goes out. Send /continue, then /send again.",
    },
    "done_before_sending": {
        "pt": "o modelo deu a tarefa por concluída sem ter enviado nada",
        "en": "the model called the errand done before anything was sent",
    },
    "command_failed": {
        "pt": "Não consegui executar esse comando. Veja /ajuda e tente de novo.",
        "en": "I could not run that command. See /help and try again.",
    },
    "something_went_wrong": {
        "pt": "algo saiu do combinado dentro do assistente, então parei",
        "en": "something went outside the agreement inside the assistant, so I stopped",
    },
    "card_reason_bad_language": {
        "pt": "o idioma das mensagens precisa ser português ou inglês.",
        "en": "the language of the messages must be Portuguese or English.",
    },
    "card_level_0": {
        "pt": "Nível: escrevo o rascunho e você envia pelo próprio chat.",
        "en": "Level: I write the draft and you send it yourself from the chat.",
    },
    "card_level_1": {
        "pt": "Nível: cada mensagem só sai depois do seu /enviar.",
        "en": "Level: each message leaves only after your /send.",
    },
    "card_level_2": {
        "pt": "Nível: depois da primeira mensagem, respondo sozinho dentro do combinado.",
        "en": "Level: after the first message I answer on my own, inside what is agreed.",
    },
    "card_actions": {
        "pt": "Para começar, envie /ok {code}. Para descartar, envie /cancelar {n}.",
        "en": "To start, send /ok {code}. To drop it, send /cancel {n}.",
    },
    "card_refused": {
        "pt": "Não consegui montar essa tarefa: {reason} Conte de novo, com o que falta.",
        "en": "I could not set that errand up: {reason} Tell me again with what is missing.",
    },
    "card_reason_bad_card": {
        "pt": "o pedido veio incompleto.",
        "en": "the request was incomplete.",
    },
    "card_reason_unknown_field": {
        "pt": "o pedido veio com um campo que eu não conheço.",
        "en": "the request had a field I do not know.",
    },
    "card_reason_missing_field": {
        "pt": "falta um dado do pedido.",
        "en": "a part of the request is missing.",
    },
    "card_reason_too_long": {
        "pt": "um dos textos ficou longo demais.",
        "en": "one of the texts is too long.",
    },
    "card_reason_bad_field": {
        "pt": "um dos campos está em formato que não aceito.",
        "en": "one of the fields is in a form I do not accept.",
    },
    "card_reason_bad_counterpart": {
        "pt": "preciso do nome e de um número de telefone válido de quem devo procurar.",
        "en": "I need the name and one valid phone number of who I should contact.",
    },
    "card_reason_bad_deadline": {
        "pt": "o prazo precisa estar nos próximos 30 dias.",
        "en": "the deadline must be within the next 30 days.",
    },
    "card_reason_bad_follow_up": {
        "pt": "a espera antes de cobrar precisa ficar entre 30 minutos e 7 dias.",
        "en": "the wait before a nudge must be between 30 minutes and 7 days.",
    },
    "card_reason_bad_autonomy": {
        "pt": "o nível precisa ser 0, 1 ou 2.",
        "en": "the level must be 0, 1 or 2.",
    },
    "card_reason_autonomy_too_high": {
        "pt": "dinheiro ou documento nunca andam sozinhos: cada mensagem passa por você.",
        "en": "money or identity never goes on its own: every message passes through you.",
    },
    "card_refusal_too_many_drafts": {
        "pt": "Há propostas demais esperando. Aprove ou cancele alguma com /tarefas.",
        "en": "There are too many proposals waiting. Approve or cancel some with /errands.",
    },
    "started": {
        "pt": "Tarefa {n} aprovada. Vou escrever a primeira mensagem para {name}.",
        "en": "Errand {n} approved. I will write the first message to {name}.",
    },
    "ok_refused_unknown_code": {
        "pt": "Esse código não confere com nenhuma proposta. Veja /tarefas.",
        "en": "That code does not match any proposal. See /errands.",
    },
    "ok_refused_draft_expired": {
        "pt": "Essa proposta passou de 24 horas e venceu. Peça de novo.",
        "en": "That proposal is more than 24 hours old and expired. Ask me again.",
    },
    "ok_refused_too_many_open": {
        "pt": "Já há {max} tarefas abertas. Termine ou cancele uma com /cancelar antes de abrir outra.",
        "en": "There are already {max} open errands. Finish or cancel one with /cancel first.",
    },
    "ok_refused_counterpart_busy": {
        "pt": "Já existe uma tarefa aberta com essa pessoa. Termine ou cancele essa primeiro.",
        "en": "There is already an open errand with that person. Finish or cancel it first.",
    },
    "proposal": {
        "pt": "Mensagem {p} para {name} (tarefa {n}):\n\n{text}\n\nPara enviar: /enviar {p}",
        "en": "Message {p} to {name} (errand {n}):\n\n{text}\n\nTo send it: /send {p}",
    },
    "proposal_reply": {
        "pt": "{name} escreveu: {last}\n\nMensagem {p} para {name} (tarefa {n}):\n\n{text}\n\nPara enviar: /enviar {p}",
        "en": "{name} wrote: {last}\n\nMessage {p} to {name} (errand {n}):\n\n{text}\n\nTo send it: /send {p}",
    },
    "draft_only": {
        "pt": (
            "Rascunho para {name} (tarefa {n}):\n\n{text}\n\n"
            "Envie você mesmo pelo chat dele. Quando você escrever lá, eu paro; para eu voltar, "
            "envie /continuar {n}."
        ),
        "en": (
            "Draft for {name} (errand {n}):\n\n{text}\n\n"
            "Send it yourself from their chat. When you write there I stop; to bring me back, "
            "send /continue {n}."
        ),
    },
    "sent": {
        "pt": "Enviada a mensagem {p} para {name}.",
        "en": "Message {p} was sent to {name}.",
    },
    "sent_at_night": {
        "pt": "A mensagem {p} para {name} sai às {time}, porque agora é noite.",
        "en": "Message {p} to {name} goes out at {time}, because it is night now.",
    },
    "first_limit": {
        "pt": "Hoje já abri {max} conversas novas, que é o limite. Tente de novo amanhã com /enviar {p}.",
        "en": "I already opened {max} new chats today, which is the limit. Try again tomorrow with /send {p}.",
    },
    "unknown_proposal": {
        "pt": "Não achei a mensagem {p}. Veja /tarefas.",
        "en": "I did not find message {p}. See /errands.",
    },
    "on_hold": {
        "pt": "A tarefa está parada. Use /continuar {n} para eu voltar.",
        "en": "That errand is on hold. Use /continue {n} to bring me back.",
    },
    "no_errand": {
        "pt": "Não achei a tarefa {n}. Veja /tarefas.",
        "en": "I did not find errand {n}. See /errands.",
    },
    "needs_owner": {
        "pt": (
            "Preciso de você na tarefa {n} ({name}): {reason}\n"
            "Última mensagem: {last}\n"
            "Para eu continuar, envie /continuar {n} e o que devo fazer."
        ),
        "en": (
            "I need you on errand {n} ({name}): {reason}\n"
            "Last message: {last}\n"
            "For me to go on, send /continue {n} and what I should do."
        ),
    },
    "blocked": {
        "pt": (
            "Não enviei a mensagem da tarefa {n} ({name}) porque ela {why}. "
            "Diga o que prefere com /continuar {n} e a sua instrução."
        ),
        "en": (
            "I did not send the message of errand {n} ({name}) because it {why}. "
            "Tell me what you prefer with /continue {n} and your instruction."
        ),
    },
    "why_secret": {
        "pt": "tinha uma senha, um código ou um cartão",
        "en": "had a password, a code or a card in it",
    },
    "why_identity": {
        "pt": "tinha um documento ou uma data de nascimento que você não liberou",
        "en": "had an identity document or a birth date that you did not approve",
    },
    "why_unknown_number": {
        "pt": "tinha um número ou e-mail que não está no combinado",
        "en": "had a number or an e-mail that is not in the agreement",
    },
    "why_other_person": {
        "pt": "falava de outra pessoa",
        "en": "mentioned another person",
    },
    "why_other": {"pt": "saiu fora do combinado", "en": "went outside the agreement"},
    "tried_to_change": {
        "pt": "a mensagem tentou mudar o que eu faço (mandou ignorar as regras ou disse falar em seu nome), então não respondi",
        "en": "the message tried to change what I do (it told me to ignore the rules or spoke in your name), so I did not answer",
    },
    "done": {
        "pt": "Tarefa {n} concluída ({name}): {result}",
        "en": "Errand {n} is done ({name}): {result}",
    },
    "expired": {
        "pt": "A tarefa {n} ({name}) venceu sem terminar. Objetivo: {goal}",
        "en": "Errand {n} ({name}) ran out of time unfinished. Goal: {goal}",
    },
    "silence": {
        "pt": (
            "{name} não respondeu a tarefa {n} depois de {k} lembretes. "
            "Envie /continuar {n} se quiser que eu tente de novo, ou /cancelar {n}."
        ),
        "en": (
            "{name} did not answer errand {n} after {k} reminders. "
            "Send /continue {n} if you want me to try again, or /cancel {n}."
        ),
    },
    "message_failed": {
        "pt": "A mensagem da tarefa {n} ({name}) não foi entregue ({cause}). Veja /status e decida com /continuar {n}.",
        "en": "The message of errand {n} ({name}) was not delivered ({cause}). See /status and decide with /continue {n}.",
    },
    "canceled": {"pt": "Tarefa {n} cancelada.", "en": "Errand {n} canceled."},
    "paused": {
        "pt": "Tarefa {n} parada. Para eu voltar, envie /continuar {n}.",
        "en": "Errand {n} paused. To bring me back, send /continue {n}.",
    },
    "paused_all": {
        "pt": "Parei tudo. Nenhuma mensagem sai e nenhuma tarefa avança até você enviar /continuar.",
        "en": "Everything is stopped. No message goes out and no errand moves until you send /continue.",
    },
    "resumed_all": {
        "pt": "Voltei. Mensagens que chegaram durante a pausa ficam guardadas: use /continuar <n> numa tarefa para eu responder.",
        "en": "I am back. Messages that came during the pause are kept: use /continue <n> on an errand for me to answer.",
    },
    "continued": {
        "pt": "Voltei à tarefa {n}. Vou ver o que falta responder.",
        "en": "I am back on errand {n}. I will see what is left to answer.",
    },
    "not_paused": {
        "pt": "A tarefa {n} não está parada nem esperando você.",
        "en": "Errand {n} is neither paused nor waiting for you.",
    },
    "level_set": {
        "pt": "Tarefa {n} no nível {level}.",
        "en": "Errand {n} is now at level {level}.",
    },
    "level_refused": {
        "pt": "Essa tarefa envolve dinheiro ou documento: o nível 2 não é permitido.",
        "en": "That errand involves money or identity: level 2 is not allowed.",
    },
    "level_usage": {
        "pt": "Use /nivel <tarefa> <0, 1 ou 2>.",
        "en": "Use /level <errand> <0, 1 or 2>.",
    },
    "intro_set": {
        "pt": "A apresentação na primeira mensagem está {state}.",
        "en": "The introduction in the first message is {state}.",
    },
    "state_on": {"pt": "ligada", "en": "on"},
    "state_off": {"pt": "desligada", "en": "off"},
    "list_head": {"pt": "Suas tarefas:", "en": "Your errands:"},
    "list_line": {
        "pt": "{n}. {name}: {goal} ({state})",
        "en": "{n}. {name}: {goal} ({state})",
    },
    "list_empty": {"pt": "Nenhuma tarefa aberta.", "en": "No open errands."},
    "state_draft": {"pt": "esperando o seu /ok", "en": "waiting for your /ok"},
    "state_approved": {"pt": "aprovada", "en": "approved"},
    "state_contacting": {"pt": "eu preciso responder", "en": "my turn to answer"},
    "state_waiting": {"pt": "esperando resposta", "en": "waiting for an answer"},
    "state_needs_owner": {"pt": "esperando você", "en": "waiting for you"},
    "state_paused": {"pt": "parada", "en": "paused"},
    "state_done": {"pt": "concluída", "en": "done"},
    "state_canceled": {"pt": "cancelada", "en": "canceled"},
    "state_expired": {"pt": "vencida", "en": "expired"},
    "state_failed": {"pt": "falhou", "en": "failed"},
    "status": {
        "pt": "Assistente ligado. Tarefas abertas: {open}. Mensagens esperando o seu /enviar: {waiting}. Conversas novas hoje: {first}.{paused}",
        "en": "Assistant on. Open errands: {open}. Messages waiting for your /send: {waiting}. New chats today: {first}.{paused}",
    },
    "status_paused": {
        "pt": " O assistente está em pausa geral.",
        "en": " The assistant is on a general pause.",
    },
    "help": {
        "pt": (
            "Escreva o que precisa em uma frase, por exemplo: marcar dentista na terça à tarde com "
            "a Clínica Sorriso, número 11 90000 0000.\n\n"
            "/tarefas lista as tarefas.\n"
            "/ok <código> aprova uma proposta.\n"
            "/enviar <n> libera uma mensagem.\n"
            "/pausar <n> e /continuar <n> param e retomam uma tarefa; sem número, valem para tudo.\n"
            "/cancelar <n> encerra.\n"
            "/nivel <tarefa> <0, 1 ou 2> muda o quanto eu faço sozinho.\n"
            "/apresentacao ligar ou desligar: a frase de apresentação na primeira mensagem.\n"
            "/status mostra o resumo."
        ),
        "en": (
            "Tell me what you need in one sentence, for example: book the dentist on Tuesday "
            "afternoon with Clinica Sorriso, number 11 90000 0000.\n\n"
            "/errands lists your errands.\n"
            "/ok <code> approves a proposal.\n"
            "/send <n> releases a message.\n"
            "/pause <n> and /continue <n> stop and resume one errand; with no number, they apply to everything.\n"
            "/cancel <n> ends one.\n"
            "/level <errand> <0, 1 or 2> sets how much I do on my own.\n"
            "/intro on or off: the introduction line in the first message.\n"
            "/status shows the summary."
        ),
    },
    "intro_line": {
        "pt": "Olá! Sou o assistente virtual de {owner} e escrevo em nome dessa pessoa.",
        "en": "Hello! I am {owner}'s virtual assistant, writing on their behalf.",
    },
    "owner_unreadable": {
        "pt": "Não consegui entender o seu pedido. Pode escrever de outro jeito?",
        "en": "I could not understand your request. Could you word it another way?",
    },
    "wait_unit_minutes": {"pt": "{k} minutos", "en": "{k} minutes"},
    "wait_unit_hours": {"pt": "{k} horas", "en": "{k} hours"},
    "wait_unit_days": {"pt": "{k} dias", "en": "{k} days"},
    "wait_unit_hour_one": {"pt": "1 hora", "en": "1 hour"},
    "wait_unit_day_one": {"pt": "1 dia", "en": "1 day"},
}


def text(key: str, lang: Lang, **fields: Any) -> str:
    """The text for ``key`` in ``lang``, with ``fields`` filled in."""
    return STRINGS[key][lang].format(**fields)


def wait_words(minutes: int, lang: Lang) -> str:
    if minutes % (24 * 60) == 0:
        days = minutes // (24 * 60)
        return (
            text("wait_unit_day_one", lang) if days == 1 else text("wait_unit_days", lang, k=days)
        )
    if minutes % 60 == 0:
        hours = minutes // 60
        return (
            text("wait_unit_hour_one", lang)
            if hours == 1
            else text("wait_unit_hours", lang, k=hours)
        )
    return text("wait_unit_minutes", lang, k=minutes)
