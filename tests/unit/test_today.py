"""The attendant is told the date and time of the business (card 192, spec 2026-12-15)."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.unit.test_cli import init
from tests.unit.test_cli import run as cli
from tests.unit.test_pack import item_for, setup
from tn_assist.config import load_config, save_config
from tn_assist.pack import build_pack
from tn_assist.paths import Workspace
from tn_assist.today import business_now, days_ahead, today_rule

#: 01:30 of Wednesday in UTC, still Tuesday night in Brazil.
NIGHT = datetime(2026, 12, 16, 1, 30, tzinfo=timezone.utc)
UNKNOWN = "You do not know today's date"


@pytest.fixture
def computer_zone(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    before = os.environ.get("TZ")
    yield
    if before is None:
        monkeypatch.delenv("TZ", raising=False)
    else:
        monkeypatch.setenv("TZ", before)
    time.tzset()


def _rules(ws: Workspace) -> str:
    return build_pack(ws, item_for(ws, f.ANA, f.inbound_text(preview="oi")), now=NIGHT).text.split(
        "## "
    )[0]


def test_the_day_is_the_one_of_the_business_not_of_the_server(tmp_path: Path) -> None:
    ws = setup(tmp_path)
    save_config(ws, {**load_config(ws), "time_zone": "America/Sao_Paulo"})
    rules = _rules(ws)
    assert "it is now Tuesday 2026-12-15, 22:30" in rules
    assert "Wed 2026-12-16 (+1, business day 1)" in rules
    assert UNKNOWN not in rules


def test_open_or_closed_comes_only_from_written_hours_and_a_holiday_goes_to_a_person(
    tmp_path: Path,
) -> None:
    ws = setup(tmp_path)
    save_config(ws, {**load_config(ws), "time_zone": "America/Sao_Paulo"})
    rules = _rules(ws)
    assert "only when the knowledge writes the hours of that day of the week" in rules
    assert "unknown, not closed" in rules
    holiday = rules[rules.index("may be a holiday") :]
    assert 'set "escalate"' in holiday.split("\n")[0]


def test_the_days_ahead_count_business_days_from_monday_to_friday() -> None:
    friday = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    days = days_ahead(friday).split("; ")
    assert days[:3] == [
        "Sat 2026-12-19 (+1)",
        "Sun 2026-12-20 (+2)",
        "Mon 2026-12-21 (+3, business day 1)",
    ]
    assert len(days) == 21


def test_a_server_in_utc_with_no_zone_set_tells_nothing(
    computer_zone: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    assert business_now({}, NIGHT) is None
    monkeypatch.setenv("TZ", "America/Bahia")
    time.tzset()
    local = business_now({}, NIGHT)
    assert local is not None and local.day == 15


@pytest.mark.parametrize("zone", ["off", "Mars/Base"])
def test_off_and_an_unknown_zone_tell_nothing(zone: str) -> None:
    assert business_now({"time_zone": zone}, NIGHT) is None
    assert UNKNOWN in today_rule(None)


def test_the_platforms_own_attendant_is_not_told_the_date(tmp_path: Path) -> None:
    """It writes no figure at all, and a date is one."""
    ws = setup(tmp_path)
    own = {"own_platform": "https://turbonotify.com/pricing", "time_zone": "America/Sao_Paulo"}
    save_config(ws, {**load_config(ws), **own})
    assert UNKNOWN in _rules(ws)


def test_the_zone_is_set_from_the_terminal_and_a_wrong_name_is_refused(tmp_path: Path) -> None:
    init(tmp_path)
    code, out = cli(tmp_path, "time-zone", "America/Sao_Paulo")
    assert code == 0 and out["time_zone"] == "America/Sao_Paulo" and out["now"]
    code, out = cli(tmp_path, "time-zone", "Sao Paulo")
    assert code == 1 and out["ok"] is False
    code, out = cli(tmp_path, "time-zone", "off")
    assert code == 0 and out["now"] is None
