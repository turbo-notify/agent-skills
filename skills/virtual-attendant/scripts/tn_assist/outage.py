"""One message for the answers lost while the WhatsApp number was disconnected.

A notice about each lost answer would leave through the very number that is down, and expire with
it. So the conversations are written down here, and one summary waits in the outbox until the
number can send again. It never expires: sending it is also how the attendant learns that the
number is back. Meanwhile the platform itself tells the account by e-mail that the number is down.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from tn_assist.apply import (
    NotifyAdmins,
    NotifySelfChat,
    display_name,
    hand_over_undelivered,
    skip_reminder,
)
from tn_assist.config import load_config
from tn_assist.deliver import expand, outbox_add, outbox_pending
from tn_assist.i18n import Lang, t
from tn_assist.paths import ContactKey, Workspace
from tn_assist.state import ContactState, load_state
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import utc_iso

NUMBER_DOWN = "number_not_connected"
#: Names written out; the rest are counted.
SHOWN = 20
_FILE = "number-down.json"


def _read(ws: Workspace) -> dict[str, Any]:
    data = read_json(ws.path(_FILE), {})
    return data if isinstance(data, dict) else {}


def is_summary(op: dict[str, Any]) -> bool:
    return op.get("outage") is True


def lost_answer(ws: Workspace, op: dict[str, Any], now: datetime) -> None:
    """Hand the conversation to a person and leave the telling to the summary."""
    contact = str(op["contact"])
    hand_over_undelivered(ws, contact, op["idempotency_key"], NUMBER_DOWN, now)
    skip_reminder(ws, ContactKey.parse(contact), now)  # the summary says it, once
    data = _read(ws)
    since = str(data.get("since") or op.get("queued_at") or utc_iso(now))
    contacts = [c for c in data.get("contacts", []) if isinstance(c, str)]
    if contact not in contacts:
        contacts.append(contact)
    write_json_atomic(ws.path(_FILE), {"since": since, "contacts": contacts})
    text = summary_text(ws)
    if text is None or any(is_summary(pending) for pending in outbox_pending(ws)):
        return
    waiting = expand(ws, [NotifyAdmins(text), NotifySelfChat(text)], seed=f"number-back-{since}")
    outbox_add(ws, [{**row, "outage": True} for row in waiting], now=now)


def summary_text(ws: Workspace) -> str | None:
    """The summary as it is true now, or ``None`` when a person already took every conversation."""
    data = _read(ws)
    lang = _lang(ws)
    waiting = []
    for contact in data.get("contacts", []):
        key = ContactKey.parse(str(contact))
        if load_state(ws, key).state is ContactState.HANDOFF:
            waiting.append(f"- {display_name(ws, key)} ({key})")
    if not waiting:
        return None
    shown = waiting[:SHOWN]
    if len(waiting) > SHOWN:
        shown.append(t("number_back_more", lang, count=str(len(waiting) - SHOWN)))
    one = len(waiting) == 1
    return t(
        "number_back_one" if one else "number_back",
        lang,
        count=str(len(waiting)),
        list="\n".join(shown),
    )


def send_key(op: dict[str, Any]) -> str:
    """The summary is written again at each try, so its key follows the text: the platform must
    never answer a new text with the result of an older one."""
    digest = hashlib.sha256(str(op["text"]).encode()).hexdigest()[:12]
    return f"{op['idempotency_key']}-{digest}"


def told(ws: Workspace) -> None:
    """A summary left the outbox: once the last one did, the outage is over."""
    if not any(is_summary(pending) for pending in outbox_pending(ws)):
        ws.path(_FILE).unlink(missing_ok=True)


def _lang(ws: Workspace) -> Lang:
    return "en" if load_config(ws).get("lang") == "en" else "pt"
