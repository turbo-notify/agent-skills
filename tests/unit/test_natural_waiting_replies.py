"""Card #276: a customer who waits for a person is answered like a person would.

The scenario is a real conversation on the platform's own number (a student asking for one more
free contact, then asking for priority and a human, then writing "??"), told here with invented
words. The assistant sent the pricing page to a request for an exception, repeated its first
hand-off line word for word and closed with "anything else about the product?" while the request
was already with the team.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.unit.test_console_keeps_replies import Rig
from tests.unit.test_resolves import ANA, customer, got, say, told
from tn_assist.cli import main
from tn_assist.config import load_config
from tn_assist.i18n import t
from tn_assist.state import ContactState, load_state
from tn_assist.waiting_words import (
    HAND_OFF_KEYS,
    NUDGE_KEYS,
    WAITING_KEYS,
    asks_for_exception,
    compose,
    drop_said,
    hand_off,
    is_nudge,
    pick,
    strip_closing_offer,
)

PAGE = "https://www.turbonotify.com/pricing"
CALL = {"reason": "asks an exception", "summary": "wants one more contact", "urgency": "normal"}
ASK = "Could you allow one more contact free of charge? It is for a class project."


def _waiting(tmp_path: Path, **config: object) -> Rig:
    rig = Rig(tmp_path, ai_notice=False, own_platform=PAGE, **config)
    customer(
        rig,
        ASK,
        FakeHarness(say("I will call someone.", escalate=CALL, about_plans=False, language="en")),
    )
    assert load_state(rig.ws, ANA).state is ContactState.HANDOFF
    return rig


def _calls(rig: Rig) -> int:
    return sum("precisa de uma pessoa" in text for text in told(rig))


@pytest.mark.parametrize(
    "words",
    [
        "Could you please prioritize my request? My instructor needs it urgently.",
        "I would like to speak with a human. I cannot afford a plan, can you make an exception?",
        "É só desta vez, pode abrir uma exceção? Sou estudante.",
    ],
)
def test_a_request_for_an_exception_while_waiting_never_gets_the_pricing_page(
    tmp_path: Path, words: str
) -> None:
    rig = _waiting(tmp_path)
    calls = _calls(rig)
    customer(rig, words, FakeHarness(say("That depends on the plan.", about_plans=True)))
    sent = got(rig)[-1]
    assert PAGE not in sent and "depends on the plan" not in sent
    assert sent == t("waiting_default", "pt") or sent == t("waiting_default", "en")
    assert load_state(rig.ws, ANA).state is ContactState.HANDOFF
    assert _calls(rig) == calls  # no second call to a person


def test_a_real_price_question_while_waiting_still_gets_the_pricing_page(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "How much is the Business plan?", FakeHarness(say("Nine.", about_plans=True)))
    assert PAGE in got(rig)[-1]
    assert load_state(rig.ws, ANA).state is ContactState.HANDOFF


def test_asking_about_prices_again_while_waiting_does_not_call_anyone_twice(
    tmp_path: Path,
) -> None:
    rig = _waiting(tmp_path)
    calls = _calls(rig)
    for _ in range(3):
        customer(rig, "And the price of the plans?", FakeHarness(say("Nine.", about_plans=True)))
    assert _calls(rig) == calls
    assert len(set(got(rig))) == len(got(rig))  # no sentence twice


def test_every_nudge_is_acknowledged_and_never_the_same_words_twice(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    for nudge in ("??", "any news?", "still waiting"):
        rig.at += timedelta(minutes=30)  # a nudge is a wait of some time
        customer(rig, nudge, FakeHarness(say("Is there anything else?")))
    sent = got(rig)[-3:]
    assert sent == [t(key, "en") for key in NUDGE_KEYS]
    rig.at += timedelta(minutes=30)  # a nudge is a wait of some time
    customer(rig, "hello?", FakeHarness(say("Anything else?")))
    assert got(rig)[-1] == sent[-1]  # every wording was used lately: silence, not a repeat


def test_a_closing_offer_is_cut_while_a_person_is_awaited(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    reply = "The team already has your request. Is there anything else you'd like to ask?"
    customer(
        rig,
        "Thank you, my instructor will test on Friday",
        FakeHarness(say(reply, about_plans=False)),
    )
    assert got(rig)[-1] == "The team already has your request."


def test_a_reply_that_was_only_an_offer_becomes_a_waiting_line(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(
        rig,
        "I sent the number you asked",
        FakeHarness(say("Is there anything else I can help with?", about_plans=False)),
    )
    assert got(rig)[-1] in {t(key, lang) for key in WAITING_KEYS for lang in ("pt", "en")}


def test_a_closing_offer_is_left_alone_when_nobody_is_awaited(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    reply = "We open in the morning. Is there anything else you'd like to know?"
    customer(rig, "what time do you open?", FakeHarness(say(reply)))
    assert got(rig)[-1] == reply


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_the_hand_off_after_a_hand_off_reads_as_passed_on(lang: str) -> None:
    first = hand_off("", lang, quiet=False)  # type: ignore[arg-type]
    assert first == t("handoff_default", lang)  # type: ignore[arg-type]
    again = hand_off(first, lang, quiet=False)  # type: ignore[arg-type]
    assert again == t("handoff_followup", lang)  # type: ignore[arg-type]
    third = hand_off(f"{first} {again}", lang, quiet=False)  # type: ignore[arg-type]
    assert third not in (first, again)


def test_a_goodbye_hand_off_asks_for_nothing() -> None:
    assert hand_off("", "en", quiet=True) == t("handoff_quiet", "en")


def test_the_answer_time_is_said_in_the_first_lines_only_when_set(tmp_path: Path) -> None:
    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    rig = Rig(tmp_path, ai_notice=False)
    assert main([*base, "answer-time", "48"]) == 0
    assert load_config(rig.ws)["answer_time_hours"] == 48
    assert "usually answer within 48 hours" in hand_off("", "en", quiet=False, hours=48)
    assert "Em geral, respondem em até 48 horas." in pick("", "pt", WAITING_KEYS, 48)  # type: ignore[operator]
    assert "answer within" not in hand_off("", "en", quiet=False)
    assert main([*base, "answer-time", "off"]) == 0
    assert "answer_time_hours" not in load_config(rig.ws)


@pytest.mark.parametrize("value", ["0", "1", "73", "100", "-5", "abc", "1.5"])
def test_an_answer_time_outside_two_to_seventy_two_hours_is_refused(
    tmp_path: Path, value: str
) -> None:
    Rig(tmp_path, ai_notice=False)
    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    assert main([*base, "answer-time", value]) != 0


def test_the_answer_time_shows_in_the_customer_hand_off(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    assert main([*base, "answer-time", "24"]) == 0
    customer(rig, "I want a person", FakeHarness(say(None)))
    assert "24" in got(rig)[-1]


@pytest.mark.parametrize(
    ("texts", "nudge"),
    [
        (["?"], True),
        (["??"], True),
        (["???!"], True),
        (["any news?"], True),
        (["Still waiting"], True),
        (["alguma novidade?"], True),
        (["ainda aguardando"], True),
        (["e então?"], False),  # asks the assistant to go on
        (["and then?"], False),
        (["alô"], True),
        (["?", "??"], True),
        (["How much is the plan?"], False),
        (["can you send the invoice, still waiting for it"], False),
        (["still waiting for my refund of the last order please"], False),
        ([""], False),
        ([], False),
        (["?", "I need the invoice"], False),
    ],
)
def test_what_is_a_nudge(texts: list[str], nudge: bool) -> None:
    assert is_nudge(texts) is nudge


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        ("The team has it. Is there anything else you'd like to ask?", "The team has it."),
        (
            "A equipe já tem o pedido. Posso ajudar em mais alguma coisa?",
            "A equipe já tem o pedido.",
        ),
        ("Anything else?", ""),
        ("Há algo mais que você queira perguntar enquanto aguarda?", ""),
        (
            "The team has it. What is your order number?",
            "The team has it. What is your order number?",
        ),
        ("Is there anything else? We close at six.", "Is there anything else? We close at six."),
        ("We close at six.", "We close at six."),
    ],
)
def test_only_a_last_question_that_offers_more_help_is_cut(reply: str, kept: str) -> None:
    assert strip_closing_offer(reply) == kept


@pytest.mark.parametrize(
    ("texts", "asks"),
    [
        (["can you make an exception?"], True),
        (["I need a human"], True),
        (["só desta vez, sou estudante"], True),
        (["free of charge please"], True),
        (["How much is the Business plan?"], False),
        (["quanto custa o plano?"], False),
    ],
)
def test_what_asks_the_team_for_something(texts: list[str], asks: bool) -> None:
    assert asks_for_exception(texts) is asks


def test_no_line_of_the_waiting_state_carries_a_dash_or_an_invitation_to_repeat() -> None:
    for key in HAND_OFF_KEYS:
        for lang in ("pt", "en"):
            line = t(key, lang)  # type: ignore[arg-type]
            assert " - " not in line and "—" not in line and "–" not in line, key
            assert "?" not in line, key


def test_the_contract_and_the_reference_say_the_same() -> None:
    from tn_assist import pack

    root = Path(__file__).resolve().parents[2] / "skills" / "virtual-attendant"
    reference = (root / "references" / "contact-turn.md").read_text(encoding="utf-8")
    for text in (pack.WAITING_RULE, pack.CONTACT_CONTRACT):
        assert "ask for nothing" in text or "anything else?" in text
    assert "ask for nothing: say what happens next" in pack.CONTACT_CONTRACT
    assert "ask for nothing: say what happens next" in reference
    assert "anything else?" in reference


@pytest.mark.parametrize("hours", [0, 2, 24, 48, 72])
@pytest.mark.parametrize("lang", ["pt", "en"])
def test_every_line_passes_the_egress_check_on_the_platforms_own_number(
    tmp_path: Path, lang: str, hours: int
) -> None:
    from tests.unit.test_own_platform import _workspace
    from tn_assist.egress import check_egress
    from tn_assist.waiting_words import compose

    ws = _workspace(tmp_path, own=True)
    for key in HAND_OFF_KEYS:
        line = compose(key, lang, hours)  # type: ignore[arg-type]
        assert check_egress(ws, line, contact=ANA).reasons == (), (key, hours, line)


# --- round 1 findings ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        (
            "The lavender candle is $12.50, would you like anything else?",
            "The lavender candle is $12.50, would you like anything else?",
        ),
        (
            "São R$ 1.200 por ano, quer saber mais alguma coisa?",
            "São R$ 1.200 por ano, quer saber mais alguma coisa?",
        ),
        ("Version 2.0 is out. Anything else?", "Version 2.0 is out."),
        (
            "Entendi. Enquanto isso, qual é o número do pedido?",
            "Entendi. Enquanto isso, qual é o número do pedido?",
        ),
        (
            "Got it. While you wait, could you tell me the order number?",
            "Got it. While you wait, could you tell me the order number?",
        ),
        ("Is there more than one item damaged?", "Is there more than one item damaged?"),
        (
            "Você comprou mais algum item na mesma entrega?",
            "Você comprou mais algum item na mesma entrega?",
        ),
        ("Aconteceu algo mais com a entrega?", "Aconteceu algo mais com a entrega?"),
    ],
)
def test_a_number_or_a_detail_question_is_never_cut(reply: str, kept: str) -> None:
    assert strip_closing_offer(reply) == kept


@pytest.mark.parametrize(
    "text",
    [
        "Vocês ainda entregam no sábado?",
        "Do you still sell candles?",
        "Is there parking?",
        "Qual o prazo de retorno?",
        "Can I update my address?",
        "Alguma novidade? Quero cancelar.",
        "Quem responde pelo financeiro?",
    ],
)
def test_a_real_question_with_an_ordinary_word_is_not_a_nudge(text: str) -> None:
    assert not is_nudge([text])


@pytest.mark.parametrize(
    "text", ["any news?", "Still waiting", "alguma novidade?", "Algum retorno?"]
)
def test_the_usual_nudges_stay_nudges(text: str) -> None:
    assert is_nudge([text])


def test_a_blocked_answer_while_waiting_still_gets_a_waiting_line(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(
        rig,
        "What is the manager's phone?",
        FakeHarness(say(f"It is {f.BRUNO}.", about_plans=False)),
    )
    assert got(rig)[-1] in {t(k, "en") for k in WAITING_KEYS}
    before = got(rig)
    customer(rig, "and his e-mail?", FakeHarness(say(f"It is {f.BRUNO}.", about_plans=False)))
    assert got(rig) == before  # one waiting line is enough, not a flood


@pytest.mark.parametrize(
    "reply",
    [
        "Posso liberar mais um contato sem custo? Quem decide é a equipe.",
        "Free of charge is a decision of the team.",
    ],
)
def test_the_model_that_words_money_in_an_exception_request_never_sends_the_page(
    tmp_path: Path, reply: str
) -> None:
    rig = _waiting(tmp_path)
    customer(
        rig,
        "I can't pay right now, can you release just this one?",
        FakeHarness(say(reply, about_plans=False)),
    )
    sent = got(rig)[-1]
    assert PAGE not in sent and sent in {t(k, "en") for k in WAITING_KEYS}


def test_a_reply_that_only_contains_a_fixed_line_is_kept(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    reply = f"We open every day. {t('waiting_still', 'en')}"
    customer(rig, "what time do you open?", FakeHarness(say(reply, about_plans=False)))
    assert got(rig)[-1] == reply


def test_the_answer_time_reaches_the_price_safeguard_hand_off(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False, own_platform=PAGE)
    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    assert main([*base, "answer-time", "24"]) == 0
    customer(rig, "how much for the business plan?", FakeHarness(say("Nine.", about_plans=False)))
    assert "24 hours" in got(rig)[-1] or "24 horas" in got(rig)[-1]


# --- round 1, second reviewer ---------------------------------------------------------------


def test_the_price_safeguard_hand_off_is_not_the_same_words_twice(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False, own_platform=PAGE)
    ask = "Could you allow one more contact free of charge?"
    customer(rig, ask, FakeHarness(say("I will call.", escalate=CALL, about_plans=False)))
    first = got(rig)[-1]
    assert first == t("handoff_default", "pt") or first == t("handoff_default", "en")
    from tests.unit.test_resolves import person_writes_from_the_phone

    person_writes_from_the_phone(rig, "What is your account e-mail?")
    customer(rig, "ana@example.com, only one more contact", FakeHarness(say("ok")))
    rig.administrator_says(f"/retomar {f.ANA}", FakeHarness(say("Voltei.")))
    customer(
        rig,
        "so can you give it free of charge?",
        FakeHarness(say("Free.", escalate=CALL, about_plans=False)),
    )
    sent = got(rig)
    assert sent.count(first) == 1


def test_nothing_else_is_needed_is_never_said_right_after_a_question(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(
        rig,
        "The candle arrived broken, I want my money back",
        FakeHarness(
            say(
                "A person will look at the refund. When did you receive the order?",
                escalate=CALL,
                language="en",
            )
        ),
    )
    rig.at += timedelta(minutes=30)  # a nudge is a wait of some time
    customer(rig, "any news?", FakeHarness(say(None)))
    sent = got(rig)[-1]
    assert sent == t("waiting_sorry", "en")
    assert "Nothing else is needed" not in sent and "nothing else is needed" not in sent
    customer(rig, "ok", FakeHarness(say(None)))
    assert got(rig)[-1] == t("waiting_still", "en")  # the team still waits for the date


def test_the_portuguese_lines_never_say_order(tmp_path: Path) -> None:
    for key in HAND_OFF_KEYS:
        assert "pedido" not in t(key, "pt"), key


def test_the_answer_time_is_said_once_not_in_every_line(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False, own_platform=PAGE)
    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    assert main([*base, "answer-time", "48"]) == 0
    customer(
        rig,
        ASK,
        FakeHarness(say("I will call.", escalate=CALL, about_plans=False, language="en")),
    )
    customer(rig, "Could you prioritize it?", FakeHarness(say("x", about_plans=True)))
    rig.at += timedelta(minutes=30)  # a nudge is a wait of some time
    customer(rig, "??", FakeHarness(say(None)))
    said = " ".join(got(rig))
    assert said.count("usually answer within 48 hours") == 1
    assert said.count("Understood.") == 1


def test_and_then_asks_the_assistant_to_go_on_while_waiting(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(
        rig,
        "how do I connect my number?",
        FakeHarness(say("Step one: open Numbers.", about_plans=False)),
    )
    customer(
        rig,
        "and then?",
        FakeHarness(say("Next, scan the code with your phone.", about_plans=False)),
    )
    assert got(rig)[-1] == "Next, scan the code with your phone."


# --- round 1, third reviewer --------------------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        "Thanks, I passed that on. Was anything else damaged?",
        "Chegou mais alguma coisa quebrada?",
        "Did anything else arrive broken?",
        "Is there anything else missing from the box?",
        "Faltou mais alguma coisa no pacote?",
        "Do you need anything else changed on the order?",
    ],
)
def test_a_detail_question_that_holds_the_offer_words_is_kept(reply: str) -> None:
    assert strip_closing_offer(reply) == reply


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        ("Tem mais alguma dúvida?", ""),
        ("Quer saber mais alguma coisa?", ""),
        ("Anything else I can do for you today?", ""),
        ("The team has it. Is there anything else?", "The team has it."),
    ],
)
def test_a_closing_offer_in_either_language_is_still_cut(reply: str, kept: str) -> None:
    assert strip_closing_offer(reply) == kept


def test_a_photo_with_a_question_mark_beside_it_is_not_a_nudge(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    rig.at += timedelta(minutes=30)  # long enough for a nudge, so only the photo decides
    image = f.inbound_text(sender=f.ANA, content_type="image", preview="", created_at=rig._stamp())
    rig.api.add(image)
    question = f.inbound_text(sender=f.ANA, preview="??", created_at=rig._stamp())
    rig.api.add(question)
    rig.api.texts[question["data"]["id"]] = "??"
    reply = "I can't see images. Could you describe in words what is wrong with it?"
    rig.cycle(FakeHarness(say(reply, about_plans=False)))
    assert got(rig)[-1] == reply


@pytest.mark.parametrize(
    "words",
    [
        "I can’t pay right now, could you release just this one?",
        "i cant pay now, only this one",
        "I can't pay",
    ],
)
def test_a_curly_apostrophe_does_not_hide_a_request_for_an_exception(words: str) -> None:
    assert asks_for_exception([words])


@pytest.mark.parametrize(
    "words",
    [
        "Is the Business plan good for freelancers?",
        "Is there a plan for the teams of a company?",
    ],
)
def test_a_word_that_only_starts_with_a_stem_is_not_an_exception_request(words: str) -> None:
    assert not asks_for_exception([words])


# --- round 2 ---------------------------------------------------------------------------------


def test_a_copied_fixed_line_with_an_offer_is_not_sent_twice(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok but when will they answer me today?", FakeHarness(say(None)))
    first = got(rig)[-1]
    copied = f"{first} Is there anything else I can help you with?"
    customer(rig, "Open Numbers please", FakeHarness(say("Open Numbers.", about_plans=False)))
    customer(rig, "and today?", FakeHarness(say(copied, about_plans=False)))
    assert got(rig).count(first) == 1


@pytest.mark.parametrize(
    "reply",
    [
        "Was there anything else you saw damaged in the box?",
        "Is there anything else you noticed about the package?",
        "Posso ajudar a adiantar: qual é o e-mail da conta?",
        "Outra dúvida: o produto chegou com nota fiscal?",
        "Can I help speed it up, what is the e-mail of the account?",
        "Tem mais alguma coisa que você lembre sobre a entrega?",
    ],
)
def test_a_question_that_asks_for_a_detail_is_kept_whole(reply: str) -> None:
    assert strip_closing_offer(reply) == reply


@pytest.mark.parametrize(
    "reply",
    ["Can I help you with anything else?", "Posso ajudar em mais alguma coisa?", "Outra dúvida?"],
)
def test_the_usual_offers_are_still_cut(reply: str) -> None:
    assert strip_closing_offer(reply) == ""


def test_a_caption_on_a_photo_is_never_a_nudge(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    rig.at += timedelta(minutes=30)  # long enough for a nudge, so only the photo decides
    image = f.inbound_text(
        sender=f.ANA, content_type="image", preview="??", created_at=rig._stamp()
    )
    rig.api.add(image)
    rig.api.texts[image["data"]["id"]] = "??"
    reply = "I can't see images. Could you describe in words what the screen shows?"
    rig.cycle(FakeHarness(say(reply, about_plans=False)))
    assert got(rig)[-1] == reply


def test_the_open_question_stays_open_through_a_nudge(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(
        rig,
        "The candle arrived broken, I want my money back",
        FakeHarness(
            say("A person will look. When did you receive the order?", escalate=CALL, language="en")
        ),
    )
    rig.at += timedelta(minutes=30)  # a nudge is a wait of some time
    customer(rig, "any news?", FakeHarness(say(None)))
    rig.at += timedelta(minutes=30)  # a nudge is a wait of some time
    customer(rig, "??", FakeHarness(say(None)))
    assert got(rig)[-2:] == [t("waiting_sorry", "en"), t("waiting_sorry_again", "en")]
    customer(rig, "ok", FakeHarness(say(None)))
    assert got(rig)[-1] == t(
        "waiting_still", "en"
    )  # never "nothing else is needed" over a question


def test_a_question_the_hand_off_asked_is_not_closed_by_nothing_else_is_needed(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(
        rig,
        "The candle arrived broken, I want my money back",
        FakeHarness(
            say("A person will look. When did you receive the order?", escalate=CALL, language="en")
        ),
    )
    customer(rig, "ok", FakeHarness(say(None)))
    assert got(rig)[-1] == t("waiting_still", "en")
    assert got(rig)[-1] != t("waiting_default", "en")


def test_the_business_name_reaches_the_cut_while_waiting(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(
        rig,
        "I sent the number you asked",
        FakeHarness(
            say("The team already has it. Anything else about Loja Aurora?", about_plans=False)
        ),
    )
    assert got(rig)[-1] == "The team already has it."


@pytest.mark.parametrize(
    "reply",
    [
        "A equipe já tem o seu caso. Posso ajudar em mais alguma coisa? 😊",
        "The team has it. Is there anything else I can help you with? 🙂",
        "The team has it. Anything else about Turbo Notify? 👍🏽",
    ],
)
def test_an_emoji_after_the_offer_does_not_hide_it(reply: str) -> None:
    cut = strip_closing_offer(reply, "Turbo Notify")
    assert cut.endswith(".")
    assert "?" not in cut


@pytest.mark.parametrize("reply", ["Thanks! 😊", "😀", "Did the box arrive broken? 😕"])
def test_an_emoji_alone_is_left_whole(reply: str) -> None:
    assert strip_closing_offer(reply, "Turbo Notify") == reply


# --- round 2, second reviewer ---------------------------------------------------------------


def test_waiting_right_after_the_hand_off_is_not_a_complaint_about_a_wait(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(
        rig,
        "The candle arrived broken, I want my money back",
        FakeHarness(say("A person will look at the refund.", escalate=CALL, language="en")),
    )
    customer(rig, "Still waiting", FakeHarness(say("Understood, thank you.")))
    assert got(rig)[-1] == "Understood, thank you."  # one minute later is not a long wait
    rig.at += timedelta(minutes=30)
    customer(rig, "Still waiting", FakeHarness(say(None)))
    assert got(rig)[-1] == t("waiting_sorry", "en")


@pytest.mark.parametrize(
    "reply",
    [
        "Anything else about the product?",
        "Anything else about Turbo Notify?",
        "Any other questions?",
        "Do you have any other questions?",
        "Mais alguma dúvida sobre o Turbo Notify?",
        "Tem mais alguma dúvida sobre o produto?",
        "Quer saber mais alguma coisa sobre o Turbo Notify?",
        "Há mais alguma coisa que você queira saber?",
        "Tem alguma outra dúvida sobre o Turbo Notify?",
        "Gostaria de saber mais alguma coisa?",
    ],
)
def test_the_usual_closing_offers_of_the_incident_are_cut(reply: str) -> None:
    assert strip_closing_offer(reply, "Turbo Notify") == ""


@pytest.mark.parametrize(
    "reply",
    [
        "Is there anything else about the box?",
        "Tem mais alguma coisa sobre a entrega?",
        "Anything else about the damage?",
        "Outra dúvida: o produto chegou com nota fiscal?",
    ],
)
def test_a_question_about_the_case_is_not_a_closing_offer(reply: str) -> None:
    assert strip_closing_offer(reply, "Turbo Notify") == reply


def test_the_business_name_is_what_makes_it_an_offer_about_the_business() -> None:
    reply = "Anything else about Candles Co?"
    assert strip_closing_offer(reply, "Candles Co") == ""
    assert strip_closing_offer(reply, "") == reply


@pytest.mark.parametrize(
    "words",
    [
        "Dá pra liberar só mais um contato pra mim? É pro TCC",
        "can you do it just this once?",
        "só desta vez, por favor",
    ],
)
def test_more_words_of_an_exception_request(words: str) -> None:
    assert asks_for_exception([words])


def test_the_contract_does_not_contradict_itself_about_plans() -> None:
    from tn_assist import pack

    assert 'set "about_plans" to false' not in pack.WAITING_RULE
    assert "a request to the team about that matter" in pack.ABOUT_PLANS_FORMAT
    root = Path(__file__).resolve().parents[2] / "skills" / "virtual-attendant"
    reference = (root / "references" / "contact-turn.md").read_text(encoding="utf-8")
    assert "a request to the team about that matter" in reference


def test_nothing_else_is_needed_is_said_once_in_a_conversation(tmp_path: Path) -> None:
    said = " ".join(t(key, "en") for key in HAND_OFF_KEYS if key != "waiting_default")
    assert "nothing else is needed" not in said.lower()
    assert "don't need to send anything else" not in said.lower()


# --- round 3 ---------------------------------------------------------------------------------


def test_a_hand_off_line_the_model_copies_on_a_new_escalation_is_not_sent_twice(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(rig, "I want a person", FakeHarness(say(None, escalate=CALL, language="en")))
    first = got(rig)[-1]
    rig.administrator_says("/retomar ana", FakeHarness())
    customer(
        rig,
        "my card was charged twice",
        FakeHarness(say(first, escalate=CALL, language="en")),
    )
    assert got(rig).count(first) == 1


def test_a_copied_waiting_line_with_more_words_keeps_only_the_new_words(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok", FakeHarness(say(None, about_plans=False)))
    first = got(rig)[-1]
    customer(
        rig,
        "what time do you open?",
        FakeHarness(say(f"{first} We open in the morning.", about_plans=False)),
    )
    assert got(rig)[-1] == "We open in the morning."
    assert got(rig).count(first) == 1


def test_a_copied_line_with_curly_apostrophes_is_the_same_line(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok", FakeHarness(say(None, about_plans=False)))
    first = got(rig)[-1]
    assert "'" in first
    customer(
        rig,
        "thanks again",
        FakeHarness(say(first.replace("'", "’"), about_plans=False)),
    )
    assert got(rig).count(first) == 1
    assert not any("’" in text for text in got(rig))


def test_the_other_language_does_not_repeat_a_line_after_a_language_switch(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok", FakeHarness(say(None, about_plans=False, language="en")))
    customer(rig, "ok", FakeHarness(say(None, about_plans=False, language="pt")))
    assert got(rig)[-1] != t("waiting_default", "pt")
    assert got(rig)[-2] == t("waiting_default", "en")


def test_a_price_question_with_the_word_attendant_is_not_a_request_to_the_team() -> None:
    assert not asks_for_exception(["Quanto custa o atendente virtual?"])
    assert asks_for_exception(["Quero falar com um atendente humano"])


def test_the_contract_does_not_call_a_question_mark_right_after_its_words_a_nudge() -> None:
    from tn_assist import pack

    root = Path(__file__).resolve().parents[2] / "skills" / "virtual-attendant"
    reference = (root / "references" / "contact-turn.md").read_text(encoding="utf-8")
    sentence = 'A "?" after you asked them something is about your question'
    assert sentence in pack.WAITING_RULE
    assert sentence in reference


def test_a_copied_hand_off_line_with_more_words_on_a_new_escalation_keeps_the_new_words(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(rig, "I want a person", FakeHarness(say(None, escalate=CALL, language="en")))
    first = got(rig)[-1]
    rig.administrator_says("/retomar ana", FakeHarness())
    customer(
        rig,
        "my card was charged twice",
        FakeHarness(say(f"{first} The charge will be checked.", escalate=CALL, language="en")),
    )
    assert got(rig)[-1] == "The charge will be checked."
    assert got(rig).count(first) == 1


# --- round 3, second reviewer -----------------------------------------------------------------


def _sentences(text: str) -> list[str]:
    parts = re.split(r"[.:;]\s+|[.:;]$", text.strip())
    words = [" ".join(part.lower().split()) for part in parts if part.strip()]
    return [part for part in words if len(part.split()) >= 3]  # an opener ("Okay") is no sentence


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_no_sentence_of_a_line_is_inside_another_line(lang: str) -> None:
    """A customer who receives two of these lines in a row never reads the same sentence twice."""
    lines = {key: " ".join(t(key, lang).lower().split()) for key in HAND_OFF_KEYS}  # type: ignore[arg-type]
    for key in lines:
        for sentence in _sentences(t(key, lang)):  # type: ignore[arg-type]
            for other, text in lines.items():
                if other != key:
                    assert sentence not in text, (key, other, sentence)


@pytest.mark.parametrize(
    "words",
    [
        "Sou estudante. Quanto custa o plano mais barato?",
        "Quanto custa o plano para a equipe toda?",
        "I'm a student. How much is the cheapest plan?",
        "How much would the plan cost for the team?",
        "Is there a plan with human support? How much?",
        "Quantos contatos o plano gratuito tem?",
        "Tem desconto no plano anual?",
        "Is there a discount for paying yearly?",
        "Quanto custa o atendente virtual?",
    ],
)
def test_a_price_question_with_an_ordinary_word_is_not_a_request_to_the_team(words: str) -> None:
    assert not asks_for_exception([words])


@pytest.mark.parametrize(
    "words",
    [
        "I want to speak with a human",
        "I need a human please",
        "Quero falar com uma pessoa",
        "Preciso de um atendente",
        "I can't afford it, can you waive the fee?",
    ],
)
def test_asking_for_a_person_or_a_waiver_is_a_request_to_the_team(words: str) -> None:
    assert asks_for_exception([words])


def test_a_plans_question_while_waiting_still_gets_the_pricing_page(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "Quantos contatos o plano gratuito tem?", FakeHarness(say("x", about_plans=True)))
    assert PAGE in got(rig)[-1]


def test_the_answer_time_reaches_the_first_line_the_helper_writes(tmp_path: Path) -> None:
    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    rig = Rig(tmp_path, ai_notice=False)
    assert main([*base, "answer-time", "48"]) == 0
    customer(
        rig,
        "The candle arrived broken, I want my money back",
        FakeHarness(say("A person will look. When did it arrive?", escalate=CALL, language="en")),
    )
    customer(rig, "yesterday", FakeHarness(say("Anything else I can help with?")))
    assert "usually answer within 48 hours" in got(rig)[-1]
    customer(rig, "ok", FakeHarness(say(None)))
    assert "usually answer within 48 hours" not in got(rig)[-1]  # said once


# --- round 3, third reviewer ------------------------------------------------------------------


def test_a_copied_line_before_a_numbered_list_keeps_the_list(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok", FakeHarness(say(None, about_plans=False)))
    first = got(rig)[-1]
    steps = "To connect:\n1. Open Numbers\n2. Scan the code with your phone"
    customer(
        rig,
        "how do I connect my number?",
        FakeHarness(say(f"{first}\n\n{steps}", about_plans=False)),
    )
    assert got(rig)[-1] == steps


def test_a_copied_hand_off_line_with_only_an_emoji_is_no_answer(tmp_path: Path) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(rig, "I want a person", FakeHarness(say(None, escalate=CALL, language="en")))
    first = got(rig)[-1]
    rig.administrator_says("/retomar ana", FakeHarness())
    customer(
        rig,
        "my card was charged twice",
        FakeHarness(say(f"{first} \U0001f642", escalate=CALL, language="en")),
    )
    assert got(rig)[-1] not in ("\U0001f642", first)
    assert got(rig)[-1] == t("handoff_followup", "en")


def test_drop_said_leaves_nothing_when_only_the_time_sentence_or_a_mark_is_left() -> None:
    said = t("waiting_default", "en")
    stated = t("answer_time_line", "en", hours="24")
    assert drop_said(f"{stated} {said}", said + " " + stated) == ""
    assert drop_said(f"{said}!", said) == ""
    assert drop_said(f"{said} {stated}", said + " " + stated) == ""
    assert drop_said(f"{said} {stated} Open Numbers.", said) == "Open Numbers."


@pytest.mark.parametrize("key", ["handoff_quiet", "handoff_followup"])
def test_every_hand_off_line_can_carry_the_answer_time(key: str) -> None:
    assert t("answer_time_line", "en", hours="48") in compose(key, "en", 48, "")
    said = compose(key, "en", 48, "")
    assert "usually answer within" not in compose(key, "en", 48, said)  # said once, not again


def test_the_goodbye_hand_off_carries_the_answer_time(tmp_path: Path) -> None:
    from tests.unit.test_customer_ends_the_conversation import GOODBYE

    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    rig = Rig(tmp_path, ai_notice=False)
    assert main([*base, "answer-time", "48"]) == 0
    customer(rig, GOODBYE, FakeHarness(say(None, no_reply_needed=True)))
    assert got(rig)[-1].endswith("Em geral, respondem em até 48 horas.")


def test_an_opt_out_while_waiting_is_confirmed_as_an_opt_out(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(
        rig,
        "please stop writing to me",
        FakeHarness(say("Understood, I will stop.", state="do_not_contact")),
    )
    assert got(rig)[-1] == t("dnc_default", "en")


# --- round 4 ---------------------------------------------------------------------------------


def test_after_a_goodbye_the_price_safeguard_still_calls_a_person_in_few_words(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False, own_platform=PAGE)
    customer(
        rig,
        "fui cobrado duas vezes no plano. Obrigado, vou aguardar, até mais",
        FakeHarness(say("Ok, até mais!", about_plans=False, language="pt")),
    )
    assert got(rig)[-1] == t("handoff_quiet", "pt")


def test_a_customer_in_a_third_language_keeps_the_models_words_on_a_nudge(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok", FakeHarness(say("Gracias, entendido.", about_plans=False, language="es")))
    rig.at += timedelta(minutes=40)
    reply = "Lo siento por la espera, tu caso sigue con el equipo."
    customer(rig, "??", FakeHarness(say(reply, about_plans=False, language="es")))
    assert got(rig)[-1] == reply


def test_a_question_mark_is_judged_when_it_was_written_not_when_it_was_read(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path, ai_notice=False)
    customer(
        rig,
        "The candle arrived broken, I want my money back",
        FakeHarness(say("A person will look. When did it arrive?", escalate=CALL, language="en")),
    )
    raw = f.inbound_text(sender=f.ANA, preview="?", created_at=rig._stamp())
    rig.api.add(raw)
    rig.api.texts[raw["data"]["id"]] = "?"
    rig.at += timedelta(minutes=40)  # the runner only got to it much later
    reply = "Sorry, I mean the day the candle came."
    rig.cycle(FakeHarness(say(reply, language="en")))
    assert got(rig)[-1] == reply


@pytest.mark.parametrize(
    "template",
    ['I said: "{line}"', "Eu disse:\n\n{line}", "I said: «{line}»"],
)
def test_a_quoted_fixed_line_leaves_no_empty_lead_in(template: str) -> None:
    line = t("waiting_default", "en")
    assert drop_said(template.format(line=line), line) == ""


def test_an_offer_before_a_copied_line_is_cut_too(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok", FakeHarness(say(None, about_plans=False)))
    first = got(rig)[-1]
    customer(
        rig,
        "thanks, I wrote the number",
        FakeHarness(
            say(
                f"Thanks for telling me. Is there anything else I can help with? {first}",
                about_plans=False,
            )
        ),
    )
    assert got(rig)[-1] == "Thanks for telling me."


def test_price_questions_with_unlock_or_one_more_are_not_requests_to_the_team() -> None:
    for words in (
        "Quanto custa só mais um número?",
        "E se eu quiser só mais um número, qual o valor?",
        "Como faço para liberar mais contatos no meu plano?",
    ):
        assert not asks_for_exception([words]), words
    for words in (
        "Dá pra liberar só mais um contato pra mim? É pro TCC",
        "preciso de só mais um contato grátis",
        "vocês podem liberar só desta vez?",
    ):
        assert asks_for_exception([words]), words


def test_a_plans_question_about_one_more_number_still_gets_the_page(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(
        rig,
        "Enquanto isso: quanto custa só mais um número?",
        FakeHarness(say("x", about_plans=True)),
    )
    assert PAGE in got(rig)[-1]


# --- round 4, third reviewer ------------------------------------------------------------------


@pytest.mark.parametrize(
    "words",
    [
        "Does the Business plan include priority support? How much is it?",
        "O plano Business tem suporte prioritário? Quanto custa?",
        "Quantos contatos tem o plano de graça?",
        "How many contacts do I get for free?",
        "Tem plano com atendente humano? Quanto custa?",
        "Is the plan free of charge?",
    ],
)
def test_a_plans_question_with_priority_free_or_human_is_not_a_request(words: str) -> None:
    assert not asks_for_exception([words])


@pytest.mark.parametrize(
    "words",
    [
        "Vocês podem liberar mais contatos pra mim?",
        "Pode me liberar mais um contato?",
        "Consegue me liberar o envio?",
        "Tem como me dar só mais um contato?",
        "Poderia nos dar só mais um número?",
        "Teria como liberar pra mim?",
        "Pode me dar prioridade?",
        "Pode me dar uns contatos de graça?",
        "Could you let me use it for free this month?",
        "Can you give me priority please",
    ],
)
def test_every_way_of_asking_the_team_for_something_is_caught(words: str) -> None:
    assert asks_for_exception([words])


def test_a_copied_line_in_other_case_is_dropped() -> None:
    line = t("waiting_default", "pt")
    reply = f"Obrigada, {line[0].lower()}{line[1:]} Abrimos pela manhã."
    assert drop_said(reply, line) == "Obrigada, Abrimos pela manhã."


def test_the_curly_apostrophe_and_line_breaks_are_normalized_where_lines_are_picked() -> None:
    line = t("waiting_default", "en")
    assert pick(line.replace("'", "’"), "en", WAITING_KEYS) == t("waiting_still", "en")
    assert pick(line.replace(": ", ":\n"), "en", WAITING_KEYS) == t("waiting_still", "en")


def test_a_curly_copy_followed_by_new_words_keeps_only_the_new_words(tmp_path: Path) -> None:
    rig = _waiting(tmp_path)
    customer(rig, "ok", FakeHarness(say(None, about_plans=False)))
    first = got(rig)[-1]
    customer(
        rig,
        "when do you open?",
        FakeHarness(say(first.replace("'", "’") + " We open in the morning.", about_plans=False)),
    )
    assert got(rig)[-1] == "We open in the morning."


def test_a_nudge_needs_ten_minutes_after_the_last_words(tmp_path: Path) -> None:
    sooner = _waiting(tmp_path / "sooner")
    sooner.at += timedelta(minutes=5)
    customer(sooner, "??", FakeHarness(say("Which order do you mean?", about_plans=False)))
    assert got(sooner)[-1] == "Which order do you mean?"
    later = _waiting(tmp_path / "later")
    later.at += timedelta(minutes=13)
    customer(later, "??", FakeHarness(say("Which order do you mean?", about_plans=False)))
    assert got(later)[-1] == t("waiting_sorry", "en")


def test_a_hand_off_said_in_the_other_language_reads_as_passed_on() -> None:
    assert hand_off(t("handoff_default", "pt"), "en", quiet=False) == t("handoff_followup", "en")
