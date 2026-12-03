"""Defects found by using 1.5.19 (spec 2026-11-29 service and readiness, D8 to D13)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.unit.test_console import run
from tests.unit.test_runner import ANA, T0, cycle, setup
from tn_assist import pack
from tn_assist.apply import hand_over_undelivered, parse_decision
from tn_assist.closing import is_closing
from tn_assist.config import load_config, save_config
from tn_assist.state import ContactState, load_state, save_state

LATER = T0 + timedelta(minutes=1)
HANDOFF = json.dumps(
    {"reply": None, "escalate": {"reason": "foto", "summary": "mandou foto", "urgency": "normal"}}
)


@pytest.fixture
def bahia(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The computer that runs the attendant, three hours behind UTC."""
    monkeypatch.setenv("TZ", "America/Bahia")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


# --- D8: closings -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "text", ["show brigada viu", "ata ok obg", "ah ta, obrigado", "valeu viu 👍", "ahh blz"]
)
def test_a_thanks_with_a_small_word_around_it_closes(text: str) -> None:
    assert is_closing(text)


@pytest.mark.parametrize("text", ["viu", "ata", "ah", "viu?", "ah pode", "ata sim"])
def test_the_small_words_alone_or_with_a_yes_do_not_close(text: str) -> None:
    assert not is_closing(text)


# --- D9: a notice never shows an empty last message -------------------------------------


@pytest.mark.parametrize(
    ("kind", "said"),
    [
        ("image", "[imagem]"),
        ("audio", "[áudio]"),
        ("video", "[vídeo]"),
        ("document", "[arquivo]"),
        ("sticker", "[figurinha]"),
        ("location", "[localização]"),
        ("contact_card", "[contato]"),
        ("something_new", "[mensagem sem texto]"),
    ],
)
def test_the_notice_names_a_message_without_text(tmp_path: Path, kind: str, said: str) -> None:
    ws, cfg, api = setup(tmp_path)
    event = f.inbound_text(preview="[media]", content_type=kind, created_at="2026-10-17T12:01:00Z")
    api.add(event)
    api.texts[event["data"]["id"]] = ""  # read in full: there is no text
    cycle(cfg, api, FakeHarness(HANDOFF), LATER)
    told = [text for _, to, text, _ in api.sends if to == f.OWNER]
    assert any(f"Última mensagem: {said}" in text for text in told), told


# --- D10: a hand-off asks nothing -------------------------------------------------------


def test_the_customer_prompt_says_a_hand_off_asks_nothing() -> None:
    rule = "You keep answering this conversation until the person writes"
    assert rule in Path(pack.__file__).read_text(encoding="utf-8")
    reference = Path(pack.__file__).parents[2] / "references" / "contact-turn.md"
    assert rule in reference.read_text(encoding="utf-8")


# --- D11: an undelivered message says how to give the conversation back -----------------


@pytest.mark.parametrize("state", [ContactState.HANDOFF, ContactState.PAUSED])
def test_an_undelivered_notice_about_a_stopped_conversation_carries_the_command(
    tmp_path: Path, state: ContactState
) -> None:
    ws, cfg, api = setup(tmp_path)
    api.add(f.inbound_text(preview="quanto custa?", created_at="2026-10-17T12:01:00Z"))
    cycle(cfg, api, FakeHarness(HANDOFF), LATER)
    record = load_state(ws, ANA)
    save_state(ws, ANA, record.__class__(**{**record.__dict__, "state": state}))
    actions = hand_over_undelivered(ws, f.ANA, "k1", "contact_quota_exceeded", LATER)
    texts = " ".join(getattr(a, "text", "") for a in actions)
    assert f"/devolver {f.ANA}" in texts


def test_an_undelivered_notice_never_offers_to_resume_an_opt_out(tmp_path: Path) -> None:
    ws, cfg, api = setup(tmp_path)
    api.add(f.inbound_text(preview="parar de receber", created_at="2026-10-17T12:01:00Z"))
    cycle(cfg, api, FakeHarness('{"reply": "Ok.", "state": "do_not_contact"}'), LATER)
    assert load_state(ws, ANA).state is ContactState.DO_NOT_CONTACT
    actions = hand_over_undelivered(ws, f.ANA, "k1", "contact_quota_exceeded", LATER)
    texts = " ".join(getattr(a, "text", "") for a in actions)
    assert "não foi entregue" in texts and "/devolver" not in texts


# --- D12: the account room --------------------------------------------------------------


@pytest.mark.parametrize(
    "bad", ['{"error": "rate_limit_exceeded"}', "[1, 2]", '"x"', '{"used": true, "quota": 2}']
)
def test_recording_the_room_refuses_what_is_not_figures_and_keeps_the_last_ones(
    tmp_path: Path, bad: str
) -> None:
    from tests.unit.test_cli import init
    from tests.unit.test_cli import run as cli

    init(tmp_path)
    contacts, messages = tmp_path / "c.json", tmp_path / "m.json"
    contacts.write_text('{"used": 1, "quota": 2}')
    messages.write_text('{"used": 5, "quota": 300}')
    args = ("room", "--contacts", str(contacts), "--messages", str(messages))
    now = ("--now", "2026-10-17T12:00:00Z")
    assert cli(tmp_path, *args, *now)[0] == 0
    saved = next(tmp_path.rglob("room.json")).read_text()
    messages.write_text(bad)
    code, out = cli(tmp_path, *args, *now)
    assert code == 1 and out["ok"] is False
    assert next(tmp_path.rglob("room.json")).read_text() == saved


def test_the_session_records_the_room_before_answering_the_status_command() -> None:
    tick = Path(pack.__file__).parents[2] / "references" / "tick.md"
    assert "before you run the status command" in tick.read_text(encoding="utf-8")


# --- D13: times a person reads ----------------------------------------------------------


@pytest.mark.parametrize(
    ("lang", "cycle_at", "restart"),
    [("pt", "17/10 09:01", "31/10"), ("en", "Oct 17, 09:01", "Oct 31")],
)
def test_the_status_answer_speaks_the_local_time(
    tmp_path: Path, bahia: None, lang: str, cycle_at: str, restart: str
) -> None:
    ws, cfg, api = setup(tmp_path)
    config = load_config(ws)
    config["lang"] = lang
    save_config(ws, config)
    room = {"used": 1, "quota": 2, "resets_at": "2026-11-01T00:42:30Z"}
    api.room = {"contacts": room, "messages": room}
    cycle(cfg, api, FakeHarness(), LATER)
    text = run(ws, "/status", at=LATER).text
    assert cycle_at in text and restart in text
    assert "T12:01" not in text and "Z\n" not in text


# --- D15: the prompt says how a fact is named, so a good answer is not thrown away ------


@pytest.mark.parametrize("prompt", ["CONTACT_OUTPUT_FORMAT", "COMPACTION_CONTRACT"])
def test_the_prompt_says_how_a_fact_is_named(prompt: str) -> None:
    text = getattr(pack, prompt)
    assert pack.FACT_KEY_RULE in text
    assert "lowercase English letters, digits and underscores" in pack.FACT_KEY_RULE
    assert "customer_goal" in pack.FACT_KEY_RULE


def test_the_example_of_the_rule_is_a_name_the_helper_accepts() -> None:
    raw = '{"reply": "ok", "facts": [{"key": "customer_goal", "value": "comprar"}]}'
    assert [fact.key for fact in parse_decision("contact", raw).facts] == ["customer_goal"]
