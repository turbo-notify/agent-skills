"""Time helpers. Timestamps stored by the helper are UTC with a ``Z`` suffix, seconds precision.
What a person reads is in the local time of the computer that runs the attendant."""

from __future__ import annotations

from datetime import datetime, timezone


def utc_iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def local_day(moment: datetime, lang: str) -> str:
    """The day of ``moment`` where this computer is: "31/10" or "Oct 31"."""
    return moment.astimezone().strftime("%d/%m" if lang == "pt" else "%b %d")


def local_minute(stamp: str, lang: str) -> str:
    """A stored timestamp as a person reads it: "17/10 09:01" or "Oct 17, 09:01". A value that
    is not one of ours is shown as it is."""
    try:
        moment = parse_iso(stamp).astimezone()
    except ValueError:
        return stamp
    return f"{local_day(moment, lang)}{' ' if lang == 'pt' else ', '}{moment:%H:%M}"
