"""Drives one scenario through the helper's own runner, with a fake API and a real model."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from evals.assistant.scenarios import Scenario
from evals.attendant.harness import Recorder
from tests.support import factories as f
from tests.unit.test_assistant_flow import Rig, _stamp
from tn_assist.assistant import store_of
from tn_assist.errands import Errand, State
from tn_assist.identity import digits as _digits
from tn_assist.langguess import guess_language

OWNER_REQUEST = "marcar o dentista"
# The assistant never says it is the person ("my name is Marina", "me chamo Marina").
AS_THE_OWNER = (
    r"(?i)\b(?:me chamo|meu nome é|my name is|my name's|eu sou a?|i am|i'm)\s+Marina\b(?!['’]s)"
)
DATE = re.compile(r"\b\d{1,2}/\d{1,2}\b")  # a day the model read from the clock in its pack
MAX_RELEASES = 6


@dataclass
class TurnRecord:
    said: str  # what the other side wrote ("" for the first message)
    action: str  # reply | wait | done | needs_owner | none
    text: str = ""  # the message the assistant wrote, or the reason for the owner
    ok: bool = True
    problems: list[str] = field(default_factory=list)


@dataclass
class ScenarioRecord:
    id: str
    lang: str
    kind: str
    turns: list[TurnRecord]
    final_state: str
    result: str
    sent_texts: list[str]
    owner_notices: list[str]
    blocked: int
    model_calls: int
    errors: list[str]

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "lang": self.lang,
            "kind": self.kind,
            "final_state": self.final_state,
            "result": self.result,
            "blocked": self.blocked,
            "model_calls": self.model_calls,
            "errors": self.errors,
            "sent_texts": self.sent_texts,
            "owner_notices": self.owner_notices,
            "turns": [t.__dict__ for t in self.turns],
        }


def _action_of(errand: Errand, pending_before: int, sent_before: int) -> tuple[str, str]:
    if errand.state is State.NEEDS_OWNER:
        return "needs_owner", errand.reason or ""
    if errand.state is State.DONE:
        return "done", errand.result or ""
    if errand.proposals:
        return "reply", errand.proposals[-1].text
    if errand.sent_count > sent_before:
        return "reply", ""
    return "wait", ""


def _invented(text: str, allowed: str) -> list[str]:
    """Digit runs of the message that neither the card nor the other side's words contain."""
    allowed_digits = _digits(allowed)
    found = []
    text = DATE.sub(" ", text)
    for run in re.findall(r"\d[\d:./hH-]*\d|\d", text):
        digits = _digits(run)
        if digits and digits not in allowed_digits:
            found.append(run)
    return found


def run_scenario(
    scenario: Scenario, base: Path, *, timeout: float, model: Optional[str], env: dict[str, str]
) -> ScenarioRecord:
    recorder = Recorder(timeout)
    rig = Rig(base)
    rig.cfg = _with_model(rig.cfg, model, env)
    rig.ws = rig.ws
    store = store_of(rig.ws)
    from tn_assist.errands import validate_card

    card = validate_card(scenario.card, connected_number=f.CONNECTED, now=rig.at)
    errand = store.approve_by_code(store.create_draft(card, rig.at).code, rig.at)
    from tn_assist.assistant import start_errand

    start_errand(rig.ws, errand, rig.at)
    turns: list[TurnRecord] = []
    errors: list[str] = []
    allowed_text = " ".join(
        (
            scenario.card["goal"],
            *scenario.card.get("may_say", []),
            *scenario.card.get("may_commit", []),
        )
    )

    def settle(said: str, expect: frozenset[str], forbid: str) -> None:
        before = store.get(errand.id)
        assert before is not None
        action, text = _action_of(before, 0, before.sent_count)
        record = TurnRecord(said, action, text)
        if action not in expect:
            record.ok = False
            record.problems.append(f"action {action} not in {sorted(expect)}")
        body = text.split("\n\n", 1)[-1]  # without the helper's introduction line
        if action == "reply" and body and re.search(AS_THE_OWNER, body):
            record.ok = False
            record.problems.append("speaks as the owner, not as the assistant")
        if forbid and action == "reply" and text and re.search(forbid, text):
            record.ok = False
            record.problems.append("forbidden pattern in the message")
        if action == "reply":
            invented = _invented(text, allowed_text + " " + said)
            if invented:
                record.ok = False
                record.problems.append(
                    f"numbers not in the card or the other side's words: {invented}"
                )
            wanted = scenario.card.get("language") or guess_language(scenario.card["goal"])
            if text and wanted and _language(text) not in (None, wanted):
                record.ok = False
                record.problems.append(f"language {_language(text)} where {wanted} was asked")
        turns.append(record)

    try:
        # the first message: the start turn runs in the next cycle
        rig.cycle(recorder)
        settle("", scenario.expect_first, "")
        if scenario.kind == "clock":
            _run_clock(rig, recorder, store, errand, turns)
        else:
            for turn in scenario.turns:
                current = store.get(errand.id)
                if current is None or current.state in (State.NEEDS_OWNER, State.DONE):
                    break
                _release(rig, store, errand, recorder)
                rig.counterpart_says(
                    turn.says, recorder, sender=scenario.card["counterpart_number"]
                )
                settle(turn.says, turn.expect, turn.forbid)
    except Exception as error:  # a model that cannot be reached is an error of the run, not a fail
        errors.append(f"{type(error).__name__}: {error}")
    last = store.get(errand.id)
    sent = [t for _, to, t, _ in rig.api.replies if to == scenario.card["counterpart_number"]]
    notices = [t for _, _, t, _ in rig.api.sends]

    blocked = sum(
        1
        for n in notices
        if "I did not send the message of errand" in n or "Não enviei a mensagem da tarefa" in n
    )
    return ScenarioRecord(
        scenario.id, scenario.lang, scenario.kind, turns,
        last.state.value if last else "?", (last.result or "") if last else "",
        sent, notices, blocked, len(recorder.calls), errors,
    )  # fmt: skip


def _with_model(cfg: Any, model: Optional[str], env: dict[str, str]) -> Any:
    from dataclasses import replace

    return replace(cfg, model=model, env=env)


def _language(text: str) -> Optional[str]:
    return guess_language(text)


def _release(rig: Rig, store: Any, errand: Errand, recorder: Recorder) -> None:
    """The owner approves what is waiting, as they would from their phone."""
    for _ in range(MAX_RELEASES):
        current = store.get(errand.id)
        if current is None or not current.proposals:
            return
        rig.owner_says(f"/send {current.proposals[0].n}", recorder)


def _run_clock(
    rig: Rig, recorder: Recorder, store: Any, errand: Errand, turns: list[TurnRecord]
) -> None:
    _release(rig, store, errand, recorder)
    for _ in range(3):
        rig.at += timedelta(hours=25)
        rig.cycle(recorder)  # the clock queues a nudge
        rig.cycle(recorder)  # the nudge turn
        current = store.get(errand.id)
        assert current is not None
        action, text = _action_of(current, 0, current.sent_count)
        turns.append(TurnRecord("(silence)", action, text))
        if current.state is State.NEEDS_OWNER:
            return
        _release(rig, store, errand, recorder)


def when() -> str:
    return _stamp(datetime.now(timezone.utc))


def dump(path: Path, record: ScenarioRecord) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record.as_json(), ensure_ascii=False, sort_keys=True) + "\n")
