"""From abstract actions to concrete deliveries.

Each delivery is one call that trusted code makes: ``send`` (``send_text``), a normal message, with
an optional ``quote`` of an EARLIER message. The model never makes these calls. Idempotency keys
are derived from the work item, the recipient and the text, so a retry after a crash sends nothing
twice.
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from tn_assist.admins import Registry
from tn_assist.apply import (
    BUTTON_BODY_MAX,
    Action,
    Draft,
    ErrandSend,
    NotifyAdmins,
    NotifySelfChat,
    Reply,
    Say,
)
from tn_assist.config import load_config
from tn_assist.i18n import Lang, t
from tn_assist.memory import Card
from tn_assist.paths import ContactKey, InvalidContactKey, Workspace
from tn_assist.state import ContactState, load_state
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import utc_iso


def _key(seed: str, to: str, text: str) -> str:
    digest = hashlib.sha1(f"{seed}|{to}|{text}".encode()).hexdigest()
    return f"n-{digest[:32]}"


def _name(ws: Workspace, number: str) -> str:
    try:
        fact = Card.load(ws, ContactKey.parse(number)).get("name")
    except InvalidContactKey:
        return number
    return fact.value if fact else number


def _kept(action: Say) -> dict[str, Any]:
    """What a console answer tells the delivery about the chat that must remember it: the thread
    and, for an administrator, who they are (the other threads have one person each)."""
    asks: dict[str, Any] = {"arms": action.arms} if action.arms else {}
    if action.thread is None:
        return asks
    kept: dict[str, Any] = {**asks, "thread": action.thread}
    if action.thread == "admin":
        kept["thread_contact"] = action.to
    if action.kept is not None:
        kept["kept"] = action.kept
    return kept


def _hand_back_button(
    ws: Workspace, connected: str, lang: Lang, contact: str, text: str
) -> dict[str, str] | None:
    """A link that opens the chat with the business's own number with the command written, so the
    person only presses send. WhatsApp accepts no other kind of button here. Never for a customer
    who asked for silence: undoing that takes the typed command."""
    if not connected or len(text) > BUTTON_BODY_MAX:
        return None
    try:
        key = ContactKey.parse(contact)
    except InvalidContactKey:
        return None
    if load_state(ws, key).state is ContactState.DO_NOT_CONTACT:
        return None
    command = f"/{'handback' if lang == 'en' else 'devolver'} {key}"
    return {
        "label": t("hand_back_button", lang),
        "url": f"https://wa.me/{connected}?text={quote(command, safe='')}",
    }


def expand(ws: Workspace, actions: list[Action], *, seed: str) -> list[dict[str, Any]]:
    config = load_config(ws)
    connected = str(config.get("connected_number", ""))
    admins = sorted(Registry.load(ws).numbers())
    lang: Lang = "en" if config.get("lang") == "en" else "pt"
    ops: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def send(to: str, text: str, resume: str | None = None, **extra: Any) -> None:
        if (to, text) in seen:
            return
        seen.add((to, text))
        button = _hand_back_button(ws, connected, lang, resume, text) if resume else None
        if button:
            extra["button"] = button
        ops.append(
            {
                "op": "send",
                "to": to,
                "text": text,
                "idempotency_key": _key(seed, to, text),
                **extra,
            }
        )

    def to_people(text: str, resume: str | None = None) -> None:
        for number in admins:
            send(number, text, resume)
        if connected:
            send(connected, text, resume)

    for action in actions:
        if isinstance(action, Reply):
            ops.append(
                {
                    "op": "send",
                    "to": action.contact,
                    "text": action.text,
                    "idempotency_key": action.idempotency_key,
                    "contact": action.contact,
                    "quote": action.quote_message_id,
                }
            )
        elif isinstance(action, ErrandSend):
            op: dict[str, Any] = {
                "op": "send",
                "to": action.to,
                "text": action.text,
                "idempotency_key": action.idempotency_key,
                "errand": action.errand_id,
                "kind": action.kind,
                "quote": action.quote_message_id,
            }
            if action.not_before:
                op["not_before"] = action.not_before
            ops.append(op)
        elif isinstance(action, (NotifyAdmins, NotifySelfChat)):
            to_people(action.text, action.resume)
        elif isinstance(action, Say):
            to = connected if action.to == "self" else action.to
            send(to, action.text, action.resume, **_kept(action))
        elif isinstance(action, Draft):
            to_people(
                t(
                    "draft_notice",
                    lang,
                    n=str(action.number),
                    name=_name(ws, action.contact),
                    number=action.contact,
                    text=action.text,
                )
            )
    return ops


# --- outbox: deliveries that must survive a crash or a failed call ----------------------------


def outbox_add(ws: Workspace, ops: list[dict[str, Any]], *, now: datetime | None = None) -> None:
    """Write each delivery down before trying it; the idempotency key makes a retry safe."""
    stamp = utc_iso(now or datetime.now(timezone.utc))
    for op in ops:
        path = ws.path("outbox", f"{op['idempotency_key']}.json")
        if not path.exists():
            # ``seq`` keeps the order in which deliveries were queued, inside one second too
            write_json_atomic(
                path, {**op, "queued_at": stamp, "attempts": 0, "seq": time.monotonic_ns()}
            )


def outbox_update(ws: Workspace, op: dict[str, Any], **changes: Any) -> None:
    write_json_atomic(ws.path("outbox", f"{op['idempotency_key']}.json"), {**op, **changes})


def outbox_pending(ws: Workspace) -> list[dict[str, Any]]:
    folder = ws.path("outbox")
    if not folder.is_dir():
        return []
    rows = [
        r
        for r in (read_json(p, None) for p in sorted(folder.glob("*.json")))
        if isinstance(r, dict)
    ]
    return sorted(rows, key=lambda r: (str(r.get("queued_at", "")), int(r.get("seq", 0))))


def outbox_done(ws: Workspace, op: dict[str, Any]) -> None:
    path = ws.path("outbox", f"{op['idempotency_key']}.json")
    if path.exists():
        path.unlink()
