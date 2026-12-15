"""One message for the answers lost while the WhatsApp number was disconnected.

A notice about each lost answer would leave through the very number that is down, and expire with
it. So the conversations are written down here, and one summary waits in the outbox until the
number can send again. It never expires: sending it is also how the attendant learns that the
number is back. Meanwhile the platform itself tells the account by e-mail that the number is down.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any

from tn_assist.apply import (
    NotifyAdmins,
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


def _contacts(ws: Workspace) -> list[str]:
    data = read_json(ws.path(_FILE), {})
    return [str(c) for c in data.get("contacts", [])] if isinstance(data, dict) else []


def is_summary(op: dict[str, Any]) -> bool:
    return op.get("outage") is True


def lost_answer(ws: Workspace, op: dict[str, Any], now: datetime) -> None:
    """Hand the conversation to a person and leave the telling to the summary.

    What waits in the outbox is one row for the number's own chat, with no name in it: the text is
    written and the administrators are read when it leaves, days later perhaps, so a customer who
    was erased is not named and a number that is no longer an administrator's gets nothing.
    """
    contact = str(op["contact"])
    hand_over_undelivered(ws, contact, op["idempotency_key"], NUMBER_DOWN, now)
    skip_reminder(ws, ContactKey.parse(contact), now)  # the summary says it, once
    contacts = _contacts(ws)
    if contact not in contacts:
        write_json_atomic(ws.path(_FILE), {"contacts": [*contacts, contact]})
    if any(is_summary(pending) for pending in outbox_pending(ws)):
        return
    marker = {
        "op": "send",
        "to": str(load_config(ws).get("connected_number", "")),
        "text": "number-back",
        "idempotency_key": f"number-back-{op['idempotency_key']}"[:120],
        "outage": True,
    }
    outbox_add(ws, [marker], now=now)


def forget(root: Path, key: ContactKey) -> None:
    """Take one customer out of the list (the live one, or a copy a migration made)."""
    path = root / _FILE
    data = read_json(path, None)
    if isinstance(data, dict) and str(key) in data.get("contacts", []):
        write_json_atomic(path, {"contacts": [c for c in data["contacts"] if c != str(key)]})


def summary_text(ws: Workspace) -> str | None:
    """The summary as it is true now, or ``None`` when a person already took every conversation."""
    lang = _lang(ws)
    waiting = []
    for contact in _contacts(ws):
        key = ContactKey.parse(contact)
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


def told(ws: Workspace, text: str, now: datetime) -> None:
    """The number's own chat got the summary, so the number is back: tell whoever is an
    administrator now, and close the outage."""
    own = str(load_config(ws).get("connected_number", ""))
    copies = expand(ws, [NotifyAdmins(text)], seed=f"number-back-{utc_iso(now)}")
    outbox_add(ws, [row for row in copies if row["to"] != own], now=now)
    over(ws)


def over(ws: Workspace) -> None:
    ws.path(_FILE).unlink(missing_ok=True)


def _lang(ws: Workspace) -> Lang:
    return "en" if load_config(ws).get("lang") == "en" else "pt"
