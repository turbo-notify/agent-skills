"""A notice that asks to hand a conversation back carries a button that writes the command.

WhatsApp on a linked device accepts one kind of button, a link. The link opens the chat with the
business's own number with the command already written, so the person only presses send. The
command stays in the text for whoever cannot use the button.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.unit.test_console import run
from tests.unit.test_resolves import customer, say, told, waiting
from tests.unit.test_runner import ANA, T0, cycle, setup
from tn_assist.apply import (
    BUTTON_BODY_MAX,
    NotifyAdmins,
    _pause,
    due_reminders,
    hand_over_undelivered,
)
from tn_assist.commands import parse_command
from tn_assist.config import load_config, save_config
from tn_assist.deliver import expand
from tn_assist.i18n import STRINGS
from tn_assist.pack import _closing_rule
from tn_assist.paths import ContactKey, Workspace
from tn_assist.runner import ApiError, RestApi
from tn_assist.state import ContactState, load_state, save_state

LATER = T0 + timedelta(minutes=1)
BRUNO = ContactKey.parse(f.BRUNO)
LABEL = "Passar ao assistente"


def _escalating(summary: str = "quer um desconto", reason: str = "desconto") -> FakeHarness:
    answer = {
        "reply": "Avisei uma pessoa da equipe.",
        "escalate": {"reason": reason, "summary": summary, "urgency": "normal"},
    }
    return FakeHarness(json.dumps(answer))


def _escalate(tmp_path: Path, harness: FakeHarness | None = None):  # type: ignore[no-untyped-def]
    ws, cfg, api = setup(tmp_path)
    api.add(f.inbound_text(preview="tem desconto?", created_at="2026-10-17T12:00:30Z"))
    cycle(cfg, api, harness or _escalating(), LATER)
    return ws, cfg, api


def _link(number: str, command: str = "devolver") -> str:
    return f"https://wa.me/{f.CONNECTED}?text=%2F{command}%20{number}"


def _buttons(ws: Workspace, actions: list[Any]) -> list[dict[str, str] | None]:
    return [op.get("button") for op in expand(ws, actions, seed="t")]


def _set(ws: Workspace, **values: object) -> None:
    config = load_config(ws)
    config.update(values)
    save_config(ws, config)


def test_the_hand_off_notice_reaches_the_team_with_the_button(tmp_path: Path) -> None:
    ws, _, api = _escalate(tmp_path)
    assert {to for to, _ in api.buttons} == {f.OWNER, f.CONNECTED}
    assert all(b == {"label": LABEL, "url": _link(str(ANA))} for _, b in api.buttons)
    notice = next(text for _, to, text, _ in api.sends if to == f.OWNER)
    assert f"/devolver {ANA}" in notice  # the typed way stays for whoever cannot tap


def test_the_customer_never_receives_a_button(tmp_path: Path) -> None:
    _, _, api = _escalate(tmp_path)
    assert api.replies and f.ANA not in {to for to, _ in api.buttons}


def test_what_the_button_writes_hands_that_conversation_back(tmp_path: Path) -> None:
    ws, _, api = _escalate(tmp_path)
    written = parse_qs(urlsplit(api.buttons[0][1]["url"]).query)["text"][0]
    cmd = parse_command(written)
    assert cmd is not None and cmd.name == "resume"
    run(ws, written)
    assert load_state(ws, ANA).state is ContactState.ACTIVE


def test_an_english_workspace_gets_english_words(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    _set(ws, lang="en")
    api.add(f.inbound_text(preview="any discount?", created_at="2026-10-17T12:00:30Z"))
    cycle(cfg, api, _escalating(), LATER)
    assert api.buttons[0][1] == {"label": "Back to assistant", "url": _link(str(ANA), "handback")}


def test_the_longest_hand_off_still_fits_a_message_with_a_button(tmp_path: Path) -> None:
    ws, _, api = _escalate(tmp_path, _escalating(summary="s" * 600, reason="r" * 300))
    notice = next(text for _, to, text, _ in api.sends if to == f.OWNER)
    assert len(notice) <= 1024 and f"/devolver {ANA}" in notice and api.buttons


def test_the_reminder_carries_the_button(tmp_path: Path) -> None:
    ws, _, _ = _escalate(tmp_path)
    actions = due_reminders(ws, T0 + timedelta(days=2))
    assert actions and all(b and b["url"] == _link(str(ANA)) for b in _buttons(ws, actions))


def test_an_automatic_pause_carries_the_button(tmp_path: Path) -> None:
    ws, _, _ = setup(tmp_path)
    actions = _pause(ws, ANA, "rate_cap", T0, load_state(ws, ANA))
    assert all(b and b["label"] == LABEL for b in _buttons(ws, actions))


def test_an_undelivered_answer_carries_the_button(tmp_path: Path) -> None:
    ws, _, _ = setup(tmp_path)
    actions = hand_over_undelivered(ws, str(ANA), "k1", "invalid_recipient", T0)
    assert actions and all(b and b["url"] == _link(str(ANA)) for b in _buttons(ws, actions))


@pytest.mark.parametrize("command", [f"/assumir {f.ANA}", f"/pausar {f.ANA}"])
def test_stopping_one_conversation_offers_the_way_back(tmp_path: Path, command: str) -> None:
    ws, _, _ = _escalate(tmp_path)
    assert run(ws, command).resume == str(ANA)


def test_a_queue_with_one_person_offers_to_hand_them_back(tmp_path: Path) -> None:
    ws, _, _ = _escalate(tmp_path)
    assert run(ws, "/fila").resume == str(ANA)


def test_a_queue_with_two_people_has_no_button(tmp_path: Path) -> None:
    ws, _, _ = _escalate(tmp_path)
    save_state(ws, BRUNO, load_state(ws, ANA))
    assert run(ws, f"/assumir {f.BRUNO}").resume
    assert run(ws, "/fila").resume is None


def test_nothing_that_reaches_everyone_is_one_tap(tmp_path: Path) -> None:
    ws, _, _ = _escalate(tmp_path)
    assert run(ws, "/pausar").resume is None


def test_a_customer_who_asked_for_silence_is_never_one_tap_away(tmp_path: Path) -> None:
    ws, _, _ = setup(tmp_path)
    save_state(ws, ANA, load_state(ws, ANA).__class__(state=ContactState.DO_NOT_CONTACT))
    assert _buttons(ws, [NotifyAdmins("x", resume=str(ANA))]) == [None, None]


def test_without_a_connected_number_the_notice_is_plain_text(tmp_path: Path) -> None:
    ws, _, _ = setup(tmp_path)
    _set(ws, connected_number="")
    assert _buttons(ws, [NotifyAdmins("x", resume=str(ANA))]) == [None]


def test_a_text_too_long_for_a_button_goes_as_text(tmp_path: Path) -> None:
    ws, _, _ = setup(tmp_path)
    assert set(map(str, _buttons(ws, [NotifyAdmins("x" * 1025, resume=str(ANA))]))) == {"None"}


def test_a_refused_button_costs_nobody_the_notice(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    api.reject_button = ApiError(422, "validation_error")
    api.add(f.inbound_text(preview="tem desconto?", created_at="2026-10-17T12:00:30Z"))
    cycle(cfg, api, _escalating(), LATER)
    told = [to for _, to, text, _ in api.sends if f"/devolver {ANA}" in text]
    assert sorted(told) == sorted([f.OWNER, f.CONNECTED]) and not api.buttons


def test_the_api_receives_a_link_button_message(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []
    client = RestApi("https://api.example.test", "tn_live_" + "k" * 32, f.NUM)
    monkeypatch.setattr(client, "_call", lambda *a: seen.append(a))
    button = {"label": LABEL, "url": _link(str(ANA))}
    client.send(f.NUM, f.OWNER, "aviso", "key-1", None, button)
    method, path, body, key = seen[0]
    assert (method, path, key) == ("POST", f"/v1/numbers/{f.NUM}/messages", "key-1")
    assert body["content"] == {
        "interactive_type": "cta_url",
        "body": "aviso",
        "url_button": {"display_text": LABEL, "url": _link(str(ANA))},
    }


def test_an_assisted_session_is_told_how_to_send_it() -> None:
    root = Path(__file__).resolve().parents[2] / "skills" / "virtual-attendant"
    tick = (root / "references" / "tick.md").read_text(encoding="utf-8")
    assert "send_cta_button" in tick and "button.label" in tick and "button.url" in tick
    assert "send_cta_button" in (root / "SKILL.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("word", ["devolver", "handback", "retomar", "resume", "encerrar", "close"])
def test_the_new_name_works_and_the_old_ones_keep_working(word: str) -> None:
    cmd = parse_command(f"/{word} {f.ANA}")
    assert cmd is not None and cmd.name == "resume" and cmd.args == (f.ANA,)


def test_no_text_people_read_shows_an_old_name() -> None:
    shown = [text for entry in STRINGS.values() for text in entry.values()]
    assert not [text for text in shown if re.search(r"/(retomar|resume|encerrar|close)\b", text)]


@pytest.mark.parametrize(("lang", "word"), [("pt", "/devolver"), ("en", "/handback")])
def test_help_and_the_console_rule_use_the_name_of_that_language(
    tmp_path: Path, lang: str, word: str
) -> None:
    ws, _, _ = setup(tmp_path)
    _set(ws, lang=lang)
    assert word in run(ws, "/ajuda").text and word in _closing_rule(ws)


@pytest.mark.parametrize("reply", ["Anotei para a equipe.", "Anotei. " + "a equipe vê. " * 120])
def test_the_notice_that_the_customer_wrote_again_carries_the_button(
    tmp_path: Path, reply: str
) -> None:
    rig = waiting(tmp_path)
    rig.api.buttons.clear()
    customer(rig, "e então?", FakeHarness(say(reply)))
    assert {to for to, _ in rig.api.buttons} == {f.OWNER, f.CONNECTED}
    assert all(b == {"label": LABEL, "url": _link(str(ANA))} for _, b in rig.api.buttons)
    notice = told(rig)[-1]
    assert "ainda espera uma pessoa" in notice and f"/devolver {ANA}" in notice
    assert len(notice) <= BUTTON_BODY_MAX
