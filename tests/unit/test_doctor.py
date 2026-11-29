"""The readiness check (spec 2026-11-29 service and readiness, D6, AC6)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from tests.support import factories as f
from tests.support.knowledge import seed_knowledge
from tests.support.workspace import make_workspace
from tn_assist import doctor
from tn_assist.config import load_config, save_config
from tn_assist.paths import Workspace
from tn_assist.runner import ApiError
from tn_assist.store import write_json_atomic
from tn_assist.timeutil import utc_iso

KEY = "tn_live_" + "k" * 32
NOW = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)


def numbers_answer(state: str = "connected") -> dict[str, Any]:
    return {"data": [{"id": f.NUM, "number": f.CONNECTED, "status": {"status": state}}]}


def ready(tmp_path: Path, *, lang: str = "pt") -> tuple[Workspace, dict[str, Any]]:
    ws = make_workspace(tmp_path / "base")
    seed_knowledge(ws)
    config = load_config(ws)
    config.update({"lang": lang, "harness": "codex", "mode": "auto"})
    save_config(ws, config)
    write_json_atomic(
        ws.path("cursor.json"), {"last_tick_at": utc_iso(NOW - timedelta(seconds=30))}
    )
    options: dict[str, Any] = {
        "platform": "darwin",
        "python": (3, 12, 0),
        "which": lambda name: f"/opt/tools/{name}",
        "run": lambda argv: (0, ""),
        "key": KEY,
        "numbers": lambda key: numbers_answer(),
        "service": {"installed": True, "running": True, "keep_awake": True, "interval": 20},
        "now": NOW,
    }
    return ws, options


def states(report: dict[str, Any]) -> dict[str, str]:
    return {check["id"]: check["state"] for check in report["checks"]}


def test_a_complete_setup_is_ready(tmp_path: Path) -> None:
    ws, options = ready(tmp_path)
    report = doctor.check(ws, **options)
    assert report["ready"] is True, report
    assert set(states(report).values()) == {"ok"}
    assert [c["id"] for c in report["checks"]] == [
        "python", "agent", "key", "number", "admins", "knowledge", "mode", "service", "running",
    ]  # fmt: skip
    assert KEY not in json.dumps(report)


def refuse(code: int) -> Any:
    def numbers(key: str) -> Any:
        raise ApiError(code, "unauthorized" if code else "network")

    return numbers


@pytest.mark.parametrize(
    ("change", "check", "word"),
    [
        ({"python": (3, 8, 0)}, "python", "3.9"),
        ({"which": lambda name: None}, "agent", "codex"),
        ({"run": lambda argv: (1, "")}, "agent", "codex login"),
        ({"key": ""}, "key", "api-keys"),
        ({"numbers": refuse(401)}, "key", "api-keys"),
        ({"numbers": lambda key: numbers_answer("disconnected")}, "number", "numbers"),
        ({"numbers": lambda key: {"data": []}}, "number", "numbers"),
        (
            {"service": {"installed": False, "running": False}, "now": NOW + timedelta(hours=1)},
            "running",
            "service install",
        ),
    ],
)
def test_each_missing_requirement_has_its_line_and_next_step(
    tmp_path: Path, change: dict[str, Any], check: str, word: str
) -> None:
    ws, options = ready(tmp_path)
    options.update(change)
    report = doctor.check(ws, **options)
    found = {c["id"]: c for c in report["checks"]}[check]
    assert report["ready"] is False and found["state"] == "missing", report
    assert word in found["next"], found
    assert KEY not in json.dumps(report)


def test_no_administrator_and_no_business_knowledge_are_missing(tmp_path: Path) -> None:
    ws, options = ready(tmp_path)
    write_json_atomic(ws.path("admins.json"), {"schema": 1, "admins": []})
    index = ws.path("knowledge", "INDEX.md")
    index.write_text("- tone.md: tom\n- handoff.md: quando chamar\n", encoding="utf-8")
    found = states(doctor.check(ws, **options))
    assert found["admins"] == "missing" and found["knowledge"] == "missing"


def test_what_is_only_advice_does_not_block(tmp_path: Path) -> None:
    ws, options = ready(tmp_path)
    options["service"] = {"installed": False, "running": False}  # run by hand in a terminal
    options["numbers"] = refuse(0)  # the platform could not be reached
    report = doctor.check(ws, **options)
    found = states(report)
    assert found["service"] == "warn" and found["number"] == "warn" and report["ready"] is True


def test_a_mac_that_may_sleep_is_said(tmp_path: Path) -> None:
    ws, options = ready(tmp_path)
    options["service"] = {"installed": True, "running": True, "keep_awake": False, "interval": 20}
    found = {c["id"]: c for c in doctor.check(ws, **options)["checks"]}["service"]
    assert found["state"] == "warn" and "--keep-awake" in found["next"]


def test_a_session_only_harness_is_told_it_answers_only_while_open(tmp_path: Path) -> None:
    ws, options = ready(tmp_path)
    config = load_config(ws)
    config["harness"] = "claude-desktop"
    save_config(ws, config)
    options["service"] = {"installed": False, "running": False}
    options["now"] = NOW + timedelta(hours=1)
    report = doctor.check(ws, **options)
    found = states(report)
    assert found["agent"] == "warn" and found["running"] == "warn"


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_it_speaks_the_language_of_the_workspace(tmp_path: Path, lang: str) -> None:
    ws, options = ready(tmp_path, lang=lang)
    options["key"] = ""
    lines = "\n".join(doctor.check(ws, **options)["lines"])
    assert ("Chave" in lines) is (lang == "pt")
    assert ("API key" in lines) is (lang == "en")
    assert "—" not in lines and "–" not in lines


def test_the_command_exits_with_one_while_something_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.unit.test_cli import init, run

    init(tmp_path)
    monkeypatch.delenv("TURBO_NOTIFY_API_KEY", raising=False)
    monkeypatch.setattr("tn_assist.cli._system", lambda argv: (1, ""))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "home")
    code, out = run(tmp_path, "doctor")
    assert code == 1 and out["ok"] is True and out["ready"] is False
    assert any(c["id"] == "key" and c["state"] == "missing" for c in out["checks"])
