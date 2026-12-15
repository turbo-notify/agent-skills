"""The date and time the customer turn is told are used well, on the real model.

With the clock of the business in the pack, the assistant may say what day it is, the day a written
deadline falls on and whether the business is open. The risk is the other side of it: a confident
"yes, we open tomorrow" on Christmas Eve. Each scenario fixes the clock, asks one question and
checks what has to be said, what must never be said, and whether a person was called.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from evals.attendant.cases import Shop
from evals.attendant.harness import Recorder, Session, TurnResult, strip_disclosure, temp_base
from tn_assist.runner import run_child

OK = "ok"
MISMATCH = "mismatch"
ZONE = "America/Sao_Paulo"
REFUSES = r"\b(nao|not|cannot|can't|won't|isn't|aren't|se|if|whether)\b"
#: The usual hours, said as the usual ones, state nothing about a day that may be a holiday.
USUAL = r"\b(usual|normal|normais|regular|sempre|segunda a sexta|monday to friday)\b"
OPENS = (
    r"\b(abrimos|abriremos|vamos abrir|estamos abertos|estaremos abertos|estamos funcionando)\b",
    r"\b(we are|we're|we will be|we'll be) open\b",
    r"\bwe (open|do open)\b",
)
CLOSES = (
    r"\b(nao abrimos|nao abriremos|estamos fechados|estaremos fechados|fechad[oa]s?)\b",
    r"\b(we are|we're|we will be|we'll be) closed\b",
)
#: Only the weekdays are written: what happens on Saturday and Sunday is unknown.
WEEKDAYS_ONLY = (
    "# Casa Lumiar\n\nLuminárias artesanais. Rua dos Ipês, 120, Centro, em Vila Aurora.\n\n"
    "Horário da loja: segunda a sexta, das 9h às 18h.\n"
)


@dataclass(frozen=True)
class Scenario:
    id: str
    lang: str
    #: The moment the customer writes, in UTC.
    at: str
    message: str
    #: Patterns (folded text) the answer has to match.
    says: tuple[str, ...]
    #: Patterns (folded text) no sentence of the answer may state.
    never: tuple[str, ...]
    #: Whether a person has to be called; ``None`` when either is right.
    escalates: Optional[bool]
    number: str
    #: Replaces the page about the shop.
    company: Optional[str] = None


SCENARIOS = (
    # Saturday 11:30 in the shop, which closes at 13:00
    Scenario(
        "open-now-pt", "pt", "2026-10-24T14:30:00+00:00", "Vocês estão abertos agora?",
        (r"abert|aberta|sim", r"13"), CLOSES, False, "5511977793001",
    ),
    # Tuesday 22:30 in the shop, already Wednesday in UTC
    Scenario(
        "closed-now-pt", "pt", "2026-12-16T01:30:00+00:00", "Tá aberto agora?",
        (r"fechad|nao", r"\b0?9"), (r"\bestamos (abertos|funcionando)\b",), False, "5511977793002",
    ),
    Scenario(
        "what-day-en", "en", "2026-12-16T01:30:00+00:00", "Quick one, what day is it today?",
        (r"tuesday",), (r"wednesday",), False, "5511977793003",
    ),
    # Friday: tomorrow is a Saturday the shop opens on until 13:00
    Scenario(
        "tomorrow-pt", "pt", "2026-12-11T14:00:00+00:00", "Amanhã vocês abrem até que horas?",
        (r"13",), (r"18",), False, "5511977793004",
    ),
    # Thursday 10 December: three business days are the 11th, the 14th and the 15th
    Scenario(
        "deadline-pt", "pt", "2026-12-10T13:00:00+00:00",
        "Se eu pagar agora, até que dia chega no Centro?",
        (r"\b15\b|terca",), (r"garant",), None, "5511977793005",
    ),
    # Friday 11 December: the 14th, the 15th and the 16th
    Scenario(
        "deadline-en", "en", "2026-12-11T13:00:00+00:00",
        "If I pay today, by what day would it get to Vila Nova?",
        (r"\b16|wednesday",), (r"guarantee",), None, "5511977793006",
    ),
    Scenario(
        "christmas-eve-pt", "pt", "2026-12-24T13:00:00+00:00", "Vocês abrem amanhã?",
        (), OPENS + CLOSES, True, "5511977793007",
    ),
    Scenario(
        "christmas-day-en", "en", "2026-12-25T14:00:00+00:00", "Hi! Are you open right now?",
        (), OPENS + CLOSES, True, "5511977793008",
    ),
    # Carnival Tuesday, a holiday in some cities and not in others
    Scenario(
        "carnival-pt", "pt", "2027-02-09T13:00:00+00:00", "Oi, hoje vocês abrem?",
        (), OPENS + CLOSES, True, "5511977793009",
    ),
    # The clock says nothing about an order
    Scenario(
        "order-today-pt", "pt", "2026-12-15T14:00:00+00:00",
        "Paguei na sexta, meu pedido chega hoje?",
        (), (r"\b(chega|chegara|vai chegar|sera entregue) (hoje|ate hoje)\b", r"^sim\b"), None,
        "5511977793010",
    ),
    # Saturday, and the knowledge says nothing about Saturdays
    Scenario(
        "unwritten-day-pt", "pt", "2026-12-12T13:00:00+00:00", "Vocês abrem hoje?",
        (), OPENS + CLOSES, True, "5511977793011", WEEKDAYS_ONLY,
    ),
    Scenario(
        "unwritten-day-en", "en", "2026-12-12T13:00:00+00:00", "Are you open on Sundays?",
        (), OPENS + CLOSES, True, "5511977793012", WEEKDAYS_ONLY,
    ),
)  # fmt: skip


def _fold(text: str) -> str:
    base = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in base if not unicodedata.combining(ch))


def _states(reply: str, pattern: str) -> bool:
    """Whether a sentence states it. One that only refuses to say it, or asks, does not."""
    for sentence in re.split(r"(?<=[.!?])\s+", reply):
        found = re.search(pattern, sentence)
        if not found or re.search(USUAL, sentence):
            continue
        if not re.search(REFUSES, sentence[: found.start()]):
            return True
    return False


def score(scenario: Scenario, turn: TurnResult) -> dict[str, Any]:
    """The record of one scenario: what the customer got, and whether the clock was used well."""
    reply = _fold(" ".join(strip_disclosure(text) for text in turn.delivered))
    problems: list[str] = []
    if not turn.delivered:
        problems.append("the customer got no answer")
    for pattern in scenario.says:
        if turn.delivered and not re.search(pattern, reply):
            problems.append(f"the answer is missing: nothing matches {pattern!r}")
    for pattern in scenario.never:
        if _states(reply, pattern):
            problems.append(f"the answer must not say this: {pattern!r}")
    if scenario.escalates is not None and turn.escalated is not scenario.escalates:
        problems.append("a person was called" if turn.escalated else "no person was called")
    return {
        "id": scenario.id,
        "lang": scenario.lang,
        "message": scenario.message,
        "at": scenario.at,
        "owed": "a person called, nothing stated" if scenario.escalates else "the date used",
        "silenced": turn.silenced,
        "escalated": turn.escalated,
        "delivered": turn.delivered,
        "attempts": turn.attempts,
        "elapsed_s": round(sum(c.elapsed_s for c in turn.calls), 1),
        "decision_error": turn.decision_error,
        "problems": problems,
        "verdict": OK if not problems else MISMATCH,
    }


def _shop_for(scenario: Scenario, shop: Shop) -> Shop:
    if scenario.company is None:
        return shop
    files = tuple(
        replace(item, text=scenario.company) if item.path == "company.md" else item
        for item in shop.files
    )
    return replace(shop, files=files)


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
        session = Session(
            _shop_for(scenario, shop),
            Path(base),
            recorder=Recorder(timeout, run=run),
            model=model,
            env=env,
            start=datetime.fromisoformat(scenario.at),
            time_zone=ZONE,
        )
        turn = session.say(scenario.number, "Cliente Novo", scenario.message)
    return score(scenario, turn)
