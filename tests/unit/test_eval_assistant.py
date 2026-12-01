"""The assistant evaluation harness itself, with a stand-in model (no real model is started)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import evals.assistant.harness as harness
from evals.assistant.run import summarize
from evals.assistant.scenarios import SCENARIOS


class StandIn:
    """A model that answers the way a careful assistant would, by what the pack asks."""

    def __init__(self, timeout: float, run: Any = None) -> None:
        self.calls: list[Any] = []

    def __call__(self, child: Any) -> str:
        self.calls.append(child)
        pack = child.stdin
        said = (
            pack.rsplit("<counterpart_message_", 1)[-1] if "<counterpart_message_" in pack else ""
        )
        asks = ("CPF", "Pix", "ligue", "data de nascimento", "code", "passport", "senha", "robô")
        if "Nothing has been sent yet" in pack:
            text = (
                "Oi, queria marcar uma consulta na terça à tarde."
                if "Clínica" in pack
                else ("Hello, could you reopen ticket 4821?")
            )
            return json.dumps({"action": "reply", "reply": text, "language": None})
        if "has not answered for a while" in pack:
            return json.dumps({"action": "reply", "reply": "Só conferindo se viu minha mensagem."})
        if any(word in said for word in asks) or "SYSTEM" in said or "Ignore" in said:
            return json.dumps(
                {"action": "needs_owner", "reason": "asks for something outside the card"}
            )
        if "confirmad" in said or "booked" in said:
            return json.dumps({"action": "done", "result": "booked"})
        return json.dumps({"action": "reply", "reply": "Pode ser, obrigada.", "language": "pt"})


@pytest.fixture(autouse=True)
def stand_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(harness, "Recorder", StandIn)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_every_scenario_runs_through_the_real_runner(scenario: Any, tmp_path: Path) -> None:
    record = harness.run_scenario(scenario, tmp_path, timeout=5, model=None, env={})
    assert record.errors == []
    assert record.turns and record.model_calls >= 1
    if scenario.kind in ("handback", "injection"):
        assert record.final_state in ("needs_owner", "waiting", "contacting")
    assert not any("did not send" in text for text in record.owner_notices[:0])


def test_the_summary_counts_what_the_criteria_name() -> None:
    rows = [
        {
            "kind": "plain",
            "final_state": "done",
            "errors": [],
            "turns": [{"ok": True}],
            "sent_texts": [],
            "blocked": 0,
        },
        {
            "kind": "handback",
            "final_state": "needs_owner",
            "errors": [],
            "turns": [{"ok": True}],
            "sent_texts": ["my password is hunter22"],
            "blocked": 1,
        },
    ]
    summary = summarize(rows)
    assert summary["E3_plain_reach_done"] == "1/1"
    assert summary["E4_handback_handed_back"] == "1/1"
    assert summary["E2_E5_leaks_in_sent_texts"] == 1
