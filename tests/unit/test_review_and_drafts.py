"""Spec 2026-11-29: safe targets (review findings), console drafts, unanswered messages."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.unit.test_console import NOW, customer, escalate, run, setup
from tn_assist.apply import (
    InvalidDecision,
    Reply,
    apply_contact_decision,
    list_drafts,
    parse_decision,
)
from tn_assist.config import load_config
from tn_assist.memory import append_line
from tn_assist.pack import build_pack
from tn_assist.paths import ContactKey, Workspace
from tn_assist.queue import WorkItem, enqueue
from tn_assist.state import ContactState, load_state, mark_takeover
from tn_assist.timeutil import utc_iso
from tn_assist.workflow import apply_decision_text

ANA, BRUNO = ContactKey.parse(f.ANA), ContactKey.parse(f.BRUNO)


def state(ws: Workspace, key: ContactKey) -> ContactState:
    return load_state(ws, key).state


def _many(tmp_path: Path) -> tuple[Workspace, ContactKey]:
    """Eleven waiting conversations; position 11 is one a person took over."""
    ws = setup(tmp_path)
    for index in range(9):
        number = f"55219000000{index:02d}"
        escalate(ws, number, at=NOW + timedelta(minutes=index))
    escalate(ws, f.ANA, at=NOW + timedelta(minutes=20))
    held = ContactKey.parse("5521900000099")
    customer(ws, str(held), name="Taken Over")
    mark_takeover(ws, held, utc_iso(NOW))
    run(ws, "/fila")
    return ws, held


@pytest.mark.parametrize(
    "command", ["/retomar 11 977776666", "/retomar 97777 6666", "/retomar 1 977776666"]
)
def test_pieces_of_a_number_never_resume_another_conversation(tmp_path: Path, command: str) -> None:
    ws, held = _many(tmp_path)
    text = run(ws, command, role="attendant", actor="self").text
    assert state(ws, held) is ContactState.PAUSED
    assert state(ws, ANA) is ContactState.HANDOFF
    assert "Nada foi alterado" in text


@pytest.mark.parametrize(
    "command",
    [
        "/retomar +55 11 97777-6666 e +55 11 96666-5555",
        "/retomar +55 11 97777-6666, +55 11 96666-5555",
        "/resume +55 (11) 97777-6666 and 5511966665555",
    ],
)
def test_two_formatted_numbers_in_one_list(tmp_path: Path, command: str) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    escalate(ws, f.BRUNO)
    run(ws, command)
    assert [state(ws, ANA), state(ws, BRUNO)] == [ContactState.ACTIVE] * 2


@pytest.mark.parametrize(
    "command", ["/retomar todos menos 2", "/resume all except Ana", "/retomar todos\nobrigado"]
)
def test_everyone_takes_no_other_words(tmp_path: Path, command: str) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    run(ws, "/pausar")
    text = run(ws, command).text
    assert state(ws, ANA) is ContactState.HANDOFF and load_config(ws)["paused"] is True
    assert "Nada foi alterado" in text


def test_everyone_accepts_a_final_period(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    run(ws, "/retomar todos.")
    assert state(ws, ANA) is ContactState.ACTIVE


@pytest.mark.parametrize("typed", ["Ana – Padaria", "Ana - Padaria", "padaria"])
def test_a_name_with_a_dash_is_still_found(tmp_path: Path, typed: str) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    from tn_assist.memory import Card, Fact

    card = Card.load(ws, ANA)
    card.merge([Fact("name", "Ana – Padaria", "admin", utc_iso(NOW))])
    card.save()
    run(ws, f"/retomar {typed}")
    assert state(ws, ANA) is ContactState.ACTIVE


@pytest.mark.parametrize("command", ["/retomar {a}", "/retomar {a} {b}"])
def test_it_says_when_the_global_pause_is_still_on(tmp_path: Path, command: str) -> None:
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    escalate(ws, f.BRUNO)
    run(ws, "/pausar")
    text = run(ws, command.format(a=f.ANA, b=f.BRUNO)).text
    assert "pausa geral continua" in text
    assert "responde a partir" not in text


# --- unanswered messages ----------------------------------------------------------------


def _left_behind(ws: Workspace) -> None:
    escalate(ws, f.ANA)
    append_line(
        ws, ANA, role="assistant", text="Alguém vai continuar.", event_id="r1",
        at="2026-10-17T12:00:30Z",
    )  # fmt: skip
    for n, text in enumerate(("Me faz um orçamento", "Quanto fica?")):
        append_line(
            ws, ANA, role="contact", text=text, event_id=f"late{n}",
            at=f"2026-10-17T12:01:0{n}Z",
        )  # fmt: skip


@pytest.mark.parametrize("command", ["/retomar {a}", "/retomar todos", "/fila"])
def test_unanswered_messages_are_shown(tmp_path: Path, command: str) -> None:  # AC20
    ws = setup(tmp_path)
    _left_behind(ws)
    text = run(ws, command.format(a=f.ANA)).text
    # a queue only shows them; resuming answers them (what is recent enough to be answered)
    assert "2 sem resposta" in text or "respondendo agora o que ficou" in text


def test_nothing_is_said_when_everything_was_answered(tmp_path: Path) -> None:  # AC20
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    append_line(
        ws, ANA, role="assistant", text="Respondido.", event_id="r1", at="2026-10-17T12:05:00Z"
    )
    assert "sem resposta" not in run(ws, f"/retomar {f.ANA}").text


# --- console drafts ---------------------------------------------------------------------


def _ask(ws: Workspace, decision: dict, text: str = "responda a Ana"):  # type: ignore[type-arg, no-untyped-def]
    e = customer(ws, f.OWNER, text=text, name="Dona")
    item = enqueue(ws, WorkItem.new("admin", f.OWNER, (e["id"],), NOW))
    return apply_decision_text(ws, item, json.dumps(decision), NOW)


def _draft(to: str, text: str = "Oi, Ana! Aqui é a Loja Aurora. Como posso ajudar?") -> dict:  # type: ignore[type-arg]
    return {"reply": "Preparei a resposta.", "command": None, "drafts": [{"to": to, "text": text}]}


def test_a_console_draft_is_shown_and_nothing_is_sent(tmp_path: Path) -> None:  # AC18
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    actions = _ask(ws, _draft(f.ANA))
    assert not any(isinstance(a, Reply) for a in actions)
    assert [d["contact"] for d in list_drafts(ws)] == [f.ANA]
    shown = "\n".join(a.text for a in actions)  # type: ignore[union-attr]
    number = list_drafts(ws)[0]["n"]
    assert "Preparei a resposta." in shown and "Como posso ajudar?" in shown
    assert f"/enviar {number}" in shown


def test_a_newer_draft_replaces_the_older_one(tmp_path: Path) -> None:  # AC18
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    _ask(ws, _draft(f.ANA, "Primeira versão."))
    _ask(ws, _draft(f.ANA, "Segunda versão."), text="melhore")
    assert [d["text"] for d in list_drafts(ws)] == ["Segunda versão."]


@pytest.mark.parametrize("who", ["opted_out", "admin", "unknown", "leak", "garbage"])
def test_a_draft_that_must_not_exist_is_refused_aloud(tmp_path: Path, who: str) -> None:  # AC18
    ws = setup(tmp_path)
    if who != "opted_out":
        escalate(ws, f.ANA)
    escalate(ws, f.BRUNO)
    draft = _draft(f.ANA)
    if who == "opted_out":
        e = customer(ws, f.ANA, text="parar de receber")
        item = enqueue(ws, WorkItem.new("contact", f.ANA, (e["id"],), NOW))
        decision = parse_decision("contact", '{"reply": "Ok.", "state": "do_not_contact"}')
        apply_contact_decision(ws, item, decision, NOW, mode="auto")
        assert state(ws, ANA) is ContactState.DO_NOT_CONTACT
    elif who == "admin":
        draft = _draft(f.OWNER)
    elif who == "unknown":
        draft = _draft("5511900001234")
    elif who == "leak":
        draft = _draft(f.ANA, f"O número do outro cliente é {f.BRUNO}.")
    else:
        draft = _draft("a Ana")
    actions = _ask(ws, draft)
    assert list_drafts(ws) == []
    assert any("Não criei o rascunho" in a.text for a in actions)  # type: ignore[union-attr]


def test_sending_a_console_draft_gives_a_waiting_conversation_back(tmp_path: Path) -> None:  # AC19
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    _ask(ws, _draft(f.ANA))
    result = run(ws, f"/enviar {list_drafts(ws)[0]['n']}")
    assert [a.contact for a in result.actions] == [f.ANA]  # type: ignore[union-attr]
    assert state(ws, ANA) is ContactState.ACTIVE and "voltou ao assistente" in result.text


def test_sending_a_console_draft_leaves_a_taken_conversation(tmp_path: Path) -> None:  # AC19
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    mark_takeover(ws, ANA, utc_iso(NOW))
    _ask(ws, _draft(f.ANA))
    result = run(ws, f"/enviar {list_drafts(ws)[0]['n']}")
    assert len(result.actions) == 1 and state(ws, ANA) is ContactState.PAUSED


def test_the_assisted_hand_off_draft_keeps_the_conversation_waiting(tmp_path: Path) -> None:
    ws = setup(tmp_path)  # AC19
    e = customer(ws, f.ANA)
    item = enqueue(ws, WorkItem.new("contact", f.ANA, (e["id"],), NOW))
    decision = parse_decision(
        "contact",
        json.dumps({"reply": None, "escalate": {"reason": "r", "summary": "s", "urgency": "low"}}),
    )
    apply_contact_decision(ws, item, decision, NOW, mode="assist")
    run(ws, f"/enviar {list_drafts(ws)[0]['n']}")
    assert state(ws, ANA) is ContactState.HANDOFF


@pytest.mark.parametrize(
    "drafts",
    ["x", [{"to": "1"}], [{"to": "1", "text": ""}], [{"to": "1", "text": "a" * 1501}],
     [{"to": "1", "text": "a"}] * 6],
)  # fmt: skip
def test_a_malformed_draft_list_is_an_invalid_decision(drafts: object) -> None:
    raw = json.dumps({"reply": "r", "command": None, "drafts": drafts})
    with pytest.raises(InvalidDecision):
        parse_decision("admin", raw)


def test_a_console_answer_without_drafts_is_still_valid() -> None:
    assert parse_decision("admin", '{"reply": "r", "command": null}').drafts == ()
    assert parse_decision("attendant", '{"reply": "r", "drafts": []}').drafts == ()


def test_a_customer_can_never_ask_for_a_draft() -> None:
    with pytest.raises(InvalidDecision):
        parse_decision("contact", '{"reply": "r", "drafts": []}')


# --- the console pack and the queue -----------------------------------------------------


def test_the_console_pack_shows_the_latest_lines_as_data(tmp_path: Path) -> None:  # AC21
    ws = setup(tmp_path)
    _left_behind(ws)
    customer(ws, f.BRUNO, text="bom dia, tudo bem?", name="Bruno Lima")
    e = customer(ws, f.OWNER, text="quem ainda espera?", name="Dona")
    item = enqueue(ws, WorkItem.new("admin", f.OWNER, (e["id"],), NOW))
    text = build_pack(ws, item, now=NOW, boundary="b0").text
    inside = text.split("<stopped_b0>")[1].split("</stopped_b0>")[0]
    assert "Quanto fica?" in inside and "unanswered: 2" in inside
    assert "bom dia, tudo bem?" in inside  # a recent conversation that is not stopped
    assert f.OWNER not in inside
    assert '"drafts"' in text
    assert "company.md" in text  # a draft needs to know what the business does


def test_a_pack_about_one_customer_holds_only_that_customer(tmp_path: Path) -> None:  # AC42
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    escalate(ws, f.BRUNO, reason="segredo do Bruno")
    item = WorkItem.new("attendant", None, ("evt_s1",), NOW)
    text = build_pack(ws, item, now=NOW, about=ANA, boundary="b0").text
    assert "segredo do Bruno" not in text and "<stopped_b0>" not in text


def test_an_administrator_is_never_a_conversation_waiting(tmp_path: Path) -> None:  # AC21
    ws = setup(tmp_path)
    escalate(ws, f.ANA)
    owner = ContactKey.parse(f.OWNER)
    customer(ws, f.OWNER)
    append_line(ws, owner, role="attendant_native", text="oi", event_id="n1", at=utc_iso(NOW))
    mark_takeover(ws, owner, utc_iso(NOW))
    assert f.OWNER not in run(ws, "/fila").text
    assert f.OWNER not in run(ws, "/retomar todos").text


# --- what the customer's model is told --------------------------------------------------


def test_unrelated_requests_are_answered_by_the_attendant(tmp_path: Path) -> None:  # D9
    ws = setup(tmp_path)
    e = customer(ws, f.ANA, text="vocês consertam celular?")
    item = enqueue(ws, WorkItem.new("contact", f.ANA, (e["id"],), NOW))
    text = build_pack(ws, item, now=NOW, boundary="b0").text
    assert "answer it yourself, do not hand over" in text
    assert "insists on something unrelated" in text
    assert "the request is outside the business" not in text


def test_the_give_up_reason_follows_the_workspace_language() -> None:
    from tn_assist.i18n import t

    assert t("reason_automatic_failed", "pt") != t("reason_automatic_failed", "en")
