"""Commands say what they do before they do it, and one word means one thing."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.workspace import make_workspace
from tests.unit.test_console import NOW, OWNER, customer, run
from tn_assist.commands import parse_command
from tn_assist.config import load_config
from tn_assist.console import capture_text
from tn_assist.paths import ContactKey, Workspace
from tn_assist.state import ContactState, load_state

ANA, BRUNO = ContactKey.parse(f.ANA), ContactKey.parse(f.BRUNO)
LATER = NOW + timedelta(minutes=11)


def teach(ws: Workspace, topic: str, body: str, at=NOW) -> str:  # type: ignore[no-untyped-def]
    run(ws, f"/ensinar {topic}", at=at)
    capture_text(ws, OWNER, body, at)
    return run(ws, "/pronto", at=at).text


def public_file(ws: Workspace, name: str) -> Path:
    return ws.root / "knowledge" / f"{name}.md"


def test_publish_takes_what_was_just_taught(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    run(ws, "/publico", at=NOW + timedelta(minutes=5))
    assert "Pao 1 real" in public_file(ws, "precos").read_text(encoding="utf-8")


def test_publish_days_later_without_a_name_publishes_nothing(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "custo", "Compramos por 0,40")
    answer = run(ws, "/publico", at=LATER).text
    assert not public_file(ws, "custo").exists() and "/publico custo" in answer


def test_publish_by_someone_else_needs_the_name(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "custo", "Compramos por 0,40")
    run(ws, "/publico", actor="5511900000002")
    assert not public_file(ws, "custo").exists()


def test_publish_by_exact_name_works_any_time(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "custo", "Compramos por 0,40")
    run(ws, "/publico cus", at=LATER)
    assert not public_file(ws, "custo").exists()
    run(ws, "/publico custo", at=LATER)
    assert public_file(ws, "custo").exists()


def test_teaching_a_subject_again_adds_and_keeps_answering_until_published(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    run(ws, "/publico")
    answer = teach(ws, "precos", "Bolo 20 reais")
    assert "/publico" in answer
    assert "Bolo" not in public_file(ws, "precos").read_text(encoding="utf-8")
    run(ws, "/publico")
    text = public_file(ws, "precos").read_text(encoding="utf-8")
    assert "Pao 1 real" in text and "- (2026-" in text and "Bolo 20 reais" in text
    assert not (ws.root / "knowledge" / "internal" / "precos.md").exists()


def test_deleting_knowledge_names_the_file(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    asked = run(ws, "/conhecimento remover prec").text
    assert "internal/precos.md" in asked and "/confirmar" in asked


def test_a_fragment_that_matches_two_files_deletes_nothing(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "x")
    teach(ws, "entrega", "y")
    answer = run(ws, "/conhecimento remover e").text
    assert "precos" in answer and "entrega" in answer and "/confirmar" not in answer


def test_the_confirmed_delete_removes_the_file_it_named(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "x")
    code = run(ws, "/conhecimento remover prec").text.split("/confirmar ")[1].split()[0]
    teach(ws, "precos-novos", "y")
    run(ws, f"/confirmar {code}")
    inside = ws.root / "knowledge" / "internal"
    assert not (inside / "precos.md").exists() and (inside / "precos-novos.md").exists()


def test_erasing_a_customer_says_who(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA)
    assert "Ana Souza" in run(ws, f"/esquecer {f.ANA}").text
    assert "5511900000000" in run(ws, "/esquecer 5511900000000").text


def test_removing_an_admin_says_who(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    assert "5511900000009" in run(ws, "/admin remover 5511900000009").text


@pytest.mark.parametrize("word", ["/ativar", "/unpause"])
def test_a_general_pause_is_lifted_without_handing_anyone_back(tmp_path: Path, word: str) -> None:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA)
    run(ws, f"/assumir {f.ANA}")
    run(ws, "/pausar")
    run(ws, word)
    assert load_config(ws)["paused"] is False and load_state(ws, ANA).state is ContactState.PAUSED


def test_only_an_administrator_lifts_the_pause(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    run(ws, "/pausar")
    run(ws, "/ativar", role="attendant", actor="self")
    assert load_config(ws)["paused"] is True


def test_the_pause_answer_says_how_to_come_back(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    assert "/ativar" in run(ws, "/pausar").text


def test_status_and_queue_use_different_words(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA)
    run(ws, f"/assumir {f.ANA}")
    status = run(ws, "/status").text
    assert "Na fila" not in status and "Conversas paradas: 1" in status
    queue = run(ws, "/fila").text
    assert "esperando uma pessoa:" not in queue.splitlines()[0].lower()


@pytest.mark.parametrize("word", ["/resumo", "/digest", "/status"])
def test_the_summary_is_the_status_with_totals(tmp_path: Path, word: str) -> None:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA)
    assert "Clientes: 1" in run(ws, word).text


@pytest.mark.parametrize("command", ["/pausar 1", "/assumir 1"])
def test_a_queue_position_works_for_pausing_and_taking(tmp_path: Path, command: str) -> None:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA)
    run(ws, f"/assumir {f.ANA}")
    run(ws, "/fila")
    assert load_state(ws, ANA).state is ContactState.PAUSED
    assert "5511977776666" in run(ws, command).text


def test_taking_by_whole_name_picks_that_one(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA, name="Ana Souza")
    customer(ws, f.BRUNO, name="Ana Lima")
    run(ws, "/assumir Ana Lima")
    assert load_state(ws, BRUNO).state is ContactState.PAUSED
    assert load_state(ws, ANA).state is ContactState.ACTIVE


def test_a_few_digits_match_nobody(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA)
    run(ws, "/pausar 7777")
    assert load_state(ws, ANA).state is ContactState.ACTIVE
    run(ws, f"/pausar {f.ANA[-9:]}")
    assert load_state(ws, ANA).state is ContactState.PAUSED


def test_help_is_short_and_everything_is_one_word_away(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    short, whole = run(ws, "/ajuda").text, run(ws, "/ajuda tudo").text
    assert len(short.splitlines()) <= 12 and "/ajuda tudo" in short
    assert "/devolver" in short and "/ativar" in short and "/esquecer" not in short
    assert "/esquecer" in whole and "/publico" in whole
    for hidden in ("/politica", "/resumo", "/admin add "):
        assert hidden not in whole


def test_an_attendant_sees_only_what_they_may_do(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    for text in ("/ajuda", "/ajuda tudo"):
        shown = run(ws, text, role="attendant", actor="self").text
        assert "/ativar" not in shown and "/ensinar" not in shown


def test_english_names(tmp_path: Path) -> None:
    for word, name in [("/unpause", "activate"), ("/digest", "status")]:
        cmd = parse_command(word)
        assert cmd is not None and cmd.name == name
