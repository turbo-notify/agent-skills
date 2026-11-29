"""Second review round (spec 2026-11-29): a console draft never leaks and never goes out stale."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.unit.test_console import NOW, customer, escalate, run, setup
from tests.unit.test_review_and_drafts import ANA, BRUNO, _ask, _draft, state
from tests.unit.test_runner import T0
from tn_assist.apply import apply_contact_decision, list_drafts, parse_decision
from tn_assist.events import parse_events
from tn_assist.ingest import ingest
from tn_assist.memory import append_line
from tn_assist.pack import build_pack
from tn_assist.queue import WorkItem, enqueue
from tn_assist.state import ContactState, load_state, save_state
from tn_assist.timeutil import utc_iso


def test_internal_knowledge_listed_in_the_index_never_goes_into_a_draft(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    secret = "Margem minima de atacado e trinta por cento sobre custo"
    run(ws, "/ensinar margens")
    from tn_assist.console import capture_text

    capture_text(ws, f.OWNER, secret, NOW)
    run(ws, "/pronto")
    escalate(ws, f.ANA)
    actions = _ask(ws, _draft(f.ANA, f"Oi! {secret}."))
    assert list_drafts(ws) == []
    assert any("Não criei o rascunho" in a.text for a in actions)  # type: ignore[union-attr]


def test_another_customers_words_never_go_into_a_draft(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    private = "moro na Rua das Acacias apartamento doze e estou me separando"
    escalate(ws, f.BRUNO)
    append_line(ws, BRUNO, role="contact", text=private, event_id="p1", at=utc_iso(NOW))
    _ask(ws, _draft(f.ANA, f"Oi! Um cliente contou: {private}."))
    assert list_drafts(ws) == []


def test_words_the_customer_used_themselves_are_fine(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    shared = "queria saber o preço do plano anual da loja"
    for number, key in ((f.ANA, ANA), (f.BRUNO, BRUNO)):
        escalate(ws, number)
        append_line(ws, key, role="contact", text=shared, event_id=f"s{number}", at=utc_iso(NOW))
    _ask(ws, _draft(f.ANA, f"Oi! Você disse: {shared}."))
    assert [d["contact"] for d in list_drafts(ws)] == [f.ANA]


@pytest.mark.parametrize("how", ["phone", "pause"])
def test_a_draft_dies_when_a_person_speaks_or_pauses(tmp_path: Path, how: str) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    _ask(ws, _draft(f.ANA))
    if how == "phone":
        event = f.native_outbound_to_contact(preview="Oi, é a atendente")
        ingest(ws, parse_events(f.payload(event)), NOW)
    else:
        run(ws, f"/pausar {f.ANA}")
    assert list_drafts(ws) == []


def test_a_draft_is_not_sent_after_the_customer_wrote_again(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    _ask(ws, _draft(f.ANA))
    number = list_drafts(ws)[0]["n"]
    customer(ws, f.ANA, text="parem de me mandar mensagem")
    result = run(ws, f"/enviar {number}")
    assert result.actions == [] and list_drafts(ws) == []
    assert state(ws, ANA) is ContactState.HANDOFF
    assert "escreveu depois" in result.text


def test_a_draft_does_not_outlive_its_hand_off(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    _ask(ws, _draft(f.ANA))
    run(ws, f"/retomar {f.ANA}")
    assert list_drafts(ws) == []


def test_a_new_hand_off_drops_the_console_draft_and_keeps_the_assisted_one(
    tmp_path: Path,
) -> None:
    ws = setup(tmp_path)
    customer(ws, f.ANA)
    _ask(ws, _draft(f.ANA, "Resposta antiga."))
    save_state(ws, ANA, load_state(ws, ANA))
    e = customer(ws, f.ANA, text="fui cobrada duas vezes")
    item = enqueue(ws, WorkItem.new("contact", f.ANA, (e["id"],), NOW))
    decision = parse_decision(
        "contact",
        json.dumps({"reply": None, "escalate": {"reason": "r", "summary": "s", "urgency": "low"}}),
    )
    apply_contact_decision(ws, item, decision, NOW, mode="assist")
    texts = [d["text"] for d in list_drafts(ws)]
    assert "Resposta antiga." not in texts and len(texts) == 1


def test_the_console_is_told_when_a_message_may_be_cut_off(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    customer(ws, f.ANA, text="Quero um orçamento, mas NÃO me ligue e")  # never hydrated
    e = customer(ws, f.OWNER, text="responda a Ana", name="Dona")
    item = enqueue(ws, WorkItem.new("admin", f.OWNER, (e["id"],), NOW))
    text = build_pack(ws, item, now=NOW, boundary="b0").text
    line = next(ln for ln in text.splitlines() if "NÃO me ligue" in ln)
    assert "[text may be cut off]" in line


@pytest.mark.parametrize(
    ("silent_state", "kept"),
    [
        (ContactState.HANDOFF, True),
        (ContactState.PAUSED, True),
        (ContactState.DO_NOT_CONTACT, False),
    ],
)
def test_the_runner_keeps_the_full_text_of_a_conversation_it_does_not_answer(
    tmp_path: Path, silent_state: ContactState, kept: bool
) -> None:
    from tests.unit.test_runner import cycle
    from tests.unit.test_runner import setup as runner_setup
    from tn_assist.memory import read_lines

    ws, cfg, api = runner_setup(tmp_path)
    save_state(ws, ANA, replace(load_state(ws, ANA), state=silent_state))
    event = f.inbound_text(preview="Quero um orçamento, mas", created_at="2026-10-17T12:01:00Z")
    api.add(event)
    full = "Quero um orçamento, mas não me ligue antes das dez."
    api.texts[event["data"]["id"]] = full
    harness = FakeHarness()
    cycle(cfg, api, harness, T0 + timedelta(minutes=1))
    assert harness.children == []  # no model, no reply
    assert (full in [line.text for line in read_lines(ws, ANA)]) is kept


def test_a_long_message_shown_in_part_is_marked(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    long = "Quero encomendar velas de lavanda para o casamento. " * 8 + "NÃO fechem nada."
    append_line(ws, ANA, role="contact", text=long, event_id="long", at=utc_iso(NOW))
    append_line(ws, ANA, role="assistant", text="curta", event_id="short", at=utc_iso(NOW))
    e = customer(ws, f.OWNER, text="responda a Ana", name="Dona")
    item = enqueue(ws, WorkItem.new("admin", f.OWNER, (e["id"],), NOW))
    lines = build_pack(ws, item, now=NOW, boundary="b0").text.splitlines()
    assert "[text may be cut off]" in next(ln for ln in lines if "velas de lavanda" in ln)
    assert "[text may be cut off]" not in next(ln for ln in lines if "us: curta" in ln)


@pytest.mark.parametrize("role", ["attendant", "attendant_native", "assistant"])
def test_what_the_team_told_another_customer_never_goes_into_a_draft(
    tmp_path: Path, role: str
) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    escalate(ws, f.BRUNO)
    private = "seu exame ficou pronto e sera entregue na Rua das Acacias apartamento doze"
    append_line(ws, BRUNO, role=role, text=f"Bruno, {private}", event_id="t1", at=utc_iso(NOW))
    _ask(ws, _draft(f.ANA, f"Oi! Saiba que {private}."))
    assert list_drafts(ws) == []


def test_a_sentence_the_team_repeats_to_everyone_is_not_private(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    stock = "obrigado por falar com a nossa loja tenha um excelente dia"
    for number, key in ((f.BRUNO, BRUNO), ("5511944443333", None)):
        escalate(ws, number)
        from tn_assist.paths import ContactKey

        append_line(
            ws, key or ContactKey.parse(number), role="attendant_native", text=stock,
            event_id=f"k{number}", at=utc_iso(NOW),
        )  # fmt: skip
    escalate(ws, f.ANA)
    _ask(ws, _draft(f.ANA, f"Oi, Ana! {stock}."))
    assert [d["contact"] for d in list_drafts(ws)] == [f.ANA]
