"""What day and time it is where the business is, as a customer turn is told it.

The zone is the one set with ``tn_assist time-zone``; without one, the zone of the computer, unless
that is plain UTC: a server says UTC wherever the business is, and a wrong hour is worse than none.
The days ahead are listed so that the model reads a date instead of working it out.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

#: Value of the setting for a business that does not want its attendant to use the date.
OFF = "off"
DAYS_AHEAD = 21
_SATURDAY = 5


def zone_of(name: str) -> Optional[ZoneInfo]:
    """The zone with this name ("America/Sao_Paulo"), or ``None`` when this computer has none."""
    try:
        return ZoneInfo(name)
    except (KeyError, OSError, ValueError):  # unknown, or a computer with no zone data
        return None


def business_now(config: Mapping[str, Any], now: datetime) -> Optional[datetime]:
    """``now`` on the clock of the business, or ``None`` when that clock is not known."""
    name = config.get("time_zone")
    if name == OFF:
        return None
    if isinstance(name, str) and name:
        zone = zone_of(name)
        return now.astimezone(zone) if zone else None
    local = now.astimezone()
    return None if local.tzname() == "UTC" else local


def days_ahead(local: datetime) -> str:
    """One entry per day from tomorrow on, the ones from Monday to Friday counted."""
    entries = []
    business_days = 0
    for offset in range(1, DAYS_AHEAD + 1):
        day = local.date() + timedelta(days=offset)
        entry = f"{day:%a} {day.isoformat()} (+{offset}"
        if day.weekday() < _SATURDAY:
            business_days += 1
            entry += f", business day {business_days}"
        entries.append(entry + ")")
    return "; ".join(entries)


UNKNOWN_RULE = (
    "- You do not know today's date, the day of the week or the time of day, and you cannot tell "
    "whether the business is open right now or on a holiday. Never say what day it is, never work "
    "out a delivery date, and never turn a date into a weekday or a weekday into a date. Give "
    "opening hours exactly as the knowledge writes them; for a holiday or a special day it does "
    'not cover, set "escalate".'
)


def today_rule(local: Optional[datetime]) -> str:
    """The rule about dates of a customer turn."""
    if local is None:
        return UNKNOWN_RULE
    return (
        f"- Where the business is, it is now {local:%A} {local.date().isoformat()}, {local:%H:%M}. "
        "You may say what day or time it is. Read dates from this list, never from memory: "
        f"{days_ahead(local)}. Write a date the way people write it in the customer's language.\n"
        "- A deadline: when the knowledge writes how long something takes, you may say the day it "
        "falls on, as an estimate, and say what it counts from. Count business days only when the "
        "knowledge says business days. Never say that an order was paid, sent or will arrive on "
        "time: you cannot see orders.\n"
        "- Open or closed: say that the business is open or closed, now or on another day, only "
        "when the knowledge writes the hours of that day of the week. Every day of the week the "
        "knowledge does not mention is unknown, not closed. If the day may be a holiday (national, "
        "regional or of the city) and the knowledge does not say what happens on it, the usual "
        "hours may not hold: do not say whether the business opens, say you are checking with a "
        'person, and set "escalate". The same goes for a special day the knowledge does not cover.'
    )
