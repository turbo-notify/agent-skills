"""Turbo Notify answering its own customers: plans may be talked about, figures never written."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.workspace import make_workspace
from tests.unit.test_console import NOW, customer
from tn_assist.apply import Reply
from tn_assist.cli import main
from tn_assist.commands import parse_command
from tn_assist.config import load_config, save_config
from tn_assist.egress import check_egress, talks_about_price
from tn_assist.i18n import t
from tn_assist.memory import append_line
from tn_assist.pack import build_pack
from tn_assist.paths import ContactKey, Workspace
from tn_assist.queue import WorkItem, enqueue
from tn_assist.state import ContactState, load_state
from tn_assist.workflow import apply_decision_text

ANA = ContactKey.parse(f.ANA)
PAGE = "https://www.turbonotify.com/pricing"


def _workspace(tmp_path: Path, *, own: bool) -> Workspace:
    ws = make_workspace(tmp_path)
    config = load_config(ws)
    config["own_platform"] = PAGE if own else ""
    config["mode"] = "auto"
    save_config(ws, config)
    return ws


@pytest.mark.parametrize(
    "reply",
    [
        f"Os planos do Turbo Notify e os preços atuais estão em {PAGE}",
        f"Turbo Notify has a free plan. See the current prices at {PAGE}",
        "Veja os planos em www.turbonotify.com/pt/pricing#plans",
        "Para vincular:\n1. Abra o painel.\n2) Escaneie o código.",
        "A API v1 aceita MP4 e OAuth2 no plano do Turbo Notify.",
    ],
)
def test_the_platform_may_talk_about_its_plans(tmp_path: Path, reply: str) -> None:
    ws = _workspace(tmp_path, own=True)
    assert check_egress(ws, reply, contact=ANA).reasons == ()


@pytest.mark.parametrize(
    "reply",
    [
        "O plano Empresarial custa R$ 34,90 por número.",
        "It is US$9 a month.",
        "Sai por 34,90 mensais.",
        "São trinta e quatro por mês.",
        "Custa cinco reais.",
        "Only nine dollars.",
        "Você ganha 10% de desconto.",
        "Desconto de dez por cento.",
        "O limite é de 1000 mensagens.",
        "O texto fica guardado por 24 horas.",
        "BRL34 por número",
        "Custa ３４ por mês",  # full width digits
        "Custa 3\u200b4",
        f"Veja {PAGE} , a partir de 29",
        "1. O plano custa 29.",
    ],
)
def test_the_platform_never_writes_a_figure(tmp_path: Path, reply: str) -> None:
    ws = _workspace(tmp_path, own=True)
    assert "price_figure" in check_egress(ws, reply, contact=ANA).reasons


def test_a_published_price_is_refused_all_the_same(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=True)
    ws.path("knowledge").mkdir(parents=True, exist_ok=True)
    ws.path("knowledge", "pricing.md").write_text("Plano: R$ 29,90\n", encoding="utf-8")
    assert "price_figure" in check_egress(ws, "Custa R$ 29,90.", contact=ANA).reasons


def test_other_businesses_are_unchanged(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=False)
    refused = check_egress(ws, f"Os planos do Turbo Notify: {PAGE}", contact=ANA)
    assert refused.reasons == ("platform_plan",)
    assert check_egress(ws, "A entrega é em 2 dias.", contact=ANA).ok


def test_only_a_terminal_turns_it_on(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    base = ["--base", str(tmp_path), "--org", f.ORG, "--number", f.NUM]
    assert parse_command("/own-platform off") is None
    assert main([*base, "own-platform", PAGE]) == 0
    assert load_config(ws)["own_platform"] == PAGE
    assert main([*base, "own-platform", "http://www.turbonotify.com/pricing"]) != 0
    assert load_config(ws)["own_platform"] == PAGE
    assert main([*base, "own-platform", "off"]) == 0
    assert "own_platform" not in load_config(ws)


def _answered(ws: Workspace, asked: str, decision: dict[str, object]) -> list[str]:
    event = customer(ws, f.ANA, text=asked)
    item = enqueue(ws, WorkItem.new("contact", f.ANA, (event["id"],), NOW))
    raw = json.dumps(
        {
            "facts": [],
            "language": "pt",
            "state": None,
            "quote": None,
            "about_plans": False,
            **decision,
        }
    )
    actions = apply_decision_text(ws, item, raw, NOW)
    return [a.text for a in actions if isinstance(a, Reply)]


@pytest.mark.parametrize(
    ("asked", "reply"),
    [
        ("Quanto custa?", "É bem em conta, nove ao mês."),
        ("E o plano grátis?", "As mensagens são ilimitadas."),
        ("How much is it?", "Nothing, it is included at no extra fee."),
        ("Quanto fica pra mim?", "Não fica nada, é por nossa conta no primeiro mês."),
        ("Tem taxa de adesão?", "Não tem taxa nenhuma, e o primeiro mês é isento."),
        ("Posso testar antes?", "Pode, o período de teste dura um mês inteiro."),
        ("How long is my text kept?", "It is covered by the retention setting."),
        ("Tudo bem?", "O primeiro mês é grátis."),
        ("Tudo bem?", "Custa *cinco* reais."),
    ],
)
def test_a_reply_that_words_money_is_replaced_by_the_pricing_line(
    tmp_path: Path, asked: str, reply: str
) -> None:
    ws = _workspace(tmp_path, own=True)
    (sent,) = _answered(ws, asked, {"reply": reply, "escalate": None})
    assert PAGE in sent and reply not in sent


def test_the_models_own_word_is_enough(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=True)
    reply = "Só um em qualquer um deles."
    decision = {"reply": reply, "escalate": None, "about_plans": True}
    (sent,) = _answered(ws, "Dá pra ter vários?", decision)
    assert PAGE in sent


@pytest.mark.parametrize(
    ("asked", "reply", "about"),
    [
        ("Quanto custa?", "Sai por nove.", False),
        ("Paguei ontem e continua desconectado", "Abra o painel e conecte de novo.", False),
        ("Sou do plano Business e o webhook parou", "Confira o endereço.", False),
        ("Tudo bem?", "Tudo, como posso ajudar?", None),  # the model did not say
    ],
)
def test_what_cannot_be_checked_goes_to_a_person(
    tmp_path: Path, asked: str, reply: str, about: bool | None
) -> None:
    ws = _workspace(tmp_path, own=True)
    event = customer(ws, f.ANA, text=asked)
    item = enqueue(ws, WorkItem.new("contact", f.ANA, (event["id"],), NOW))
    decision = {"reply": reply, "escalate": None, "facts": [], "about_plans": about}
    actions = apply_decision_text(ws, item, json.dumps(decision), NOW)
    (sent,) = [a.text for a in actions if isinstance(a, Reply)]
    assert reply not in sent and PAGE not in sent
    assert load_state(ws, ANA).state is ContactState.HANDOFF


@pytest.mark.parametrize(
    "reply",
    [
        "Open the Numbers page in the dashboard and scan the QR code.",
        "Go to the Webhooks page and paste your address.",
        "The full reference is on this page: https://docs.turbonotify.com/messages",
        "Copie o valor do cabeçalho de assinatura.",
        "Você pode vincular de duas formas: QR code ou código de pareamento.",
        "There are two ways to link your WhatsApp.",
        "No Android, toque nos três pontos e em Aparelhos conectados.",
        "Ative a verificação em duas etapas.",
        "Please double check the address of your webhook.",
        "Um erro 401 indica chave inválida.",
    ],
)
def test_ordinary_help_is_not_taken_for_money_or_a_figure(tmp_path: Path, reply: str) -> None:
    ws = _workspace(tmp_path, own=True)
    assert not talks_about_price(reply)
    assert check_egress(ws, reply, contact=ANA).reasons == ()
    (sent,) = _answered(ws, "Como faço?", {"reply": reply, "escalate": None})
    assert reply in sent


def test_the_pack_asks_the_model_only_on_the_platforms_own_attendant(tmp_path: Path) -> None:
    for own, there in ((True, True), (False, False)):
        ws = _workspace(tmp_path / str(own), own=own)
        event = customer(ws, f.ANA, text="oi")
        item = enqueue(ws, WorkItem.new("contact", f.ANA, (event["id"],), NOW))
        assert ('"about_plans"' in build_pack(ws, item, now=NOW, boundary="b0").text) is there


def test_a_hand_off_about_money_keeps_only_the_fixed_words(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=True)
    escalate = {"reason": "reembolso", "summary": "pede reembolso", "urgency": "normal"}
    (sent,) = _answered(
        ws, "Quero reembolso", {"reply": "Devolvemos a metade.", "escalate": escalate}
    )
    assert "metade" not in sent and PAGE not in sent


def test_other_subjects_keep_the_models_words(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=True)
    reply = "Abra o painel e escaneie o código. Feel free to ask."
    (sent,) = _answered(ws, "Como vinculo meu WhatsApp?", {"reply": reply, "escalate": None})
    assert reply in sent


@pytest.mark.parametrize(
    "reply",
    [
        "São duzentas mensagens.",
        "Business includes four numbers.",
        "Uma dúzia de contatos.",
        "Dura _sete_ semanas.",
        "Hundreds of messages.",
    ],
)
def test_more_ways_of_writing_a_figure_are_refused(tmp_path: Path, reply: str) -> None:
    ws = _workspace(tmp_path, own=True)
    assert "price_figure" in check_egress(ws, reply, contact=ANA).reasons


def test_another_business_words_its_own_prices(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=False)
    (sent,) = _answered(
        ws, "Quanto custa a vela?", {"reply": "A vela custa R$ 20.", "escalate": None}
    )
    assert "A vela custa R$ 20." in sent


@pytest.mark.parametrize(
    ("asked", "reply"),
    [
        ("Posso mandar a fatura em PDF?", "Pode sim: envie a fatura como documento."),
        ("Como envio uma cobrança?", "Envie como mensagem de texto ou documento."),
        ("Can I send an invoice as a PDF?", "Yes, send the invoice as a document."),
        ("Dá pra usar para lembrete de pagamento?", "Dá: um lembrete de pagamento é um texto."),
        ("How do I get message events?", "You can subscribe to events on the Webhooks screen."),
        ("Where do I keep the key?", "Subscribe your server and keep the key private."),
        ("E a chave?", "A chave de API deve ficar guardada em segredo."),
    ],
)
def test_what_the_product_is_used_for_is_not_price_talk(
    tmp_path: Path, asked: str, reply: str
) -> None:
    ws = _workspace(tmp_path, own=True)
    (sent,) = _answered(ws, asked, {"reply": reply, "escalate": None})
    assert reply in sent
    assert load_state(ws, ANA).state is ContactState.ACTIVE


KEPT = "Por quanto tempo o texto das mensagens fica guardado no plano gratuito?"


@pytest.mark.parametrize("language", ["pt", "en"])
@pytest.mark.parametrize("about_plans", [True, False, None])
def test_how_long_text_is_kept_gets_the_retention_line_not_the_pricing_one(
    tmp_path: Path, language: str, about_plans: bool | None
) -> None:
    ws = _workspace(tmp_path, own=True)
    reply = "No gratuito fica uma hora."  # what went stale once: never the model's words
    decision = {
        "reply": reply,
        "escalate": None,
        "language": language,
        "about_plans": about_plans,
        "about_retention": True,
    }
    (sent,) = _answered(ws, KEPT, decision)
    assert t("retention_line", language, url=PAGE) in sent and reply not in sent
    assert load_state(ws, ANA).state is ContactState.ACTIVE


@pytest.mark.parametrize("language", ["pt", "en"])
def test_the_retention_line_passes_the_check_before_sending(tmp_path: Path, language: str) -> None:
    ws = _workspace(tmp_path, own=True)
    line = t("retention_line", language, url=PAGE)
    assert check_egress(ws, line, contact=ANA).reasons == ()


def test_asking_about_retention_again_calls_a_person(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=True)
    decision = {"reply": "Depende.", "escalate": None, "about_retention": True}
    (first,) = _answered(ws, KEPT, decision)
    append_line(ws, ANA, role="assistant", text=first, event_id="said-1", at="2026-10-17T12:00:00Z")
    (second,) = _answered(ws, "Mas quantas horas?", decision)
    assert PAGE not in second
    assert load_state(ws, ANA).state is ContactState.HANDOFF


def test_a_price_question_still_gets_the_pricing_line(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=True)
    decision = {"reply": "Nove.", "escalate": None, "about_plans": True, "about_retention": False}
    (sent,) = _answered(ws, "Quanto custa?", decision)
    assert t("pricing_page", "pt", url=PAGE) in sent


def test_a_hand_off_about_retention_stays_a_hand_off(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=True)
    escalate = {"reason": "texto sumiu", "summary": "perdeu texto", "urgency": "normal"}
    decision = {"reply": "Vou chamar alguém.", "escalate": escalate, "about_retention": True}
    (sent,) = _answered(ws, "Meu texto sumiu e preciso dele", decision)
    assert PAGE not in sent
    assert load_state(ws, ANA).state is ContactState.HANDOFF


def test_another_business_keeps_its_own_words_about_keeping_things(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, own=False)
    reply = "Guardamos a encomenda por três dias."
    decision = {"reply": reply, "escalate": None, "about_retention": True}
    (sent,) = _answered(ws, "Quanto tempo guardam a encomenda?", decision)
    assert reply in sent
