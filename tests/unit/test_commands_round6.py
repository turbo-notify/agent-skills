"""What the last review round found: an unfinished teaching published with a later one, and
hidden text surviving a newer public text written by another road."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from tests.support.workspace import make_workspace
from tests.unit.test_commands_review import public_file, teach
from tests.unit.test_console import NOW, OWNER, run
from tn_assist.apply import Remember
from tn_assist.console import capture_text
from tn_assist.knowledge import write_knowledge
from tn_assist.paths import Workspace
from tn_assist.remember import keep_notes, proposed_note

MUCH_LATER = NOW + timedelta(days=30)


def read(ws: Workspace, name: str) -> str:
    return (ws.root / "knowledge" / name).read_text(encoding="utf-8")


def _left_open(tmp_path: Path) -> Workspace:
    ws = make_workspace(tmp_path)
    run(ws, "/ensinar precos")
    capture_text(ws, OWNER, "# Custos\ncusto interno 12", NOW)
    return ws


def test_a_teaching_left_unfinished_goes_to_the_team_and_says_so(tmp_path: Path) -> None:
    ws = _left_open(tmp_path)
    answer = run(ws, "/ensinar horario").text
    assert "internal/precos.md" in answer
    assert "custo interno 12" in read(ws, "internal/precos.md")
    assert "Custos" in read(ws, "internal/precos.md")
    assert "internal/precos.md:" in read(ws, "INDEX.md")


def test_it_is_never_published_with_a_later_teaching(tmp_path: Path) -> None:
    ws = _left_open(tmp_path)
    teach(ws, "horario", "abrimos 9h")
    teach(ws, "precos", "o bolo custa 30", at=MUCH_LATER)
    run(ws, "/publico", at=MUCH_LATER)
    text = public_file(ws, "precos").read_text(encoding="utf-8")
    assert "bolo" in text and "custo interno" not in text


def test_starting_the_same_subject_again_keeps_the_old_words_for_the_team(tmp_path: Path) -> None:
    ws = _left_open(tmp_path)
    teach(ws, "precos", "o bolo custa 30")
    run(ws, "/publico")
    assert "custo interno" not in public_file(ws, "precos").read_text(encoding="utf-8")


def _hidden(tmp_path: Path) -> Workspace:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "preco VELHO dez")
    run(ws, "/publico")
    run(ws, "/interno precos")
    return ws


def test_a_public_note_saved_over_hidden_text_retires_it(tmp_path: Path) -> None:
    ws = _hidden(tmp_path)
    keep_notes(ws, (Remember("precos", "preco novo vinte", "public"),), "s1", NOW, "pt")
    answer = run(ws, f"/gravar {proposed_note(ws, 's1', NOW)}").text
    assert "internal/precos.md" in answer and "VELHO" in read(ws, "internal/precos.md")
    assert not (ws.root / "knowledge" / "internal" / "_hidden" / "precos.md").exists()
    run(ws, "/publico precos")
    assert "VELHO" not in public_file(ws, "precos").read_text(encoding="utf-8")


def test_a_public_file_written_from_the_terminal_retires_it_too(tmp_path: Path) -> None:
    ws = _hidden(tmp_path)
    write_knowledge(ws, "precos.md", "preco novo", visibility="public", description="precos")
    assert "VELHO" in read(ws, "internal/precos.md")
    assert not (ws.root / "knowledge" / "internal" / "_hidden" / "precos.md").exists()
    assert "_hidden/precos.md" not in read(ws, "INDEX.md")
