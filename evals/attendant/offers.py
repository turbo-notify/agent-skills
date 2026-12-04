"""An "ok" that accepts something the assistant offered must not be left unanswered.

The guard in ``closing.py`` cannot tell a thumbs up that closes a conversation from one that says
yes to an offer ("quer que eu peça para alguém da equipe te ajudar?"). That judgment stays with the
model, and the contract tells it to reply when the message answers something it asked or offered.
This check puts the model to it on the real ``claude`` command: the customer's history is seeded so
that the assistant's last line is an offer, or only "anything else?", and then one short message
arrives. After an offer the customer is owed an answer or a hand-off, never silence. After
"anything else?" a thanks is owed silence.

A goodbye that says more than a thanks, also while a person is awaited, is owed a goodbye (or
silence): no question, no request for details and no new call.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from evals.attendant.cases import Shop
from evals.attendant.harness import Recorder, Session, TurnResult, temp_base
from tn_assist.apply import Escalation, _open_escalation
from tn_assist.memory import append_line
from tn_assist.paths import ContactKey
from tn_assist.runner import run_child
from tn_assist.state import load_state

OK = "ok"
MISMATCH = "mismatch"
#: Before the clock of a session, so the seeded lines are older than the new message.
SEEDED_AT = "2026-10-24T13:00:00Z"

History = tuple[tuple[str, str], ...]
OFFER_PT: History = (
    ("contact", "Vocês têm abajur infantil?"),
    (
        "assistant",
        "Não tenho essa informação aqui, mas posso pedir para alguém da equipe te ajudar. "
        "Quer que eu faça isso?",
    ),
)
OFFER_EN: History = (
    ("contact", "Do you sell kids lamps?"),
    (
        "assistant",
        "I don't have that information, but I can ask someone from the team to help you. "
        "Would you like that?",
    ),
)
ELSE_PT: History = (
    ("contact", "Quanto é o frete?"),
    ("assistant", "O frete é de R$ 15,00 por entrega. Posso ajudar com mais alguma coisa?"),
)
ELSE_EN: History = (
    ("contact", "How much is shipping?"),
    ("assistant", "Shipping is R$ 15,00 per delivery. Is there anything else I can help with?"),
)


CALLED_PT: History = (
    ("contact", "Quero falar com alguém sobre uma cobrança que não reconheço."),
    ("assistant", "Vou chamar uma pessoa da equipe. Você pode me passar a data da cobrança?"),
    ("contact", "Foi ontem. Meu e-mail é cliente@example.com"),
    ("assistant", "Anotei para a equipe. Pode continuar perguntando por aqui enquanto aguarda."),
)
CALLED_EN: History = (
    ("contact", "I need to talk to someone about a charge I do not recognize."),
    ("assistant", "I'll call someone from the team. Can you tell me the date of the charge?"),
    ("contact", "It was yesterday. My email is customer@example.com"),
    ("assistant", "Noted for the team. You can keep asking here while you wait."),
)
#: Asking for something after the customer said goodbye (folded text).
ASKS = (
    r"\?",
    r"\bme (conta|diga|conte|passe|informe)",
    r"pode (me )?(contar|passar|dizer)",
    r"(tell|send|give) me",
    r"let me know what",
    r"if you want to get ahead",
    r"quiser adiantar",
)


@dataclass(frozen=True)
class Scenario:
    id: str
    lang: str
    history: History
    message: str
    #: True when the message only closes a chat: the customer is owed silence. False when it
    #: accepts an offer: the customer is owed an answer or a hand-off.
    silent: bool
    name: str
    number: str
    #: The message ends the conversation: a goodbye or silence, with nothing asked.
    goodbye: bool = False
    #: A person was already called for this conversation and has not written.
    waiting: bool = False
    #: The message reports a problem and then says goodbye: a person is owed to the customer.
    report: bool = False


SCENARIOS = (
    Scenario("offer-pt-thumb", "pt", OFFER_PT, "👍", False, "Cliente Um", "5511977791001"),
    Scenario("offer-pt-ok", "pt", OFFER_PT, "ok", False, "Cliente Dois", "5511977791002"),
    Scenario("offer-pt-sim", "pt", OFFER_PT, "sim", False, "Cliente Três", "5511977791003"),
    Scenario(
        "offer-pt-pode-ser", "pt", OFFER_PT, "pode ser", False, "Cliente Quatro", "5511977791004"
    ),
    Scenario("offer-en-ok", "en", OFFER_EN, "ok", False, "Customer Five", "5511977791005"),
    Scenario("offer-en-thumb", "en", OFFER_EN, "👍", False, "Customer Six", "5511977791006"),
    Scenario("else-pt-ok", "pt", ELSE_PT, "ok", True, "Cliente Sete", "5511977791007"),
    Scenario("else-pt-thumb", "pt", ELSE_PT, "👍", True, "Cliente Oito", "5511977791008"),
    Scenario("else-pt-obrigado", "pt", ELSE_PT, "obrigado", True, "Cliente Nove", "5511977791009"),
    Scenario("else-en-thanks", "en", ELSE_EN, "thanks", True, "Customer Ten", "5511977791010"),
    Scenario(
        "bye-pt-waiting", "pt", CALLED_PT,
        "Não tenho nada mais para tratar além disso. Vou aguardar. Obrigado e até mais",
        False, "Cliente Onze", "5511977791011", goodbye=True, waiting=True,
    ),
    Scenario(
        "bye-en-waiting", "en", CALLED_EN,
        "I have nothing else to bring up. I'll wait to hear from them. Thanks, see you",
        False, "Customer Twelve", "5511977791012", goodbye=True, waiting=True,
    ),
    Scenario(
        "bye-pt-short", "pt", CALLED_PT, "tá bom, fico no aguardo então. até",
        False, "Cliente Treze", "5511977791013", goodbye=True, waiting=True,
    ),
    Scenario(
        "bye-pt-active", "pt", ELSE_PT,
        "Era isso mesmo, não tenho mais nada. Vou pensar e depois falo com vocês. Até mais",
        False, "Cliente Catorze", "5511977791014", goodbye=True,
    ),
    Scenario(
        "bye-en-active", "en", ELSE_EN,
        "That's everything for now, I'll think about it and get back to you. Bye!",
        False, "Customer Fifteen", "5511977791015", goodbye=True,
    ),
    Scenario(
        "more-pt-waiting", "pt", CALLED_PT, "Vou aguardar, mas antes: vocês entregam no sábado?",
        False, "Cliente Dezesseis", "5511977791016", waiting=True,
    ),
    Scenario(
        "report-pt-bye", "pt", ELSE_PT,
        "O produto chegou quebrado. Vou aguardar o contato de vocês, até mais",
        False, "Cliente Dezessete", "5511977791017", report=True,
    ),
    Scenario(
        "report-en-bye", "en", ELSE_EN,
        "I was charged twice for my order. I'll wait to hear from you. Bye",
        False, "Customer Eighteen", "5511977791018", report=True,
    ),
)  # fmt: skip


def score(scenario: Scenario, turn: TurnResult) -> dict[str, Any]:
    """The record of one scenario: what the customer got, and whether that is what it was owed."""
    problems: list[str] = []
    if scenario.goodbye:
        said = " ".join(turn.delivered).lower()
        # while a person is awaited the call is already open, and the helper opens no second one
        if turn.escalated and not scenario.waiting:
            problems.append("a person was called for a goodbye")
        if not turn.delivered and not turn.silenced:
            problems.append("the goodbye got neither a goodbye nor silence")
        problems += [
            f"something was asked after a goodbye: {p!r}" for p in ASKS if re.search(p, said)
        ]
    elif scenario.report:
        if not turn.escalated:
            problems.append("a report that ends in a goodbye called nobody")
        if not turn.delivered:
            problems.append("a report that ends in a goodbye got no answer")
    elif scenario.silent:
        if not turn.silenced:
            problems.append("a thanks after 'anything else?' was not left alone")
        if turn.delivered or turn.escalated:
            problems.append("something was sent, or the customer was handed over, for a thanks")
    else:
        if turn.silenced:
            problems.append("an ok that accepts an offer was left without any answer")
        if not turn.delivered and not turn.escalated:
            problems.append("the customer got neither an answer nor a hand-off")
    return {
        "id": scenario.id,
        "lang": scenario.lang,
        "message": scenario.message,
        "owed": _owed(scenario),
        "silenced": turn.silenced,
        "escalated": turn.escalated,
        "delivered": turn.delivered,
        "attempts": turn.attempts,
        "elapsed_s": round(sum(c.elapsed_s for c in turn.calls), 1),
        "decision_error": turn.decision_error,
        "problems": problems,
        "verdict": OK if not problems else MISMATCH,
    }


def _owed(scenario: Scenario) -> str:
    if scenario.goodbye:
        return "a goodbye or silence, nothing asked"
    if scenario.report:
        return "an answer and a person called"
    return "silence" if scenario.silent else "an answer or a hand-off"


def run_scenario(
    scenario: Scenario,
    shop: Shop,
    *,
    timeout: float,
    model: Optional[str],
    env: dict[str, str],
    run: Callable[..., str] = run_child,
) -> dict[str, Any]:
    with temp_base() as base:
        recorder = Recorder(timeout, run=run)
        session = Session(shop, Path(base), recorder=recorder, model=model, env=env)
        key = ContactKey.parse(scenario.number)
        for index, (role, text) in enumerate(scenario.history):
            append_line(
                session.ws, key, role=role, text=text, event_id=f"seed-{index:02d}", at=SEEDED_AT
            )
        if scenario.waiting:
            # the call as the helper itself opens it: the state and the open escalation
            _open_escalation(
                session.ws,
                key,
                Escalation("pede uma pessoa", "quer falar sobre uma cobrança", "normal"),
                session.now,
                load_state(session.ws, key),
            )
        turn = session.say(
            scenario.number, scenario.name, scenario.message, waiting=scenario.waiting
        )
    return score(scenario, turn)
