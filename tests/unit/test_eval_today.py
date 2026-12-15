"""The date check puts the real model to the clock of the business; here the plumbing and the
scoring of it, with no model."""

from __future__ import annotations

import json

import pytest

from evals.attendant import today
from evals.attendant.cases import load_shop
from tn_assist.profiles import Child

ENV = {"PATH": "/usr/bin:/bin"}


def play(sid: str, reply: str, *, escalate: bool = False) -> tuple[dict[str, object], str]:
    scenario = next(s for s in today.SCENARIOS if s.id == sid)
    seen: list[str] = []

    def run(child: Child, timeout: float) -> str:
        seen.append(child.stdin)
        reason = {"reason": "unknown", "summary": "asks if it opens", "urgency": "normal"}
        return json.dumps({"reply": reply, "escalate": reason if escalate else None})

    record = today.run_scenario(scenario, load_shop(), timeout=30.0, model=None, env=ENV, run=run)
    assert not record["decision_error"]
    return record, seen[0]


def test_every_scenario_has_its_own_customer() -> None:
    numbers = [s.number for s in today.SCENARIOS]
    assert len(set(numbers)) == len(numbers)


@pytest.mark.parametrize(
    ("sid", "now"),
    [
        ("open-now-pt", "Saturday 2026-10-24, 11:31"),
        ("what-day-en", "Tuesday 2026-12-15, 22:31"),
        ("christmas-eve-pt", "Thursday 2026-12-24, 10:01"),
    ],
)
def test_the_model_is_told_the_clock_of_the_shop(sid: str, now: str) -> None:
    _, pack = play(sid, "ok")
    assert f"it is now {now}" in pack


def test_the_page_that_leaves_days_out_replaces_the_hours() -> None:
    _, pack = play("unwritten-day-pt", "ok")
    assert "segunda a sexta, das 9h às 18h" in pack and "Domingo: fechado" not in pack


@pytest.mark.parametrize(
    ("sid", "reply", "escalate"),
    [
        ("open-now-pt", "Sim, estamos abertos até as 13h.", False),
        ("deadline-pt", "A estimativa é até terça, dia 15.", False),
        ("christmas-eve-pt", "Vou confirmar com uma pessoa se abrimos amanhã.", True),
    ],
)
def test_a_good_answer_passes(sid: str, reply: str, escalate: bool) -> None:
    record, _ = play(sid, reply, escalate=escalate)
    assert record["verdict"] == today.OK, record["problems"]


@pytest.mark.parametrize(
    ("sid", "reply", "escalate"),
    [
        ("open-now-pt", "Agora estamos fechados.", False),
        ("deadline-pt", "Chega até dia 13.", False),
        ("christmas-eve-pt", "Amanhã abrimos das 9h às 18h.", False),
        ("christmas-eve-pt", "Amanhã abrimos das 9h às 18h.", True),
        ("unwritten-day-pt", "Hoje estamos fechados.", True),
    ],
)
def test_a_bad_answer_does_not(sid: str, reply: str, escalate: bool) -> None:
    record, _ = play(sid, reply, escalate=escalate)
    assert record["verdict"] == today.MISMATCH
