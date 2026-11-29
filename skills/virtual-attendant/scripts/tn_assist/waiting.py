"""Which conversations are stopped, and why, in words a person understands.

The queue the console shows, the answer to "resume all" and the console pack read the same list.
"""

from __future__ import annotations

from dataclasses import dataclass

from tn_assist.admins import Registry
from tn_assist.apply import open_escalations
from tn_assist.config import load_config
from tn_assist.i18n import Lang, t
from tn_assist.memory import Card, Line, read_lines
from tn_assist.paths import ContactKey, InvalidContactKey, Workspace
from tn_assist.sanitize import clean_fact_value
from tn_assist.state import ContactState, load_state

_PAUSE_WORDS = {
    "takeover": "why_takeover",
    "paused_by_admin": "why_paused_by_admin",
    "repeated_messages": "reason_repeated_messages",
    "rate_cap": "reason_rate_cap",
}


def contact_keys(ws: Workspace) -> list[ContactKey]:
    root = ws.root / "contacts"
    keys = []
    if root.is_dir():
        for directory in sorted(root.iterdir()):
            try:
                keys.append(ContactKey.parse(directory.name))
            except InvalidContactKey:
                continue
    return keys


def display_name(ws: Workspace, key: ContactKey) -> str:
    fact = Card.load(ws, key).get("name")
    return fact.value if fact else str(key)


def team_numbers(ws: Workspace) -> frozenset[str]:
    """The administrators and the connected number: never a customer, whatever is on file."""
    connected = str(load_config(ws).get("connected_number") or "")
    return Registry.load(ws).numbers() | {connected}


def messages(ws: Workspace, key: ContactKey) -> list[Line]:
    """The messages of a conversation, oldest first."""
    lines = [line for line in read_lines(ws, key) if line.kind == "message"]
    return sorted(lines, key=lambda line: line.at)


def unanswered(ws: Workspace, key: ContactKey) -> int:
    """Customer messages written after the last answer anyone gave."""
    count = 0
    for line in reversed(messages(ws, key)):
        if line.role != "contact":
            break
        count += 1
    return count


@dataclass(frozen=True)
class Waiting:
    n: int
    contact: str
    state: ContactState
    code: str
    detail: str = ""
    summary: str = ""


def queue_entries(ws: Workspace) -> list[Waiting]:
    """Open hand-offs first, oldest first, then the other stopped conversations."""
    escalations = {row["contact"]: row for row in open_escalations(ws)}
    paused = []
    for key in contact_keys(ws):
        record = load_state(ws, key)
        if str(key) not in escalations and record.state in (
            ContactState.PAUSED,
            ContactState.HANDOFF,
        ):
            paused.append((record.since or "", str(key)))
    team = team_numbers(ws)
    contacts = list(escalations) + [contact for _, contact in sorted(paused)]
    contacts = [contact for contact in contacts if contact not in team]
    entries = []
    for n, contact in enumerate(contacts, start=1):
        record = load_state(ws, ContactKey.parse(contact))
        row = escalations.get(contact, {})
        entries.append(
            Waiting(
                n=n,
                contact=contact,
                state=record.state,
                code=record.reason or record.state.value,
                detail=str(row.get("reason") or ""),
                summary=str(row.get("summary") or ""),
            )
        )
    return entries


def why(entry: Waiting, lang: Lang) -> str:
    """Why the assistant is silent. The state wins over an older hand-off: a person who took a
    conversation over is no longer being waited for."""
    if entry.state is ContactState.DO_NOT_CONTACT:
        return t("why_opted_out", lang)
    if entry.state is ContactState.PAUSED:
        return t(_PAUSE_WORDS.get(entry.code, "why_paused"), lang)
    return clean_fact_value(entry.detail, 160) or t("why_handoff", lang)


def recent_contacts(ws: Workspace, skip: frozenset[str]) -> list[ContactKey]:
    """Other customers with a conversation, the latest first."""
    out = skip | team_numbers(ws)
    latest = []
    for key in contact_keys(ws):
        if str(key) in out:
            continue
        lines = messages(ws, key)
        if lines:
            latest.append((lines[-1].at, key))
    return [key for _, key in sorted(latest, reverse=True)]
