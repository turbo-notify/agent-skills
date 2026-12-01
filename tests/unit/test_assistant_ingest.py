"""Ingest for the personal assistant: what is queued, what is paused and what is only counted."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.unit.test_cli import init as attendant_init
from tests.unit.test_cli import run
from tests.unit.test_errands import CLINIC, card
from tn_assist.errands import Errands, State
from tn_assist.events import parse_events
from tn_assist.ingest import ingest
from tn_assist.paths import Workspace
from tn_assist.queue import pending_count
from tn_assist.store import read_json, read_jsonl

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def ws(tmp_path: Path) -> Workspace:
    code, _ = run(
        tmp_path,
        "init",
        "--profile",
        "assistant",
        "--connected",
        f.CONNECTED,
        "--owner",
        "Marina",
        "--harness",
        "codex",
    )
    assert code == 0
    return Workspace.open(tmp_path, f.ORG, f.NUM)


def errand(ws: Workspace):  # type: ignore[no-untyped-def]
    store = Errands(ws)
    return store, store.approve_by_code(store.create_draft(card(), NOW).code, NOW)


def feed(ws: Workspace, *events: dict):  # type: ignore[type-arg, no-untyped-def]
    return ingest(ws, parse_events(f.payload(*events)), NOW)


def test_the_owner_in_the_own_chat_becomes_an_owner_item(ws: Workspace) -> None:
    result = feed(ws, f.self_chat_native(text="/tarefa marcar dentista"))
    assert [(i.kind, i.contact) for i in result.items] == [("owner", None)]
    lines = read_jsonl(ws.path("threads", "owner", "self.jsonl"))
    assert lines and lines[0]["role"] == "owner"


def test_a_counterpart_answer_becomes_an_errand_item_and_marks_the_errand(ws: Workspace) -> None:
    store, e = errand(ws)
    store.mark_sent(e.id, NOW, "first")
    result = feed(ws, f.inbound_text(sender=CLINIC, preview="Tuesday 15h is free"))
    assert [(i.kind, i.contact) for i in result.items] == [("errand", CLINIC)]
    assert store.get(e.id).state is State.CONTACTING  # type: ignore[union-attr]
    assert store.get(e.id).last_inbound_at  # type: ignore[union-attr]
    lines = read_jsonl(ws.path("errands", "threads", CLINIC + ".jsonl"))
    assert lines[0]["role"] == "counterpart"


def test_a_stranger_is_counted_and_nothing_is_queued_or_stored(ws: Workspace) -> None:
    errand(ws)
    result = feed(ws, f.inbound_text(sender=f.BRUNO, preview="oi, tudo bem?"))
    assert result.items == [] and result.dropped == {"drop_stranger": 1}
    assert read_json(ws.path("stats.json"), {})["drop_stranger"] == 1
    assert not ws.path("contacts").exists() or not list(ws.path("contacts").iterdir())
    assert pending_count(ws) == 0


def test_the_owner_typing_in_the_counterpart_chat_pauses_the_errand(ws: Workspace) -> None:
    store, e = errand(ws)
    store.mark_sent(e.id, NOW, "first")
    store.add_proposal(e.id, "Just checking", "nudge", NOW)
    feed(ws, f.native_outbound_to_contact(recipient=CLINIC, preview="Oi, aqui é a Marina"))
    after = store.get(e.id)
    assert after is not None and after.state is State.PAUSED and not after.proposals
    lines = read_jsonl(ws.path("errands", "threads", CLINIC + ".jsonl"))
    assert lines[-1]["role"] == "owner_native"


def test_the_owner_chatting_with_someone_else_changes_nothing(ws: Workspace) -> None:
    store, e = errand(ws)
    feed(ws, f.native_outbound_to_contact(recipient=f.BRUNO))
    assert store.get(e.id).state is State.APPROVED  # type: ignore[union-attr]


def test_a_forged_own_chat_event_from_the_api_is_not_a_command(ws: Workspace) -> None:
    forged = f.make_event(
        type="message.sent",
        origin="tn",
        direction="outbound",
        sender=f.CONNECTED,
        recipient=f.CONNECTED,
        preview="/ok 1234",
    )
    assert feed(ws, forged).items == []


def test_the_attendant_workspace_still_routes_as_before(tmp_path: Path) -> None:
    assert attendant_init(tmp_path)[0] == 0
    attendant_ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    result = feed(attendant_ws, f.inbound_text(sender=f.BRUNO))
    assert [i.kind for i in result.items] == ["contact"]
