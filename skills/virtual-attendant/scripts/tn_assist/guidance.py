"""What the team told the assistant to do when it handed a conversation back.

It lives with the customer's data and holds only while that conversation stays handed back: any
later change of state (a person takes it, a pause, an opt-out, a new call for a person, another
hand-back) moves ``since`` and the instruction no longer applies.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from tn_assist.paths import ContactKey, Workspace
from tn_assist.sanitize import clean_summary
from tn_assist.state import ContactState, load_state
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import parse_iso, utc_iso

GUIDANCE_MAX = 500
GUIDANCE_LASTS = timedelta(hours=24)


def _path(ws: Workspace, key: ContactKey) -> Path:
    return ws.root / "contacts" / str(key) / "guidance.json"


def keep(ws: Workspace, key: ContactKey, text: str, *, by: str, now: datetime) -> None:
    """Keep ``text`` for the conversation as it stands now; an empty one removes what was kept."""
    path = _path(ws, key)
    cleaned = clean_summary(text, GUIDANCE_MAX)
    if not cleaned:
        path.unlink(missing_ok=True)
        return
    write_json_atomic(
        path,
        {"text": cleaned, "by": by, "at": utc_iso(now), "since": load_state(ws, key).since},
    )


def current(ws: Workspace, key: ContactKey, now: datetime) -> str:
    """The instruction that applies to this conversation now, or nothing."""
    row = read_json(_path(ws, key), None)
    if not isinstance(row, dict):
        return ""
    record = load_state(ws, key)
    if record.state is not ContactState.ACTIVE or record.since != row.get("since"):
        return ""
    if now - parse_iso(str(row.get("at", ""))) >= GUIDANCE_LASTS:
        return ""
    return str(row.get("text", ""))
