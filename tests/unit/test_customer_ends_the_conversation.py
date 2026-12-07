"""The customer ends the conversation: say goodbye, or say nothing, and never reopen it.

Seen on WhatsApp: a customer waiting for a person wrote that there was nothing else, that they would
wait and "see you", and got "to get ahead, tell me what you need".
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from tests.support.fakes import FakeHarness
from tests.unit.test_console_keeps_replies import Rig
from tests.unit.test_resolves import ANA, customer, got, say, told, waiting
from tn_assist.i18n import t
from tn_assist.state import ContactState, load_state

ROOT = Path(__file__).resolve().parents[2]
GOODBYE = "Não tenho nada mais para tratar além disso. Vou aguardar. Obrigado e até mais"


TOLD = t("waiting_default", "pt")


@pytest.mark.parametrize(
    "words",
    [
        GOODBYE,
        # not goodbyes: code does not guess, so these never get a goodbye either
        "alô, o produto chegou quebrado, o que eu faço?",
        "e o pedido chegou errado",
    ],
)
def test_a_refused_silence_while_waiting_asks_nothing_and_dismisses_nobody(
    tmp_path: Path, words: str
) -> None:
    rig = waiting(tmp_path)
    customer(rig, words, FakeHarness(say(None, no_reply_needed=True)))
    assert got(rig)[-1] == TOLD
    assert load_state(rig.ws, ANA).state is ContactState.HANDOFF
    assert words[:20] in told(rig)[-1]


def test_a_model_with_no_words_while_waiting_asks_for_nothing(tmp_path: Path) -> None:
    rig = waiting(tmp_path)
    rig.at += timedelta(minutes=30)  # a nudge is a wait of some time
    customer(rig, "alguma novidade", FakeHarness(say(None)))
    assert got(rig)[-1] == t("waiting_sorry", "pt")  # a nudge: the wait is acknowledged
    customer(rig, "pode me dizer como funciona o envio", FakeHarness(say(None)))
    assert got(rig)[-1] == TOLD


def test_the_same_line_is_not_said_twice_in_a_row(tmp_path: Path) -> None:
    rig = waiting(tmp_path)
    customer(rig, GOODBYE, FakeHarness(say(None, no_reply_needed=True)))
    customer(rig, "então tá, fico no aguardo, até", FakeHarness(say(None, no_reply_needed=True)))
    sent = got(rig)
    assert sent.count(TOLD) == 1
    assert len(sent) == len(set(sent))  # no line twice; the second turn used another wording


def test_a_refused_silence_with_no_call_open_calls_a_person_and_asks_nothing(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(rig, GOODBYE, FakeHarness(say(None, no_reply_needed=True)))
    assert got(rig) == [t("handoff_quiet", "pt")]
    assert load_state(rig.ws, ANA).state is ContactState.HANDOFF


def test_a_refused_silence_over_a_question_still_invites_the_customer_to_go_on(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(rig, "e o frete?", FakeHarness(say(None, no_reply_needed=True)))
    assert got(rig)[-1] == t("handoff_default", "pt")


OWN = "https://turbonotify.com/pricing"


@pytest.mark.parametrize(
    "words, answer, extra",
    [
        ("por quanto tempo o texto fica guardado?", "Certo!", {"about_retention": True}),
        ("quanto custa o plano?", "Ok!", {"about_plans": True}),
        ("quanto custa o plano? até mais", "Até mais!", {"about_plans": True}),
        ("fui cobrado duas vezes no plano", "Ok, até mais!", {"about_plans": False}),
        # a goodbye-like phrase never carries a report or a request past the price guard
        (
            "fui cobrado duas vezes no plano, vou esperar o estorno",
            "Ok, até mais!",
            {"about_plans": False},
        ),
        ("preciso do reembolso até amanhã", "Combinado, até mais!", {"about_plans": False}),
        (
            "paguei o plano e não liberou. no aguardo",
            "Combinado, até logo!",
            {"about_plans": False},
        ),
        ("me passa o preço do plano. no aguardo", "Combinado, até mais!", {"about_plans": True}),
        ("quanto custa o plano. até mais", "Até mais!", {"about_plans": True}),
    ],
)
def test_a_filler_never_stands_in_for_the_price_or_retention_answer(
    tmp_path: Path, words: str, answer: str, extra: dict[str, bool]
) -> None:
    rig = Rig(tmp_path, ai_notice=False, own_platform=OWN)
    customer(rig, words, FakeHarness(say(answer, **extra)))
    assert got(rig)[-1] != answer


def test_a_waiting_customer_who_asked_nothing_is_not_told_a_second_call_was_made(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False, own_platform=OWN)
    call = {"reason": "quer uma pessoa", "summary": "quer falar", "urgency": "normal"}
    customer(
        rig,
        "quero falar com uma pessoa",
        FakeHarness(say("Chamei.", escalate=call, about_plans=False)),
    )
    assert load_state(rig.ws, ANA).state is ContactState.HANDOFF
    customer(
        rig,
        "vou pensar no plano e depois falo. até mais",
        FakeHarness(say("Tudo bem.", about_plans=False)),
    )
    assert got(rig)[-1] == TOLD


@pytest.mark.parametrize("page", ["contact-turn.md", "escalation.md"])
def test_the_references_say_the_same(page: str) -> None:
    text = (ROOT / "skills" / "virtual-attendant" / "references" / page).read_text(encoding="utf-8")
    assert "short goodbye" in text


def test_a_report_that_ends_in_a_goodbye_is_not_a_goodbye_in_any_text_that_says_the_rule() -> None:
    skill = ROOT / "skills" / "virtual-attendant"
    rule = "is not a goodbye, even when it ends with one: follow the other rules for it."
    for page in (
        "scripts/tn_assist/pack.py",
        "references/contact-turn.md",
        "references/escalation.md",
    ):
        assert rule in (skill / page).read_text(encoding="utf-8"), page
