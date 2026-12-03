"""The command the console proposed and a plain yes runs (spec "resolves", D5).

Code runs it, from the exact words the person was shown. The model only ever proposes: a yes is
read by this module from the person's own message, and anything else forgets the proposal.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta
from typing import Any

from tn_assist.commands import Command, parse_command
from tn_assist.paths import Workspace
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import parse_iso, utc_iso

PROPOSAL_LASTS = timedelta(minutes=10)
#: What the console model may propose for a yes: giving one conversation back or taking it. Sending
#: and saving are offered for a yes only by code, under the words they would send or save. Anything
#: that erases, reaches everyone, changes who may command or how the attendant behaves is typed.
MODEL_MAY_PROPOSE = frozenset({"resume", "takeover"})
_YES_MARKS = ("\U0001f44d", "\u2705")
_YES = frozenset(
    {
        "sim", "s", "pode", "pode sim", "sim pode", "pode ser", "pode mandar", "manda", "mande",
        "envia", "envie", "faz", "faca", "faca isso", "isso mesmo", "confirmo", "confirmado",
        "e deve", "deve", "claro", "sim por favor",
        "yes", "y", "yes please", "do it", "go", "go ahead", "send it", "sure", "please do",
    }
)  # fmt: skip


def _plain(text: str) -> str:
    base = unicodedata.normalize("NFKD", text.lower())
    kept = "".join(ch for ch in base if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z]+", kept))


def _only_words(text: str) -> bool:
    """Latin letters and sentence punctuation: a digit, a symbol or another script changes what
    was said ("sim 2", "pode" with a thumbs down), so it is not a plain yes."""
    return all(
        ch.isspace()
        or ch in ".,!"
        or unicodedata.category(ch) == "Mn"
        or (ch.isalpha() and "LATIN" in unicodedata.name(ch, ""))
        for ch in text
    )


def is_yes(text: str) -> bool:
    stripped = text.strip()
    if stripped in _YES_MARKS:
        return True
    for mark in _YES_MARKS:
        stripped = stripped.replace(mark, " ")
    return _only_words(stripped) and _plain(stripped) in _YES


def _load(ws: Workspace) -> dict[str, Any]:
    data = read_json(ws.path("console-proposals.json"), {})
    return data if isinstance(data, dict) else {}


def _save(ws: Workspace, data: dict[str, Any]) -> None:
    write_json_atomic(ws.path("console-proposals.json"), data)


def model_may_propose(command: Command) -> bool:
    return command.name in MODEL_MAY_PROPOSE


def propose(ws: Workspace, actor: str, command: str, token: str) -> None:
    """Keep ``command`` for a yes from ``actor``, once the question named ``token`` has left."""
    data = _load(ws)
    data[actor] = {"command": command, "token": token, "asked": None}
    _save(ws, data)


def forget(ws: Workspace, actor: str) -> None:
    """A newer answer or command stands below the question: a yes no longer means it."""
    data = _load(ws)
    if data.pop(actor, None) is not None:
        _save(ws, data)


def arm(ws: Workspace, op: dict[str, Any], now: datetime) -> None:
    """The message that asks has been delivered: from now on a yes can answer it."""
    token = op.get("arms")
    if not token:
        return
    data = _load(ws)
    for kept in data.values():
        if isinstance(kept, dict) and kept.get("token") == token and not kept.get("asked"):
            kept["asked"] = utc_iso(now)
            _save(ws, data)


def accepted(ws: Workspace, actor: str, text: str, said_at: str) -> Command | None:
    """The proposed command, when ``text`` is a yes written after its question arrived.

    A message written before the question arrived is not about it and leaves the proposal; any
    message written after it settles the proposal.
    """
    data = _load(ws)
    kept = data.get(actor)
    if not isinstance(kept, dict) or not kept.get("asked") or not said_at:
        return None
    asked, said = parse_iso(str(kept["asked"])), parse_iso(said_at)
    if said <= asked:
        return None
    data.pop(actor)
    _save(ws, data)
    if not is_yes(text) or said - asked > PROPOSAL_LASTS:
        return None
    return parse_command(str(kept.get("command", "")))
