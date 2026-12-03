"""D15 and D16 (spec 2026-11-29): a refused answer never goes unnoticed, and the account's room."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.unit.test_console import run
from tests.unit.test_runner import ANA, T0, cycle, setup
from tn_assist.apply import open_escalations
from tn_assist.memory import read_lines
from tn_assist.runner import ApiError, RestApi
from tn_assist.state import ContactState, load_state

LATER = T0 + timedelta(minutes=1)


def _ask(api) -> None:  # type: ignore[no-untyped-def]
    api.add(f.inbound_text(preview="quanto custa?", created_at="2026-10-17T12:01:00Z"))


@pytest.mark.parametrize(
    "error",
    [
        ApiError(402, "contact_quota_exceeded"),
        ApiError(402, "payment_required"),
        ApiError(422, "invalid_recipient"),
    ],
)
def test_a_refused_answer_hands_the_conversation_to_a_person(
    tmp_path: Path, error: ApiError
) -> None:
    ws, cfg, api = setup(tmp_path)
    _ask(api)
    api.reply_error = error
    cycle(cfg, api, FakeHarness('{"reply": "Custa R$ 490."}'), LATER)
    assert load_state(ws, ANA).state is ContactState.HANDOFF
    assert [line.text for line in read_lines(ws, ANA)] == ["quanto custa?"]
    told = [text for _, to, text, _ in api.sends if to == f.OWNER]
    assert any("Ana Souza" in text and f"/devolver {f.ANA}" in text for text in told)
    queue = run(ws, "/fila").text
    assert "não foi entregue" in queue and "1 sem resposta" in queue


def test_the_notice_names_each_customer_left_without_an_answer(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    _ask(api)
    api.add(
        f.inbound_text(
            sender=f.BRUNO, sender_name="Bruno", preview="oi", created_at="2026-10-17T12:01:10Z"
        )
    )
    api.reply_error = ApiError(402, "contact_quota_exceeded")
    cycle(cfg, api, FakeHarness('{"reply": "a"}', '{"reply": "b"}'), LATER)
    told = " ".join(text for _, to, text, _ in api.sends if to == f.OWNER)
    assert "Ana Souza" in told and "Bruno" in told
    assert "contatos" in told  # the cause, in words


def test_an_answer_that_expires_unsent_is_handed_over_too(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    _ask(api)
    api.reply_error = ApiError(0, "network")
    cycle(cfg, api, FakeHarness('{"reply": "Custa R$ 490."}'), LATER)
    assert load_state(ws, ANA).state is ContactState.ACTIVE
    cycle(cfg, api, FakeHarness(), T0 + timedelta(hours=8))
    assert load_state(ws, ANA).state is ContactState.HANDOFF


def test_a_delivered_answer_stays_in_the_conversation(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    _ask(api)
    cycle(cfg, api, FakeHarness('{"reply": "Custa R$ 490."}'), LATER)
    assert load_state(ws, ANA).state is ContactState.ACTIVE
    assert len(read_lines(ws, ANA)) == 2


def test_a_refused_confirmation_keeps_the_opt_out(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    api.add(f.inbound_text(preview="parar de receber", created_at="2026-10-17T12:01:00Z"))
    api.reply_error = ApiError(402, "contact_quota_exceeded")
    cycle(cfg, api, FakeHarness('{"reply": "Ok.", "state": "do_not_contact"}'), LATER)
    assert load_state(ws, ANA).state is ContactState.DO_NOT_CONTACT
    told = [text for _, to, text, _ in api.sends if to == f.OWNER]
    assert any("Ana Souza" in text and "não foi entregue" in text for text in told)
    assert open_escalations(ws) == []


def test_a_refused_hand_off_message_keeps_why_the_person_is_needed(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    _ask(api)
    api.reply_error = ApiError(402, "contact_quota_exceeded")
    decision = {
        "reply": None,
        "escalate": {"reason": "cobranca em dobro", "summary": "quer estorno", "urgency": "high"},
    }
    cycle(cfg, api, FakeHarness(json.dumps(decision)), LATER)
    [row] = open_escalations(ws)
    assert row["reason"].startswith("cobranca em dobro") and row["summary"] == "quer estorno"
    assert "não foi entregue" in row["reason"]
    assert load_state(ws, ANA).state is ContactState.HANDOFF


def test_a_session_can_record_the_room_it_read(tmp_path: Path) -> None:
    from tests.unit.test_cli import init
    from tests.unit.test_cli import run as cli

    init(tmp_path)
    contacts = tmp_path / "c.json"
    contacts.write_text('{"used": 1, "quota": 2, "resets_at": "2026-11-01T00:00:00Z"}')
    messages = tmp_path / "m.json"
    messages.write_text('{"used": 5, "quota": 300}')
    code, out = cli(
        tmp_path, "room", "--contacts", str(contacts), "--messages", str(messages),
        "--now", "2026-10-17T12:00:00Z",
    )  # fmt: skip
    assert code == 0 and any("1 de 2" in line for line in out["lines"])
    contacts.write_text("not json")
    code, out = cli(
        tmp_path, "room", "--contacts", str(contacts), "--messages", str(messages),
        "--now", "2026-10-17T12:00:00Z",
    )  # fmt: skip
    assert code == 1 and out["ok"] is False


def test_status_shows_the_room_left_in_the_cycle(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    api.room = {
        "contacts": {"used": 1, "quota": 2, "resets_at": "2026-11-01T00:00:00Z"},
        "messages": {"used": 34, "quota": 300, "resets_at": "2026-11-01T00:00:00Z"},
    }
    cycle(cfg, api, FakeHarness(), LATER)
    pt = run(ws, "/status", at=LATER).text
    assert "1 de 2" in pt and "34 de 300" in pt and "01/11" in pt
    assert "administrador" in pt
    config = __import__("tn_assist.config", fromlist=["x"])
    saved = config.load_config(ws)
    saved["lang"] = "en"
    config.save_config(ws, saved)
    assert "1 of 2" in run(ws, "/status", at=LATER).text


@pytest.mark.parametrize("room", [None, {"contacts": {"used": "x"}}])
def test_status_says_nothing_it_does_not_know(tmp_path: Path, room: object) -> None:
    ws, cfg, api = setup(tmp_path)
    api.room = room
    cycle(cfg, api, FakeHarness(), LATER)
    assert "no ciclo" not in run(ws, "/status", at=LATER).text


def test_old_figures_are_not_shown(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    api.room = {"contacts": {"used": 1, "quota": 2}, "messages": {"used": 3, "quota": 300}}
    cycle(cfg, api, FakeHarness(), LATER)
    assert "no ciclo" not in run(ws, "/status", at=T0 + timedelta(days=2)).text


def test_the_client_reads_both_quotas(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def call(self, method: str, path: str, *args: object) -> dict[str, int]:  # type: ignore[no-untyped-def]
        asked.append(path)
        return {"used": 1, "quota": 2}

    monkeypatch.setattr(RestApi, "_call", call)
    room = RestApi("https://x.invalid", "k", f.NUM).quota(f.NUM)
    assert room == {"contacts": {"used": 1, "quota": 2}, "messages": {"used": 1, "quota": 2}}
    assert asked == [
        f"/v1/numbers/{f.NUM}/contacts/quota",
        f"/v1/numbers/{f.NUM}/messages/quota",
    ]
