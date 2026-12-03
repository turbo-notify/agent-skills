"""Writing the number's knowledge base from the configurator's side."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from tn_assist.paths import PathEscapeError, Workspace

Visibility = Literal["public", "internal"]
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*\.md$")
_DEFAULT_FILES = {
    "pt": {
        "tone.md": (
            "como falar com os clientes",
            "Fale de forma simpática, curta e clara. Use o idioma do cliente.\n",
        ),
        "handoff.md": (
            "quando chamar uma pessoa",
            "Quando não souber responder, ou quando o cliente pedir uma pessoa, diga que alguém "
            "da equipe vai continuar a conversa. Não invente preço, prazo ou promessa.\n",
        ),
    },
    "en": {
        "tone.md": (
            "how to talk to customers",
            "Be friendly, short and clear. Use the customer's language.\n",
        ),
        "handoff.md": (
            "when to call a person",
            "When you do not know the answer, or the customer asks for a person, say that "
            "someone on the team will continue the conversation. Do not invent a price, a "
            "deadline or a promise.\n",
        ),
    },
}


def is_knowledge_name(name: str) -> bool:
    return bool(_NAME.match(name)) and ".." not in name.split("/")


class InvalidKnowledgePath(ValueError):
    """The path is not a plain markdown file name inside the knowledge folder."""


def _index(ws: Workspace) -> Path:
    return ws.path("knowledge", "INDEX.md")


def write_knowledge(
    ws: Workspace, name: str, text: str, *, visibility: Visibility, description: str
) -> str:
    """Write ``name`` under the knowledge folder and list it in the index; returns the path."""
    if not _NAME.match(name) or ".." in name.split("/") or name.startswith("internal/"):
        raise InvalidKnowledgePath(name)
    relative = f"internal/{name}" if visibility == "internal" else name
    try:
        target = ws.path("knowledge", relative)
    except PathEscapeError as error:
        raise InvalidKnowledgePath(name) from error
    hidden = hidden_under(ws, name) if visibility == "public" else None
    if hidden is not None:  # newer text replaces what was hidden: that one is the team's now
        keep_for_the_team(ws, name.removesuffix(".md"), hidden)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    target.chmod(0o600)
    _write_listed(ws, relative, " ".join(description.split())[:120])
    return relative


def _listing(ws: Workspace) -> list[str]:
    index = _index(ws)
    return index.read_text(encoding="utf-8").splitlines() if index.exists() else []


def _write_listed(ws: Workspace, path: str, description: str | None) -> None:
    """List ``path`` with ``description``, or take it off the list when there is none."""
    lines = [ln for ln in _listing(ws) if not ln.startswith(f"- {path}:")]
    if description is not None:
        lines.append(f"- {path}: {description}")
    index = _index(ws)
    index.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    index.write_text("\n".join(lines) + "\n", encoding="utf-8")
    index.chmod(0o600)


def hidden_under(ws: Workspace, name: str) -> Path | None:
    """Text that was hidden from customers under this name, whatever the capitals."""
    folder = ws.path("knowledge", "internal", "_hidden", "x").parent
    return next((p for p in folder.glob("*.md") if p.name.casefold() == name.casefold()), None)


def keep_for_the_team(ws: Workspace, slug: str, source: Path, *, titled: bool = True) -> None:
    """Add what ``source`` says to the internal file of the subject, and remove ``source``.
    A knowledge file starts with its title; what a person typed does not."""
    said = source.read_text(encoding="utf-8").strip("\n").split("\n")
    if titled and said and said[0].startswith("# "):  # any other heading is part of the text
        said = said[1:]
    lines = "".join(f"{line}\n" for line in said if line.strip())
    team = ws.path("knowledge", "internal", f"{slug}.md")
    before = team.read_text(encoding="utf-8").rstrip("\n") if team.is_file() else f"# {slug}"
    team.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    team.write_text(f"{before}\n{lines}", encoding="utf-8")
    team.chmod(0o600)
    gone = source.relative_to(ws.path("knowledge", "x").parent).as_posix()
    source.unlink()
    _write_listed(ws, gone, None)
    if not any(ln.startswith(f"- internal/{slug}.md:") for ln in _listing(ws)):
        first = (lines.strip().splitlines() or [""])[0][:60]
        _write_listed(ws, f"internal/{slug}.md", f"{slug}: {first}")


#: The files a new workspace starts with: they say how to behave, nothing about the business.
DEFAULT_FILE_NAMES = frozenset(_DEFAULT_FILES["pt"]) | frozenset(_DEFAULT_FILES["en"])


def seed_defaults(ws: Workspace, lang: str = "pt") -> None:
    """Safe, generic files so a new workspace can answer before anything is taught."""
    for name, (description, text) in _DEFAULT_FILES["en" if lang == "en" else "pt"].items():
        if not ws.path("knowledge", name).exists():
            write_knowledge(ws, name, text, visibility="public", description=description)
