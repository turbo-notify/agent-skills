"""What the first review round found: lists read as words, knowledge published by surprise."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.support.workspace import make_workspace
from tests.unit.test_commands_review import LATER, public_file, teach
from tests.unit.test_console import NOW, customer, run
from tests.unit.test_console_keeps_replies import Rig
from tn_assist.console import capture_text
from tn_assist.guidance import current
from tn_assist.paths import ContactKey, Workspace
from tn_assist.state import ContactState, load_state

ANA, BRUNO = ContactKey.parse(f.ANA), ContactKey.parse(f.BRUNO)
OWNER = "5511900000001"


def two_stopped(tmp_path: Path) -> Workspace:
    ws = make_workspace(tmp_path)
    customer(ws, f.ANA, name="Ana Souza")
    customer(ws, f.BRUNO, name="Bruno Lima")
    run(ws, f"/assumir {f.ANA}")
    run(ws, f"/assumir {f.BRUNO}")
    run(ws, "/fila")
    return ws


@pytest.mark.parametrize(
    "tail",
    [
        "1 e 2 ofereca entrega",
        "1 and 2 offer delivery",
        "1, e 2 por favor",
        "1 e o 2",
        "1 & 2",
        "1 / 2",
        "1 + 2",
        "{a} e {b} ofereca",
        "1 tambem o 2",
    ],
)
def test_a_list_is_never_one_customer_and_an_instruction(tmp_path: Path, tail: str) -> None:
    ws = two_stopped(tmp_path)
    run(ws, "/devolver " + tail.format(a=f.ANA, b=f.BRUNO))
    for key in (ANA, BRUNO):
        assert load_state(ws, key).state is ContactState.PAUSED and current(ws, key, NOW) == ""


@pytest.mark.parametrize("tail", ["1\n2", "1,\n2", "+{a}\n+{b}", "{a}\n{b}"])
def test_a_list_on_separate_lines_is_still_a_list(tmp_path: Path, tail: str) -> None:
    ws = two_stopped(tmp_path)
    run(ws, "/devolver " + tail.format(a=f.ANA, b=f.BRUNO))
    for key in (ANA, BRUNO):
        assert load_state(ws, key).state is ContactState.ACTIVE and current(ws, key, NOW) == ""


def test_two_names_on_separate_lines_change_nothing(tmp_path: Path) -> None:
    ws = two_stopped(tmp_path)
    run(ws, "/devolver Ana\nBruno")
    assert load_state(ws, ANA).state is ContactState.PAUSED and current(ws, ANA, NOW) == ""


def test_an_addition_to_a_team_subject_publishes_only_the_addition(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "fornecedores", "Compramos da ACME por 12 reais")
    run(ws, "/interno")
    teach(ws, "fornecedores", "Fornecedores certificados", at=LATER)
    run(ws, "/publico", at=LATER)
    text = public_file(ws, "fornecedores").read_text(encoding="utf-8")
    assert "certificados" in text and "ACME" not in text
    inside = ws.root / "knowledge" / "internal" / "fornecedores.md"
    assert "ACME" in inside.read_text(encoding="utf-8")


def test_saying_internal_then_public_does_not_publish_the_old_notes(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "fornecedores", "Compramos da ACME por 12 reais")
    run(ws, "/interno")
    teach(ws, "fornecedores", "Fornecedores certificados")
    run(ws, "/interno")
    run(ws, "/publico")
    assert not public_file(ws, "fornecedores").exists()


def test_an_addition_nobody_decided_about_stays_with_the_team(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "entrega", "Entregamos no centro")
    run(ws, "/publico")
    teach(ws, "entrega", "O motoboy esta devendo, nao contar")
    answer = teach(ws, "entrega", "Agora tambem na sexta", at=LATER)
    assert "internal/entrega.md" in answer
    run(ws, "/publico", at=LATER)
    text = public_file(ws, "entrega").read_text(encoding="utf-8")
    assert "sexta" in text and "devendo" not in text
    inside = ws.root / "knowledge" / "internal" / "entrega.md"
    assert "devendo" in inside.read_text(encoding="utf-8")


def test_notes_added_after_teaching_stop_a_bare_publish(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    path = ws.root / "knowledge" / "internal" / "precos.md"
    path.write_text(path.read_text(encoding="utf-8") + "- custo 0,40\n", encoding="utf-8")
    run(ws, "/publico")
    assert not public_file(ws, "precos").exists()
    run(ws, "/publico precos")
    assert public_file(ws, "precos").exists()


@pytest.mark.parametrize("subject", ["entrega", "novo"])
def test_finishing_with_nothing_said_closes_the_teaching(tmp_path: Path, subject: str) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "entrega", "Entregamos no centro")
    run(ws, f"/ensinar {subject}")
    run(ws, "/pronto")
    assert capture_text(ws, OWNER, "a Ana esta devendo 300 reais", NOW) is None
    run(ws, "/publico")
    assert not public_file(ws, "entrega").exists() and not public_file(ws, "novo").exists()


def test_naming_a_subject_to_keep_it_internal_hides_it_all(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    run(ws, "/publico")
    teach(ws, "precos", "Bolo 20 reais")
    run(ws, "/interno precos", at=LATER)
    assert not public_file(ws, "precos").exists()
    inside = ws.root / "knowledge" / "internal"
    assert "Bolo" in (inside / "precos.md").read_text(encoding="utf-8")
    assert "Pao" in (inside / "_hidden" / "precos.md").read_text(encoding="utf-8")


def test_a_bare_internal_keeps_only_the_addition_and_says_what_stays_public(
    tmp_path: Path,
) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    run(ws, "/publico")
    teach(ws, "precos", "Bolo 20 reais")
    answer = run(ws, "/interno").text
    assert public_file(ws, "precos").exists() and "/interno precos" in answer


def test_removing_a_public_subject_keeps_the_waiting_addition(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    run(ws, "/publico")
    teach(ws, "precos", "Bolo 20 reais")
    code = run(ws, "/conhecimento remover precos.md").text.split("/confirmar ")[1].split()[0]
    answer = run(ws, f"/confirmar {code}").text
    inside = ws.root / "knowledge" / "internal" / "precos.md"
    assert "Bolo" in inside.read_text(encoding="utf-8") and "internal/precos.md" in answer


def test_removing_a_team_subject_says_the_addition_goes_too(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "custo", "0,40")
    teach(ws, "custo", "0,45")
    asked = run(ws, "/conhecimento remover custo").text
    assert "acréscimo" in asked
    run(ws, "/confirmar " + asked.split("/confirmar ")[1].split()[0])
    assert not list((ws.root / "knowledge").rglob("custo.md"))


@pytest.mark.parametrize("word", ["index", "INDEX", "Index.md"])
def test_the_index_is_not_a_subject(tmp_path: Path, word: str) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    before = (ws.root / "knowledge" / "INDEX.md").read_text(encoding="utf-8")
    run(ws, f"/interno {word}")
    run(ws, f"/publico {word}")
    assert (ws.root / "knowledge" / "INDEX.md").read_text(encoding="utf-8") == before


def test_teaching_about_the_index_does_not_touch_it(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "precos", "Pao 1 real")
    teach(ws, "index", "x")
    run(ws, "/publico")
    assert "precos" in (ws.root / "knowledge" / "INDEX.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "shown",
    [
        "/devolver {a}: ofereca 10% de desconto",
        "/devolver {a}\nofereca entrega na quinta",
    ],
)
def test_a_yes_to_a_hand_back_always_shows_what_it_runs(tmp_path: Path, shown: str) -> None:
    rig = Rig(tmp_path)
    rig.api.add(f.inbound_text(preview="oi", created_at=rig._stamp()))
    rig.cycle(FakeHarness())
    run(rig.ws, f"/assumir {f.ANA}", at=rig.at)
    reply = "Posso: " + shown.format(a=f.ANA)
    answer = json.dumps({"reply": reply, "command": f"/devolver {f.ANA}"})
    rig.administrator_says("devolve a Ana", FakeHarness(answer))
    told = [s[2] for s in rig.api.sends if s[1] == f.OWNER][-1]
    assert f"(comando: /devolver {f.ANA})" in told
