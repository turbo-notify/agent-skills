"""How much of the current cycle the number can still use, as last read from the platform.

Facts only: what was used, the ceiling and when it starts again. The runner writes the figures; a
figure that is missing, malformed or older than a day is not shown.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from tn_assist.config import load_config
from tn_assist.i18n import Lang, t
from tn_assist.paths import Workspace
from tn_assist.store import read_json
from tn_assist.timeutil import local_day, parse_iso

FRESH = timedelta(days=1)


def _day(raw: object, lang: Lang) -> str:
    if not isinstance(raw, str):
        return ""
    try:
        when = parse_iso(raw)
    except ValueError:
        return ""
    return local_day(when, lang)


def has_figures(answer: object) -> bool:
    """Whether a quota answer carries the two whole numbers the status answer shows."""
    if not isinstance(answer, dict):
        return False
    return all(type(answer.get(name)) is int for name in ("used", "quota"))


def room_lines(ws: Workspace, now: datetime) -> list[str]:
    lang: Lang = "en" if load_config(ws).get("lang") == "en" else "pt"
    saved = read_json(ws.path("room.json"), {})
    if not isinstance(saved, dict) or not isinstance(saved.get("room"), dict):
        return []
    try:
        if now - parse_iso(str(saved.get("at"))) > FRESH:
            return []
    except ValueError:
        return []
    lines = []
    for kind in ("contacts", "messages"):
        figures = saved["room"].get(kind)
        if not has_figures(figures):
            continue
        used, ceiling = figures["used"], figures["quota"]
        line = t(f"room_{kind}", lang, used=str(used), limit=str(ceiling))
        day = _day(figures.get("resets_at"), lang)
        lines.append(f"{line} {t('room_resets', lang, day=day)}" if day else line)
    return lines
