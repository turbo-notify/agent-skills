"""What the console model proposed to keep, until an administrator saves it (spec 2026-12-03).

The model never writes the knowledge base. It proposes a short line, the helper checks it and shows
exactly what would be saved, where and for whom, and the line is written only when an administrator
sends the command. Saving appends a dated line, so nothing already written is lost.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from tn_assist.apply import Remember
from tn_assist.egress import check_knowledge
from tn_assist.i18n import Lang, t
from tn_assist.knowledge import Visibility, hidden_under, is_knowledge_name, write_knowledge
from tn_assist.paths import Workspace
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import parse_iso, utc_iso

PROPOSAL_TTL = timedelta(days=7)
_PUBLIC_WORDS = {"publico", "public"}
_INTERNAL_WORDS = {"interno", "internal"}
_INDEX_LINE = re.compile(r"^-\s+([\w./-]+\.md):\s*(.*)$")
_DATED = re.compile(r"^- \(\d{4}-\d{2}-\d{2}\) (.*)$")


@dataclass(frozen=True)
class Proposal:
    number: int
    topic: str
    text: str
    visibility: Visibility
    at: str
    seed: str
    saved: str = ""  # the file it was written to, once it was


def _fold(word: str) -> str:
    base = unicodedata.normalize("NFKD", word.lower())
    return "".join(ch for ch in base if not unicodedata.combining(ch))


def _slug(topic: str, lang: Lang) -> str:
    plain = _fold(topic).removeprefix("internal/").removesuffix(".md")
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].strip("-")
    # "index" would be the index itself on a disk that does not tell the cases apart
    return slug if slug and slug != "index" else ("notas" if lang == "pt" else "notes")


def _listed(ws: Workspace) -> dict[str, str]:
    index = ws.path("knowledge", "INDEX.md")
    if not index.is_file():
        return {}
    found = (_INDEX_LINE.match(line) for line in index.read_text(encoding="utf-8").splitlines())
    return {m.group(1): m.group(2) for m in found if m}


def _target(ws: Workspace, topic: str, visibility: Visibility, lang: Lang) -> tuple[str, str]:
    """The file name (without ``internal/``) a line about ``topic`` goes to, and its description."""
    prefix = "internal/" if visibility == "internal" else ""
    slug = _slug(topic, lang)
    listed = _listed(ws)
    for path, description in listed.items():
        if path.startswith("internal/") != bool(prefix):
            continue
        name = path.removeprefix("internal/")
        if "/" not in name and is_knowledge_name(name) and _slug(name, lang) == slug:
            return name, description
    suffix = "notas" if lang == "pt" else "notes"
    stem, tried = slug, 0
    # a file nobody listed is not part of what the assistant knows: appending would publish it
    while (
        prefix + f"{stem}.md" not in listed and ws.path("knowledge", f"{prefix}{stem}.md").exists()
    ):
        tried += 1
        stem = f"{slug}-{suffix}" if tried == 1 else f"{slug}-{suffix}-{tried}"
    name = f"{stem}.md"
    # the index is public text: a new file is described by its name, which the person was shown,
    # never by the words of the model
    return name, listed.get(prefix + name, stem.replace("-", " "))


def _load(ws: Workspace) -> tuple[int, list[Proposal]]:
    data: Any = read_json(ws.path("pending-notes.json"), {})
    data = data if isinstance(data, dict) else {}
    items = []
    for raw in data.get("items", []):
        try:
            items.append(Proposal(**raw))
        except TypeError:
            continue
    return int(data.get("next", 1)), items


def _store(ws: Workspace, next_number: int, items: list[Proposal], now: datetime) -> None:
    fresh = [p for p in items if now - parse_iso(p.at) < PROPOSAL_TTL]
    write_json_atomic(
        ws.path("pending-notes.json"),
        {"next": next_number, "items": [vars(p) for p in fresh]},
    )


def waiting_notes(ws: Workspace, now: datetime) -> list[Proposal]:
    """Proposals still waiting for an administrator."""
    return [p for p in _load(ws)[1] if not p.saved and now - parse_iso(p.at) < PROPOSAL_TTL]


def proposed_note(ws: Workspace, seed: str, now: datetime) -> int | None:
    """The number of the first line this turn proposed, when it was not refused."""
    return next((p.number for p in waiting_notes(ws, now) if p.seed == f"{seed}-note0"), None)


def _refusal(ws: Workspace, text: str, visibility: Visibility, lang: Lang) -> str:
    verdict = check_knowledge(ws, text, public=visibility == "public")
    return ", ".join(t(f"egress_{reason}", lang) for reason in verdict.reasons)


def _audience(visibility: Visibility, lang: Lang) -> str:
    return t("audience_public" if visibility == "public" else "audience_internal", lang)


def _path_of(name: str, visibility: Visibility) -> str:
    return f"internal/{name}" if visibility == "internal" else name


def keep_notes(
    ws: Workspace, notes: tuple[Remember, ...], seed: str, now: datetime, lang: Lang
) -> list[str]:
    """One text per proposal for the administrator: what would be saved and how, or why not."""
    next_number, items = _load(ws)
    shown = []
    for index, note in enumerate(notes):
        visibility: Visibility = "public" if note.visibility == "public" else "internal"
        why = _refusal(ws, f"{note.topic}\n{note.text}", visibility, lang)
        if why:
            shown.append(t("keep_refused", lang, why=why))
            continue
        own = f"{seed}-note{index}"  # a retried turn proposes once
        kept = next((p for p in items if p.seed == own), None)
        if kept is None:
            kept = Proposal(next_number, note.topic, note.text, visibility, utc_iso(now), own)
            items.append(kept)
            next_number += 1
        name, _ = _target(ws, kept.topic, kept.visibility, lang)
        other = "interno" if kept.visibility == "public" else "publico"
        if lang == "en":
            other = "internal" if kept.visibility == "public" else "public"
        shown.append(
            t(
                "keep_proposal",
                lang,
                n=str(kept.number),
                text=kept.text,
                file=_path_of(name, kept.visibility),
                audience=_audience(kept.visibility, lang),
                other=other,
            )
        )
    _store(ws, next_number, items, now)
    return shown


def _list_waiting(ws: Workspace, now: datetime, lang: Lang) -> str:
    waiting = waiting_notes(ws, now)
    if not waiting:
        return t("keep_none", lang)
    lines = [
        t(
            "keep_list_item",
            lang,
            n=str(p.number),
            file=_path_of(_target(ws, p.topic, p.visibility, lang)[0], p.visibility),
            text=p.text,
        )
        for p in waiting
    ]
    return "\n".join([*lines, t("keep_usage", lang)])


def save_note(ws: Workspace, args: tuple[str, ...], now: datetime, lang: Lang) -> str:
    """``/gravar [n [publico|interno]]``: the answer for the administrator."""
    if not args:
        return _list_waiting(ws, now, lang)
    wanted = args[0].lstrip("#")
    audience = _fold(args[1]) if len(args) > 1 else ""
    known = {""} | _PUBLIC_WORDS | _INTERNAL_WORDS
    if not wanted.isdecimal() or len(wanted) > 9 or len(args) > 2 or audience not in known:
        return t("keep_usage", lang)
    next_number, items = _load(ws)
    position = next(
        (
            i
            for i, p in enumerate(items)
            if p.number == int(wanted) and now - parse_iso(p.at) < PROPOSAL_TTL
        ),
        None,
    )
    if position is None:
        return t("keep_unknown", lang, n=wanted)
    proposal = items[position]
    if proposal.saved:
        return t("keep_already", lang, file=proposal.saved)
    visibility = proposal.visibility
    if audience:
        visibility = "public" if audience in _PUBLIC_WORDS else "internal"
    why = _refusal(ws, f"{proposal.topic}\n{proposal.text}", visibility, lang)
    if why:
        return t("keep_refused", lang, why=why)
    name, description = _target(ws, proposal.topic, visibility, lang)
    path = _path_of(name, visibility)
    target = ws.path("knowledge", path)
    before = target.read_text(encoding="utf-8").rstrip("\n") if target.is_file() else ""
    line = f"- ({now.astimezone().date().isoformat()}) {proposal.text}"
    # only the latest dated line counts: going back to an earlier value is a new correction
    dated = [m.group(1) for old in before.splitlines() if (m := _DATED.match(old))]
    already = bool(dated) and dated[-1] == proposal.text
    retired = not already and visibility == "public" and hidden_under(ws, name) is not None
    if not already:
        write_knowledge(
            ws,
            name,
            f"{before}\n{line}\n" if before else f"{line}\n",
            visibility=visibility,
            description=description,
        )
    items[position] = Proposal(**{**vars(proposal), "saved": path, "visibility": visibility})
    _store(ws, next_number, items, now)
    if already:
        return t("keep_already", lang, file=path)
    answer = t("keep_saved", lang, file=path, audience=_audience(visibility, lang), line=line)
    if retired:
        answer += " " + t("teach_old_hidden", lang, path=f"internal/{name}")
    return answer
