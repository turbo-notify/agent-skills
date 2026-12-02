"""The personal assistant in a chat session: the same helper commands, no runner."""

from __future__ import annotations

import json
from pathlib import Path

from tests.support import factories as f
from tests.unit.test_cli import NOW, run, write
from tests.unit.test_errands import CLINIC
from tn_assist.errands import Errands, State
from tn_assist.paths import Workspace

REQUEST = "book the dentist next week with Clinic Sorriso, number 11 98888 7777"
CARD = {
    "goal": "Book a dentist appointment next week",
    "counterpart_name": "Clinic Sorriso",
    "counterpart_number": CLINIC,
    "may_say": ["my name is Marina"],
    "may_commit": ["any slot Tuesday afternoon"],
    "never": ["change the date"],
    "deadline": "2026-10-24T12:00:00Z",
}


def init_assistant(base: Path) -> None:
    code, _ = run(
        base,
        "init",
        "--profile",
        "assistant",
        "--connected",
        f.CONNECTED,
        "--owner",
        "Marina",
        "--lang",
        "en",
        "--harness",
        "claude-code",
        "--now",
        NOW,
    )
    assert code == 0
    run(base, "cursor", "--set", "evt_" + "0" * 32)


def lease(base: Path, event: dict) -> dict:  # type: ignore[type-arg]
    page = write(base / f"{event['id']}.json", f.payload(event))
    run(base, "ingest", "--file", page, "--now", NOW)
    _, leased = run(base, "next", "--now", NOW)  # no --kinds: the profile decides
    assert leased["item"] is not None
    return leased["item"]  # type: ignore[no-any-return]


def apply(base: Path, item: dict, decision: dict) -> dict:  # type: ignore[type-arg]
    path = base / "decision.json"
    path.write_text(json.dumps(decision))
    code, out = run(base, "apply", "--item", item["id"], "--decision-file", str(path), "--now", NOW)
    assert code == 0, out
    return out


def test_status_and_doctor_know_the_profile(tmp_path: Path) -> None:
    init_assistant(tmp_path)
    _, status = run(tmp_path, "status", "--now", NOW)
    assert status["profile"] == "assistant" and status["errands_open"] == 0
    _, doctor = run(tmp_path, "doctor", "--now", NOW)
    names = [c["id"] for c in doctor["checks"]]
    assert "errands" in names and "admins" not in names and "knowledge" not in names


def test_a_session_runs_the_owner_and_the_errand_turn(tmp_path: Path) -> None:
    init_assistant(tmp_path)
    ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    request = f.self_chat_native(text=REQUEST)
    item = lease(tmp_path, request)
    assert item["kind"] == "owner"
    text = tmp_path / "text.txt"
    text.write_text(REQUEST)
    run(tmp_path, "set-text", "--item", item["id"], "--event", request["id"], "--file", str(text))
    _, pack = run(tmp_path, "pack", "--item", item["id"], "--now", NOW)
    assert REQUEST in pack["pack"] and "owner_message_" in pack["pack"]

    out = apply(tmp_path, item, {"reply": None, "card": CARD})
    assert any("/ok " in op["text"] and op["to"] == f.CONNECTED for op in out["deliveries"])
    (draft,) = Errands(ws).all()

    # the owner types /ok; the command runs without a model and starts the errand
    approve = f.self_chat_native(text=f"/ok {draft.code}")
    item = lease(tmp_path, approve)
    text.write_text(f"/ok {draft.code}")
    run(tmp_path, "set-text", "--item", item["id"], "--event", approve["id"], "--file", str(text))
    _, console = run(tmp_path, "run-console", "--item", item["id"], "--now", NOW)
    assert console["needs_model"] is False
    assert any("approved" in op["text"] for op in console["deliveries"])

    _, leased = run(tmp_path, "next", "--now", NOW)
    errand_item = leased["item"]
    assert errand_item["kind"] == "errand" and errand_item["contact"] == CLINIC
    out = apply(
        tmp_path,
        errand_item,
        {"action": "reply", "reply": "Hi! An appointment next week?", "language": "en"},
    )
    assert any("/send 1" in op["text"] for op in out["deliveries"])

    # /send releases it: the delivery carries the errand, and the errand moves on
    release = f.self_chat_native(text="/send 1")
    item = lease(tmp_path, release)
    text.write_text("/send 1")
    run(tmp_path, "set-text", "--item", item["id"], "--event", release["id"], "--file", str(text))
    _, console = run(tmp_path, "run-console", "--item", item["id"], "--now", NOW)
    sends = [op for op in console["deliveries"] if op.get("errand")]
    assert len(sends) == 1 and sends[0]["to"] == CLINIC and "virtual assistant" in sends[0]["text"]
    # handed out is not sent: the errand moves on only when the agent says it was delivered
    assert Errands(ws).get(draft.id).state is State.APPROVED  # type: ignore[union-attr]
    _, done = run(tmp_path, "delivered", "--key", sends[0]["idempotency_key"], "--now", NOW)
    assert done["delivered"] is True
    assert Errands(ws).get(draft.id).state is State.WAITING  # type: ignore[union-attr]
    _, again = run(tmp_path, "delivered", "--key", sends[0]["idempotency_key"], "--now", NOW)
    assert again["delivered"] is False


def test_a_session_item_of_a_closed_errand_sends_nothing(tmp_path: Path) -> None:
    init_assistant(tmp_path)
    ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    store = Errands(ws)
    from datetime import datetime, timezone

    from tn_assist.errands import validate_card

    now = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)
    card = validate_card(CARD, connected_number=f.CONNECTED, now=now)
    errand = store.approve_by_code(store.create_draft(card, now).code, now)
    proposal = store.add_proposal(errand.id, "Hello", "first", now)
    store.cancel(errand.id)
    release = f.self_chat_native(text=f"/send {proposal.n}")
    item = lease(tmp_path, release)
    text = tmp_path / "t.txt"
    text.write_text(f"/send {proposal.n}")
    run(tmp_path, "set-text", "--item", item["id"], "--event", release["id"], "--file", str(text))
    _, console = run(tmp_path, "run-console", "--item", item["id"], "--now", NOW)
    assert [op for op in console["deliveries"] if op.get("errand")] == []


def test_a_message_released_at_night_is_held_and_checked_again_before_it_leaves(
    tmp_path: Path,
) -> None:
    init_assistant(tmp_path)
    ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    store = Errands(ws)
    from datetime import datetime, timezone

    from tn_assist.errands import validate_card

    now = datetime(2026, 10, 17, 23, 0, tzinfo=timezone.utc)
    night = "2026-10-17T23:00:00Z"
    card = validate_card(CARD, connected_number=f.CONNECTED, now=now)
    errand = store.approve_by_code(store.create_draft(card, now).code, now)
    proposal = store.add_proposal(errand.id, "Hello", "first", now)
    release = f.self_chat_native(text=f"/send {proposal.n}")
    item = lease(tmp_path, release)
    text = tmp_path / "t.txt"
    text.write_text(f"/send {proposal.n}")
    run(tmp_path, "set-text", "--item", item["id"], "--event", release["id"], "--file", str(text))
    _, console = run(tmp_path, "run-console", "--item", item["id"], "--now", night)
    assert [op for op in console["deliveries"] if op.get("errand")] == []  # held, not handed out
    _, early = run(tmp_path, "reminders", "--now", "2026-10-18T05:00:00Z")
    assert [op for op in early["deliveries"] if op.get("errand")] == []
    _, morning = run(tmp_path, "reminders", "--now", "2026-10-18T07:05:00Z")
    assert len([op for op in morning["deliveries"] if op.get("errand")]) == 1

    # a pause in between: it is dropped, never handed out
    store.pause(errand.id)
    _, after = run(tmp_path, "reminders", "--now", "2026-10-18T07:06:00Z")
    assert [op for op in after["deliveries"] if op.get("errand")] == []


def test_next_skips_the_turn_of_an_errand_that_was_cancelled(tmp_path: Path) -> None:
    init_assistant(tmp_path)
    ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    from datetime import datetime, timezone

    from tn_assist.errands import validate_card

    now = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)
    store = Errands(ws)
    errand = store.approve_by_code(
        store.create_draft(validate_card(CARD, connected_number=f.CONNECTED, now=now), now).code,
        now,
    )
    reply = f.inbound_text(sender=CLINIC, preview="Tuesday works")
    page = write(tmp_path / "reply.json", f.payload(reply))
    run(tmp_path, "ingest", "--file", page, "--now", NOW)  # queues an errand turn
    store.cancel(errand.id)
    code, leased = run(tmp_path, "next", "--now", NOW)
    assert code == 0 and leased["item"] is None  # no crash, nothing to decide


def test_a_notice_to_the_owner_survives_a_crash_of_the_agent(tmp_path: Path) -> None:
    init_assistant(tmp_path)
    ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    request = f.self_chat_native(text="/status")
    item = lease(tmp_path, request)
    text = tmp_path / "t.txt"
    text.write_text("/status")
    run(tmp_path, "set-text", "--item", item["id"], "--event", request["id"], "--file", str(text))
    _, console = run(tmp_path, "run-console", "--item", item["id"], "--now", NOW)
    (notice,) = console["deliveries"]
    assert notice["to"] == f.CONNECTED
    # the agent crashed before sending: the next `reminders` hands the same notice out again
    _, again = run(tmp_path, "reminders", "--now", NOW)
    assert [op["idempotency_key"] for op in again["deliveries"]] == [notice["idempotency_key"]]
    run(tmp_path, "delivered", "--key", notice["idempotency_key"], "--now", NOW)
    _, none = run(tmp_path, "reminders", "--now", NOW)
    assert none["deliveries"] == []
    assert ws.path("outbox").is_dir()


def test_next_hands_out_an_on_hold_item_only_to_store_its_text(tmp_path: Path) -> None:
    init_assistant(tmp_path)
    ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    from datetime import datetime, timezone

    from tn_assist.errands import validate_card

    now = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)
    store = Errands(ws)
    errand = store.approve_by_code(
        store.create_draft(validate_card(CARD, connected_number=f.CONNECTED, now=now), now).code,
        now,
    )
    store.pause(errand.id)
    page = write(tmp_path / "r.json", f.payload(f.inbound_text(sender=CLINIC, preview="Tuesday")))
    run(tmp_path, "ingest", "--file", page, "--now", NOW)
    _, leased = run(tmp_path, "next", "--now", NOW)
    assert leased["item"]["on_hold"] is True and leased["item"]["hydrate"]


def test_a_delivery_refused_for_good_is_reported_and_stops_coming_back(tmp_path: Path) -> None:
    init_assistant(tmp_path)
    ws = Workspace.open(tmp_path, f.ORG, f.NUM)
    from datetime import datetime, timezone

    from tn_assist.errands import validate_card

    now = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)
    store = Errands(ws)
    errand = store.approve_by_code(
        store.create_draft(validate_card(CARD, connected_number=f.CONNECTED, now=now), now).code,
        now,
    )
    proposal = store.add_proposal(errand.id, "Hello", "first", now)
    release = f.self_chat_native(text=f"/send {proposal.n}")
    item = lease(tmp_path, release)
    text = tmp_path / "t.txt"
    text.write_text(f"/send {proposal.n}")
    run(tmp_path, "set-text", "--item", item["id"], "--event", release["id"], "--file", str(text))
    _, console = run(tmp_path, "run-console", "--item", item["id"], "--now", NOW)
    (send,) = [op for op in console["deliveries"] if op.get("errand")]
    _, refused = run(
        tmp_path, "delivered", "--key", send["idempotency_key"], "--refused", "not_on_whatsapp"
    )
    assert refused["refused"] is True
    assert any("was not delivered" in op["text"] for op in refused["deliveries"])
    assert store.get(errand.id).state is State.NEEDS_OWNER  # type: ignore[union-attr]
    _, again = run(tmp_path, "reminders", "--now", NOW)
    assert [op for op in again["deliveries"] if op.get("errand")] == []
