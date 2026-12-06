"""Card #272: an answer time is not a price, and a refusal reads as a sentence.

Seen on the platform's own number: the administrator asked the assistant to tell a customer that
the team would answer within 48 hours. The draft was refused as a figure and the administrator got
"o cliente de um valor defasado", a fragment written for a different sentence.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.workspace import make_workspace
from tests.unit.test_console import escalate, setup
from tests.unit.test_review_and_drafts import _ask, _draft
from tn_assist.apply import list_drafts
from tn_assist.config import load_config, save_config
from tn_assist.egress import check_egress
from tn_assist.i18n import STRINGS, Lang, t
from tn_assist.paths import ContactKey

ANA = ContactKey.parse(f.ANA)
PAGE = "https://www.turbonotify.com/pricing"
REASONS = (
    "other_contact",
    "non_public",
    "personal_data",
    "credential",
    "platform_plan",
    "price_figure",
    "window_link",
)


def _own(tmp_path: Path):
    ws = make_workspace(tmp_path)
    config = load_config(ws)
    config["own_platform"] = PAGE
    save_config(ws, config)
    return ws


@pytest.mark.parametrize(
    "reply",
    [
        "A equipe está avaliando o seu pedido e responde em até 48h.",
        "A equipe responde em até 48 horas.",
        "A equipe responde em até dois dias.",
        "Respondemos em quarenta e oito horas.",
        "Retornamos em 30 minutos.",
        "Respondemos em até 3 dias úteis.",
        "The team is reviewing your request and will answer within 48h.",
        "We reply within forty-eight hours.",
        "Expect an answer in two days.",
    ],
)
def test_an_answer_time_is_not_a_figure_on_the_platforms_own_number(
    tmp_path: Path, reply: str
) -> None:
    assert check_egress(_own(tmp_path), reply, contact=ANA).reasons == ()


@pytest.mark.parametrize(
    "reply",
    [
        "O texto fica guardado por 24 horas.",  # a period kept is a limit
        "Dura _sete_ semanas.",  # weeks are not an answer time
        "Custa R$ 5 por hora.",
        "São 10 mensagens em 24 horas.",  # a number beside the span is still a figure
        "O teste dura 30 dias.",  # longer than anyone promises an answer
        "Grátis por 7 dias.",  # about money: the span is no exemption
        "Responderemos em 15 dias.",
        "O plano tem limite de 48 horas.",
        "Você ganha 10% em 2 dias.",
        "Custa cinco reais em 2 dias.",
        "Resposta em 99 horas.",
        "It is free for 5 days.",
        "Responda em 0 horas.",
    ],
)
def test_a_price_or_a_limit_with_a_time_is_still_refused(tmp_path: Path, reply: str) -> None:
    assert "price_figure" in check_egress(_own(tmp_path), reply, contact=ANA).reasons


def test_the_draft_the_administrator_asked_for_is_created(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    config = load_config(ws)
    config["own_platform"] = PAGE
    save_config(ws, config)
    escalate(ws, f.ANA)
    text = "Olá! A equipe está avaliando o seu pedido e responde em até 48h."
    _ask(ws, _draft(f.ANA, text))
    assert [d["text"] for d in list_drafts(ws)] == [text]


def test_a_refused_draft_tells_the_administrator_what_it_holds(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    config = load_config(ws)
    config["own_platform"] = PAGE
    save_config(ws, config)
    escalate(ws, f.ANA)
    actions = _ask(ws, _draft(f.ANA, "Olá! O plano custa R$ 29,90 por mês."))
    assert list_drafts(ws) == []
    shown = " ".join(a.text for a in actions)  # type: ignore[union-attr]
    assert "o texto traz um número que pode ser valor ou limite" in shown
    assert "defasado" not in shown


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_every_reason_reads_as_a_sentence_in_every_frame_that_uses_it(lang: Lang) -> None:
    """Each reason is a noun phrase of what the text holds: it must fit all of these frames."""
    for reason in REASONS:
        why = t(f"egress_{reason}", lang)
        assert why and why == why.strip() and not why.endswith(".")
        assert not re.match(r"(?i)^(o|a|the)\s+(cliente|customer)\s+(de|from)\b", why)
        for frame in ("draft_holds", "reply_blocked_notice", "reply_blocked_waiting"):
            fields = {"why": why, "number": "+5511900000000"}
            sentence = STRINGS[frame][lang].format(**fields)
            assert why in sentence
        assert t("keep_refused", lang, why=why).count(why) == 1
        word = "bloqueado" if lang == "pt" else "blocked"
        assert t("blocked_draft", lang, why=why) == f"[{word}: {why}]"


def test_no_reason_is_written_for_a_frame_it_does_not_fit() -> None:
    """The reasons are used only where their wording was written to fit."""
    source = Path("skills/virtual-attendant/scripts/tn_assist")
    uses = {
        path.name: re.findall(r't\(f"egress_\{[a-z_]+\}"', path.read_text(encoding="utf-8"))
        for path in source.glob("*.py")
    }
    used_in = {name for name, found in uses.items() if found}
    # apply.py (blocked reply or draft), proposals.py (refused draft), remember.py (refused note)
    assert used_in == {"apply.py", "proposals.py", "remember.py"}
    for reason in REASONS:
        assert f"egress_{reason}" in STRINGS
