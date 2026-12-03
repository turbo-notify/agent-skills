"""What the third review round found: a withdrawn text coming back with the new one."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from tests.support.workspace import make_workspace
from tests.unit.test_commands_review import LATER, public_file, teach
from tests.unit.test_console import NOW, run
from tn_assist.apply import Remember
from tn_assist.paths import Workspace
from tn_assist.remember import keep_notes, proposed_note

MUCH_LATER = LATER + timedelta(days=20)


def _withdrawn_and_taught_again(tmp_path: Path) -> Workspace:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao um real antigo")
    run(ws, "/publico")
    run(ws, "/interno precos")
    teach(ws, "precos", "Pao dois reais", at=LATER)
    return ws


def public_text(ws: Workspace) -> str:
    return public_file(ws, "precos").read_text(encoding="utf-8")


def index(ws: Workspace) -> list[str]:
    text = (ws.root / "knowledge" / "INDEX.md").read_text(encoding="utf-8")
    return sorted(ln.split(":")[0] for ln in text.splitlines() if "precos" in ln)


@pytest.mark.parametrize("command", ["/publico", "/publico precos"])
def test_only_the_new_text_is_published(tmp_path: Path, command: str) -> None:
    ws = _withdrawn_and_taught_again(tmp_path)
    answer = run(ws, command, at=LATER).text
    assert "dois" in public_text(ws) and "antigo" not in public_text(ws)
    assert "internal/precos.md" in answer
    assert "antigo" in (ws.root / "knowledge" / "internal" / "precos.md").read_text("utf-8")
    assert index(ws) == ["- internal/precos.md", "- precos.md"]


@pytest.mark.parametrize("command", ["/publico", "/publico precos"])
def test_publishing_again_changes_nothing(tmp_path: Path, command: str) -> None:
    ws = _withdrawn_and_taught_again(tmp_path)
    run(ws, "/publico", at=LATER)
    answer = run(ws, command, at=LATER).text
    assert "antigo" not in public_text(ws) and "precos.md" in answer
    if command == "/publico":
        assert "Não publiquei" not in answer


def test_weeks_later_the_withdrawn_text_stays_withdrawn(tmp_path: Path) -> None:
    ws = _withdrawn_and_taught_again(tmp_path)
    run(ws, "/publico", at=LATER)
    teach(ws, "precos", "Bolo vinte", at=MUCH_LATER)
    run(ws, "/publico precos", at=MUCH_LATER)
    assert "Bolo" in public_text(ws) and "antigo" not in public_text(ws)


def test_another_administrator_naming_it_publishes_only_the_new_text(tmp_path: Path) -> None:
    ws = _withdrawn_and_taught_again(tmp_path)
    run(ws, "/publico precos", at=MUCH_LATER, actor="5511900000002")
    assert "antigo" not in public_text(ws)


def test_a_note_saved_over_a_hidden_subject_never_carries_the_withdrawn_text(
    tmp_path: Path,
) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao um real antigo")
    run(ws, "/publico")
    run(ws, "/interno precos")
    keep_notes(ws, (Remember("precos", "Pao dois reais", "public"),), "s1", NOW, "pt")
    answer = run(ws, f"/gravar {proposed_note(ws, 's1', NOW)}").text
    assert "internal/precos.md" in answer
    run(ws, "/interno precos")
    run(ws, "/publico precos")
    assert "dois" in public_text(ws) and "antigo" not in public_text(ws)
    assert "antigo" in (ws.root / "knowledge" / "internal" / "precos.md").read_text("utf-8")
    assert index(ws) == ["- internal/precos.md", "- precos.md"]
