"""What the second review round found: names typed with capitals, and hidden text brought back
together with the team's notes."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support import factories as f
from tests.support.workspace import make_workspace
from tests.unit.test_commands_review import LATER, public_file, teach
from tests.unit.test_console import NOW, customer, run
from tn_assist.console import _subject
from tn_assist.egress import check_egress
from tn_assist.pack import build_pack
from tn_assist.paths import ContactKey, Workspace
from tn_assist.queue import WorkItem, enqueue


def index(ws: Workspace) -> list[str]:
    text = (ws.root / "knowledge" / "INDEX.md").read_text(encoding="utf-8")
    return [line for line in text.splitlines() if "entregas" in line.lower()]


def read(ws: Workspace, name: str) -> str:
    return (ws.root / "knowledge" / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("typed", ["Entregas", "ENTREGAS", "entregas.MD", "internal/Entregas"])
def test_a_name_resolves_to_the_file_as_it_is_on_disk(tmp_path: Path, typed: str) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "entregas", "No centro")
    assert _subject(ws, typed) == "entregas"


def test_publishing_with_capitals_keeps_one_line_per_subject(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "Entregas", "No centro")
    run(ws, "/publico Entregas")
    assert [line.split(":")[0] for line in index(ws)] == ["- entregas.md"]
    run(ws, "/interno Entregas")
    assert not public_file(ws, "entregas").exists() and len(index(ws)) == 1
    run(ws, "/publico ENTREGAS")
    assert [line.split(":")[0] for line in index(ws)] == ["- entregas.md"]


def test_a_file_listed_but_gone_is_not_found_instead_of_breaking(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "entregas", "No centro")
    (ws.root / "knowledge" / "internal" / "entregas.md").unlink()
    assert "Não achei" in run(ws, "/conhecimento entregas").text


def test_teaching_a_file_written_with_capitals_adds_to_that_file(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    public_file(ws, "Entregas").parent.mkdir(parents=True, exist_ok=True)
    public_file(ws, "Entregas").write_text("# Entregas\nNo centro\n", encoding="utf-8")
    teach(ws, "entregas", "Sabado tambem")
    run(ws, "/publico")
    names = sorted(p.name for p in (ws.root / "knowledge").glob("*ntregas.md"))
    assert names == ["Entregas.md"] and "Sabado" in read(ws, "Entregas.md")


def _with_a_team_note(tmp_path: Path) -> Workspace:
    ws = make_workspace(tmp_path)
    teach(ws, "pagamentos", "Aceitamos cartao e pix")
    run(ws, "/publico")
    teach(ws, "pagamentos", "Se reclamar pode dar quinze por cento")
    run(ws, "/interno")
    return ws


def test_hiding_and_publishing_again_never_brings_the_team_note(tmp_path: Path) -> None:
    ws = _with_a_team_note(tmp_path)
    answer = run(ws, "/interno pagamentos").text
    assert not public_file(ws, "pagamentos").exists() and "/publico pagamentos" in answer
    run(ws, "/publico pagamentos", at=LATER)
    text = read(ws, "pagamentos.md")
    assert "cartao" in text and "quinze" not in text
    assert "quinze" in read(ws, "internal/pagamentos.md")


def test_an_addition_waiting_when_hidden_stays_with_the_team(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "pagamentos", "Aceitamos pix")
    run(ws, "/publico")
    teach(ws, "pagamentos", "Cliente X nao paga")
    run(ws, "/interno pagamentos", at=LATER)
    run(ws, "/publico pagamentos", at=LATER)
    assert "paga" not in read(ws, "pagamentos.md").replace("pagamentos", "")


def test_what_was_hidden_is_still_there_for_the_team(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "pagamentos", "Aceitamos pix")
    run(ws, "/publico")
    run(ws, "/interno pagamentos")
    assert "pagamentos" in run(ws, "/conhecimento").text
    assert "pix" in run(ws, "/conhecimento pagamentos").text


def test_teaching_a_hidden_subject_publishes_only_what_was_just_said(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "pagamentos", "Aceitamos cheque")
    run(ws, "/publico")
    run(ws, "/interno pagamentos")
    teach(ws, "pagamentos", "Agora aceitamos pix", at=LATER)
    run(ws, "/publico", at=LATER)
    text = read(ws, "pagamentos.md")
    assert "pix" in text and "cheque" not in text
    run(ws, "/publico pagamentos", at=LATER)
    assert "cheque" not in read(ws, "pagamentos.md")
    assert "cheque" in read(ws, "internal/pagamentos.md")


def test_undoing_a_publish_right_away_can_be_redone(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "pagamentos", "Aceitamos pix")
    run(ws, "/publico")
    run(ws, "/interno")
    run(ws, "/publico")
    assert "pix" in read(ws, "pagamentos.md")


def test_what_was_hidden_never_reaches_a_customer(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    teach(ws, "pagamentos", "Aceitamos somente as moedas azuis antigas")
    run(ws, "/publico")
    run(ws, "/interno pagamentos")
    e = customer(ws, f.ANA, "pagamentos com moedas azuis?")
    item = enqueue(ws, WorkItem.new("contact", f.ANA, (e["id"],), NOW))
    assert "somente moedas azuis" not in build_pack(ws, item, now=NOW).text
    verdict = check_egress(
        ws, "Aceitamos somente as moedas azuis antigas", contact=ContactKey.parse(f.ANA)
    )
    assert not verdict.ok
