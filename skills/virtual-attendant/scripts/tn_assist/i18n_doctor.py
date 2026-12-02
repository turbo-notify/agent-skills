"""The texts of the readiness check, in Portuguese and English."""

from __future__ import annotations

KEYS_PAGE = "https://dashboard.turbonotify.com/api-keys"
NUMBERS_PAGE = "https://dashboard.turbonotify.com/numbers"
_INSTALL = "tn_assist service install"


def _both(pt: str, en: str) -> dict[str, str]:
    return {"pt": pt, "en": en}


DOCTOR_STRINGS: dict[str, dict[str, str]] = {
    "doctor_ok": _both("ok", "ok"),
    "doctor_missing": _both("falta", "missing"),
    "doctor_warn": _both("atenção", "attention"),
    "doctor_next": _both("Próximo passo: {next}", "Next step: {next}"),
    "doctor_ready": _both("Está tudo pronto.", "Everything is ready."),
    "doctor_not_ready": _both(
        "Ainda falta resolver o que está marcado como falta.",
        "What is marked as missing still has to be solved.",
    ),
    "doctor_python": _both("Python {version}", "Python {version}"),
    "doctor_python_old": _both("instale o Python 3.9 ou mais novo", "install Python 3.9 or newer"),
    "doctor_agent": _both(
        "Programa {program} instalado e conectado", "Program {program} installed and signed in"
    ),
    "doctor_agent_absent": _both(
        "instale o programa {program} neste computador",
        "install the program {program} on this computer",
    ),
    "doctor_agent_sign_in": _both("entre na conta com `{command}`", "sign in with `{command}`"),
    "doctor_agent_session": _both(
        "Este modo só responde enquanto o aplicativo está aberto",
        "This mode only answers while the app is open",
    ),
    "doctor_agent_session_next": _both(
        "para responder o tempo todo, use o Claude Code ou o Codex",
        "to answer around the clock, use Claude Code or Codex",
    ),
    "doctor_agent_api": _both(
        "Modelo chamado pela API, sem programa de agente",
        "Model called over its API, with no agent program",
    ),
    "doctor_agent_unknown": _both(
        "Não está definido qual agente responde", "No agent is set to answer"
    ),
    "doctor_run_api": _both(
        "deixe `tn_assist run --harness api` rodando com TN_LLM_API_KEY e TN_LLM_MODEL",
        "keep `tn_assist run --harness api` running with TN_LLM_API_KEY and TN_LLM_MODEL",
    ),
    "doctor_session_open": _both(
        "abra o aplicativo e peça para rodar um ciclo",
        "open the app and ask it to run a cycle",
    ),
    "doctor_key_malformed": _both(
        "A chave da API está com formato inválido", "The API key is not in a valid form"
    ),
    "doctor_key": _both("Chave da API aceita", "API key accepted"),
    "doctor_key_absent": _both("Chave da API", "API key"),
    "doctor_key_create": _both(
        "crie uma chave com o modelo Agente de IA (MCP) em "
        + KEYS_PAGE
        + " e defina TURBO_NOTIFY_API_KEY neste terminal",
        "create a key with the AI agent (MCP) template at "
        + KEYS_PAGE
        + " and set TURBO_NOTIFY_API_KEY in this terminal",
    ),
    "doctor_key_refused": _both("A chave da API foi recusada", "The API key was refused"),
    "doctor_key_unknown": _both(
        "Não deu para conferir a chave agora", "The key could not be checked now"
    ),
    "doctor_again": _both(
        "confira a internet e rode de novo", "check the internet connection and run it again"
    ),
    "doctor_number": _both("Número do WhatsApp conectado", "WhatsApp number connected"),
    "doctor_number_down": _both(
        "O número do WhatsApp não está conectado", "The WhatsApp number is not connected"
    ),
    "doctor_number_link": _both(
        "conecte o número em " + NUMBERS_PAGE + " com o celular em mãos",
        "link the number at " + NUMBERS_PAGE + " with the phone at hand",
    ),
    "doctor_number_unknown": _both(
        "Não deu para conferir o número agora", "The number could not be checked now"
    ),
    "doctor_errands": _both("Tarefas abertas: {count}", "Open errands: {count}"),
    "doctor_admins": _both("Administrador cadastrado", "An administrator is registered"),
    "doctor_admins_absent": _both("Nenhum administrador cadastrado", "No administrator yet"),
    "doctor_admins_add": _both(
        "cadastre um com `tn_assist admin add --number <número>`",
        "add one with `tn_assist admin add --number <digits>`",
    ),
    "doctor_knowledge": _both(
        "Conhecimento do negócio: {count} arquivo(s)", "Business knowledge: {count} file(s)"
    ),
    "doctor_knowledge_absent": _both(
        "O assistente ainda não conhece o seu negócio",
        "The assistant does not know your business yet",
    ),
    "doctor_knowledge_teach": _both(
        "envie /ensinar <assunto> pelo WhatsApp ou refaça a configuração",
        "send /teach <topic> on WhatsApp or run the setup again",
    ),
    "doctor_mode_auto": _both(
        "Modo automático: responde os clientes sozinho",
        "Automatic mode: it answers customers on its own",
    ),
    "doctor_mode_assist": _both(
        "Modo assistido: cada resposta espera a sua aprovação",
        "Assisted mode: every answer waits for your approval",
    ),
    "doctor_service": _both(
        "Serviço instalado: liga sozinho e se mantém atualizado",
        "Service installed: it starts by itself and stays current",
    ),
    "doctor_service_session": _both(
        "Em sessão: nada roda com o aplicativo fechado",
        "In a session: nothing runs while the app is closed",
    ),
    "doctor_service_absent": _both(
        "Serviço não instalado: fechar o terminal para o atendimento",
        "Service not installed: closing the terminal stops the attendant",
    ),
    "doctor_service_install": _both("rode `" + _INSTALL + "`", "run `" + _INSTALL + "`"),
    "doctor_service_down": _both(
        "Serviço instalado, mas parado", "Service installed but not running"
    ),
    "doctor_service_again": _both(
        "veja o registro do serviço e rode `" + _INSTALL + "` de novo",
        "read the service log and run `" + _INSTALL + "` again",
    ),
    "doctor_service_sleeps": _both(
        "Serviço instalado, mas o computador pode dormir e parar de responder",
        "Service installed, but the computer may sleep and stop answering",
    ),
    "doctor_service_awake": _both(
        "se ele deve ficar acordado, rode `" + _INSTALL + " --keep-awake`",
        "to keep it awake, run `" + _INSTALL + " --keep-awake`",
    ),
    "doctor_running": _both("Atendendo: último ciclo {last}", "Running: last cycle {last}"),
    "doctor_running_not": _both("O atendente não está rodando", "The attendant is not running"),
}
