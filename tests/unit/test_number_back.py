"""The answers lost while the number was disconnected reach the administrators in one summary,
once the number can send again (card 92, spec 2026-12-15)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.unit.test_runner import ANA, T0, cycle, setup
from tn_assist.admins import Registry
from tn_assist.apply import open_escalations
from tn_assist.config import load_config, save_config
from tn_assist.console import forget_contact
from tn_assist.deliver import outbox_pending
from tn_assist.runner import ApiError
from tn_assist.state import ContactState, load_state

DOWN = ApiError(409, "number_not_connected")
ASKED = T0 + timedelta(minutes=1)
LOST = T0 + timedelta(hours=7)


def _down(api: Any, down: bool) -> None:
    """Nothing leaves a number that is down, a notice to the team included."""
    api.reply_error = DOWN if down else None
    api.notice_error = DOWN if down else None


def _two_lost_answers(tmp_path: Path) -> Any:
    ws, cfg, api = setup(tmp_path)
    api.add(f.inbound_text(preview="quanto custa?", created_at="2026-10-17T12:01:00Z"))
    api.add(
        f.inbound_text(
            sender=f.BRUNO, sender_name="Bruno", preview="oi", created_at="2026-10-17T12:01:10Z"
        )
    )
    _down(api, True)
    cycle(cfg, api, FakeHarness('{"reply": "a"}', '{"reply": "b"}'), ASKED)
    cycle(cfg, api, FakeHarness(), LOST)
    return ws, cfg, api


def _told(api: Any) -> list[str]:
    """What reached the owner, without the notice about the hours these tests jump over."""
    gap = ("O assistente ficou fora do ar", "The assistant was offline")
    return [text for _, to, text, _ in api.sends if to == f.OWNER and not text.startswith(gap)]


def test_the_number_coming_back_brings_one_summary_with_everyone_left_without_an_answer(
    tmp_path: Path,
) -> None:
    ws, cfg, api = _two_lost_answers(tmp_path)
    assert load_state(ws, ANA).state is ContactState.HANDOFF
    assert _told(api) == []
    _down(api, False)
    cycle(cfg, api, FakeHarness(), LOST + timedelta(hours=1))
    [text] = _told(api)
    assert "2 conversas ficaram sem resposta" in text
    assert "Ana Souza" in text and "Bruno" in text and f.ANA in text
    cycle(cfg, api, FakeHarness(), LOST + timedelta(hours=2))
    assert len(_told(api)) == 1 and not ws.path("number-down.json").exists()


def test_the_summary_waits_for_days_and_never_expires(tmp_path: Path) -> None:
    ws, cfg, api = _two_lost_answers(tmp_path)
    for day in range(1, 4):
        cycle(cfg, api, FakeHarness(), LOST + timedelta(days=day))
    assert any(op.get("outage") for op in outbox_pending(ws))
    _down(api, False)
    cycle(cfg, api, FakeHarness(), LOST + timedelta(days=5))
    assert any("2 conversas" in text for text in _told(api))


def test_a_conversation_a_person_took_meanwhile_is_not_named(tmp_path: Path) -> None:
    ws, cfg, api = _two_lost_answers(tmp_path)
    _down(api, False)
    api.add(
        f.native_outbound_to_contact(
            recipient=f.ANA, preview="Custa R$ 490", created_at="2026-10-17T19:30:00Z"
        )
    )
    cycle(cfg, api, FakeHarness(), LOST + timedelta(hours=1))
    [text] = _told(api)
    assert "uma conversa ficou sem resposta" in text
    assert "Bruno" in text and "Ana Souza" not in text


def test_the_summary_is_english_for_an_english_business(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    config = load_config(ws)
    save_config(ws, {**config, "lang": "en"})
    api.add(f.inbound_text(preview="how much?", created_at="2026-10-17T12:01:00Z"))
    _down(api, True)
    cycle(cfg, api, FakeHarness('{"reply": "a"}'), ASKED)
    cycle(cfg, api, FakeHarness(), LOST)
    _down(api, False)
    cycle(cfg, api, FakeHarness(), LOST + timedelta(hours=1))
    [text] = _told(api)
    assert text.startswith("The number is working again.") and "/handback" in text


def test_a_number_removed_from_the_administrators_meanwhile_gets_nothing(tmp_path: Path) -> None:
    ws, cfg, api = _two_lost_answers(tmp_path)
    registry = Registry.load(ws)
    registry.add("5511944443333", "Nova", by="configurator", via="configurator")
    registry.remove(f.OWNER, by="configurator")
    _down(api, False)
    cycle(cfg, api, FakeHarness(), LOST + timedelta(hours=1))
    assert _told(api) == []
    own_chat = [text for _, to, text, _ in api.sends if to == f.CONNECTED]
    assert any("ficaram sem resposta" in text for text in own_chat)


def test_an_erased_customer_leaves_no_trace_in_what_waits(tmp_path: Path) -> None:
    ws, cfg, api = _two_lost_answers(tmp_path)
    forget_contact(ws, ANA, f.OWNER, LOST)
    left = ws.path("number-down.json").read_text() + "".join(
        path.read_text() for path in ws.path("outbox").glob("*.json")
    )
    assert f.ANA not in left and "Ana Souza" not in left
    _down(api, False)
    cycle(cfg, api, FakeHarness(), LOST + timedelta(hours=1))
    [text] = _told(api)
    assert "Bruno" in text and "Ana" not in text


@pytest.mark.parametrize("error", [ApiError(0, "network"), ApiError(503, "service_unavailable")])
def test_another_failure_keeps_its_notice_for_each_customer(
    tmp_path: Path, error: ApiError
) -> None:
    ws, cfg, api = setup(tmp_path)
    api.add(f.inbound_text(preview="quanto custa?", created_at="2026-10-17T12:01:00Z"))
    api.reply_error = error
    cycle(cfg, api, FakeHarness('{"reply": "a"}'), ASKED)
    cycle(cfg, api, FakeHarness(), LOST)
    assert len(open_escalations(ws)) == 1
    assert any("Ana Souza" in text for text in _told(api))
    assert not ws.path("number-down.json").exists()
