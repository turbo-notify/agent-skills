"""A console conversation keeps what the helper said, not only what the person wrote.

Spec 2026-12-03 (console conversations keep the helper's own words). Seen in production: the
owner asked "do you know anything about TN?", got an answer, asked "what are the plans?" and the
next answer began as if the first had never been given, because only the owner's lines were
stored.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from tests.support import factories as f
from tests.support.fakes import FakeApi, FakeHarness
from tests.support.workspace import make_workspace
from tn_assist.assistant import after_delivery
from tn_assist.cli import main
from tn_assist.config import load_config, save_config
from tn_assist.deliver import outbox_add, outbox_pending
from tn_assist.memory import purge_expired, read_lines_at
from tn_assist.paths import Workspace
from tn_assist.runner import ApiError, RunnerConfig, run_cycle
from tn_assist.threads import thread_path

KEY = "tn_live_" + "k" * 32
T0 = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
FIRST = "Você já sabe alguma coisa do TN?"
SECOND = "Quais são os planos?"
ANSWER_ONE = "Sim. O Turbo Notify oferece uma API para enviar e receber mensagens no WhatsApp."
ANSWER_TWO = "Há planos Free, Lone Wolf, Business e Custom."


class Rig:
    def __init__(self, tmp_path: Path, **config: Any) -> None:
        self.ws: Workspace = make_workspace(tmp_path)
        saved = load_config(self.ws)
        saved.update({"mode": "auto", "business_name": "Loja Aurora", "harness": "claude-code"})
        saved.update(config)
        save_config(self.ws, saved)
        self.api = FakeApi()
        self.api.add(f.inbound_text(preview="antiga", created_at="2026-12-03T11:00:00Z"))
        self.cfg = RunnerConfig(
            self.ws, "claude-code", api_key=KEY, env={"HOME": "/home/x", "PATH": "/usr/bin"}
        )
        self.at = T0
        self.cycle(FakeHarness())  # primes the cursor on what was there before

    def cycle(self, harness: FakeHarness) -> FakeHarness:
        self.at += timedelta(minutes=1)
        run_cycle(self.cfg, self.api, spawn=harness, now=self.at, fetch_version=None)
        return harness

    def _stamp(self) -> str:
        return (self.at + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def administrator_says(self, text: str, harness: FakeHarness) -> FakeHarness:
        raw = f.inbound_text(sender=f.OWNER, preview=text, created_at=self._stamp())
        self.api.add(raw)
        self.api.texts[raw["data"]["id"]] = text
        return self.cycle(harness)

    def own_chat_says(self, text: str, harness: FakeHarness) -> FakeHarness:
        raw = f.self_chat_native(text=text, created_at=self._stamp())
        self.api.add(raw)
        self.api.texts[raw["data"]["id"]] = text
        return self.cycle(harness)

    def lines(self, kind: str, contact: str | None = None) -> list[tuple[str, str]]:
        return [(ln.role, ln.text) for ln in read_lines_at(thread_path(self.ws, kind, contact))]


def decision(reply: str, **more: Any) -> str:
    return json.dumps({"reply": reply, **more})


def test_an_administrators_answer_is_kept_in_their_thread_once_it_has_left(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.administrator_says(FIRST, FakeHarness(decision(ANSWER_ONE)))
    assert [s[2] for s in rig.api.sends if s[1] == f.OWNER] == [ANSWER_ONE]
    assert rig.lines("admin", f.OWNER) == [("admin", FIRST), ("assistant", ANSWER_ONE)]
    written = read_lines_at(thread_path(rig.ws, "admin", f.OWNER))[-1]
    assert written.direction == "out" and written.at  # said now, with its time


def test_the_next_turn_sees_its_own_earlier_answer_before_the_new_question(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.administrator_says(FIRST, FakeHarness(decision(ANSWER_ONE)))
    second = rig.administrator_says(SECOND, FakeHarness(decision(ANSWER_TWO)))
    prompt = second.children[0].stdin
    recent, new = prompt.split("## New message")[0], prompt.split("## New message")[1]
    assert f"assistant: {ANSWER_ONE}" in recent  # what it already said, in the conversation
    assert recent.index(FIRST) < recent.index(f"assistant: {ANSWER_ONE}")
    assert SECOND in new and ANSWER_ONE not in new


def test_the_attendant_chat_of_the_number_itself_keeps_the_answers_too(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.own_chat_says(FIRST, FakeHarness(decision(ANSWER_ONE)))
    assert [s[2] for s in rig.api.sends if s[1] == f.CONNECTED] == [ANSWER_ONE]
    assert rig.lines("attendant") == [("attendant", FIRST), ("assistant", ANSWER_ONE)]
    second = rig.own_chat_says(SECOND, FakeHarness(decision(ANSWER_TWO)))
    assert f"assistant: {ANSWER_ONE}" in second.children[0].stdin


def test_the_owner_of_a_personal_assistant_gets_the_same_memory(tmp_path: Path) -> None:
    rig = Rig(tmp_path, profile="assistant", lang="en")
    raw = f.self_chat_native(text="what can you do?", created_at=rig._stamp())
    rig.api.add(raw)
    rig.api.texts[raw["data"]["id"]] = "what can you do?"
    rig.cycle(FakeHarness(decision("I run errands for you.", card=None)))
    assert rig.lines("owner") == [
        ("owner", "what can you do?"),
        ("assistant", "I run errands for you."),
    ]
    raw = f.self_chat_native(text="and what else?", created_at=rig._stamp())
    rig.api.add(raw)
    rig.api.texts[raw["data"]["id"]] = "and what else?"
    harness = rig.cycle(FakeHarness(decision("Reminders.", card=None)))
    assert "assistant: I run errands for you." in harness.children[0].stdin


def test_what_code_prints_from_a_template_is_not_kept(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.administrator_says("/ajuda", FakeHarness())
    assert [s for s in rig.api.sends if s[1] == f.OWNER]  # the help text did go out
    assert rig.lines("admin", f.OWNER) == [("admin", "/ajuda")]  # a ritual, not a conversation


def test_a_reply_sent_with_a_command_answer_keeps_the_reply_only(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.administrator_says("quantos clientes?", FakeHarness(decision("Dois.", command="/resumo")))
    sent = [s[2] for s in rig.api.sends if s[1] == f.OWNER]
    assert "Dois." in sent and len(sent) == 2  # the reply and what /resumo printed
    assert rig.lines("admin", f.OWNER) == [("admin", "quantos clientes?"), ("assistant", "Dois.")]


def test_a_reply_that_waits_in_the_outbox_or_was_refused_is_not_kept(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.api.errors = [ApiError(503, "unavailable")]  # transient: held, still to be sent
    rig.administrator_says(FIRST, FakeHarness(decision(ANSWER_ONE)))
    assert rig.lines("admin", f.OWNER) == [("admin", FIRST)]  # nothing said yet
    assert len(outbox_pending(rig.ws)) == 1
    refused = Rig(tmp_path / "refused")
    refused.api.errors = [ApiError(400, "invalid_request")]  # refused for good
    refused.administrator_says(FIRST, FakeHarness(decision(ANSWER_ONE)))
    assert outbox_pending(refused.ws) == []
    assert refused.lines("admin", f.OWNER) == [("admin", FIRST)]  # it never reached the person


def test_a_delivery_noted_twice_after_a_crash_is_kept_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    op = {
        "op": "send",
        "to": f.OWNER,
        "text": ANSWER_ONE,
        "idempotency_key": "n-" + "1" * 32,
        "thread": "admin",
        "thread_contact": f.OWNER,
    }
    after_delivery(rig.ws, op, rig.at)
    after_delivery(rig.ws, op, rig.at + timedelta(seconds=5))
    assert rig.lines("admin", f.OWNER) == [("assistant", ANSWER_ONE)]


def test_the_session_mode_keeps_the_answer_when_the_agent_reports_it_delivered(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    op = {
        "op": "send",
        "to": f.OWNER,
        "text": ANSWER_ONE,
        "idempotency_key": "n-" + "2" * 32,
        "thread": "admin",
        "thread_contact": f.OWNER,
    }
    outbox_add(rig.ws, [op], now=rig.at)
    code = main(
        ["delivered", "--key", op["idempotency_key"]],
        base=tmp_path,
        org=f.ORG,
        number=f.NUM,
    )
    assert code == 0
    assert rig.lines("admin", f.OWNER) == [("assistant", ANSWER_ONE)]


def test_the_kept_answers_leave_with_the_conversation_after_the_retention_window(
    tmp_path: Path,
) -> None:
    rig = Rig(tmp_path)
    op = {
        "op": "send",
        "to": f.OWNER,
        "text": ANSWER_ONE,
        "idempotency_key": "n-" + "3" * 32,
        "thread": "admin",
        "thread_contact": f.OWNER,
    }
    after_delivery(rig.ws, op, rig.at)
    purge_expired(rig.ws, rig.at + timedelta(days=91))
    assert rig.lines("admin", f.OWNER) == []  # same 90 days as what the person wrote


def test_the_attendants_session_keeps_a_console_reply_when_it_hands_it_over(
    tmp_path: Path,
) -> None:  # review round 1: the agent of an attendant session reports no delivery back
    from tn_assist.apply import Say
    from tn_assist.cli import _deliveries

    rig = Rig(tmp_path)  # the attendant profile
    actions = [Say(f.OWNER, ANSWER_ONE, thread="admin", kept=ANSWER_ONE)]
    handed = _deliveries(rig.ws, actions, "item-1", rig.at)
    assert [op["text"] for op in handed] == [ANSWER_ONE]
    assert rig.lines("admin", f.OWNER) == [("assistant", ANSWER_ONE)]
    _deliveries(rig.ws, actions, "item-1", rig.at + timedelta(seconds=9))  # a repeat
    assert rig.lines("admin", f.OWNER) == [("assistant", ANSWER_ONE)]  # once


def test_a_command_hint_printed_by_code_is_not_kept_as_the_helpers_words(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    # /pausar changes something, so the model may not run it: code answers with a hint to send it
    rig.administrator_says("pause tudo", FakeHarness(decision(None, command="/pausar")))
    assert [(role, text) for role, text in rig.lines("admin", f.OWNER)] == [("admin", "pause tudo")]
    sent = [s[2] for s in rig.api.sends if s[1] == f.OWNER]
    assert sent and "/pausar" in sent[-1]  # the hint did go out, only the conversation skips it
