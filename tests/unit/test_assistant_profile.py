"""A workspace has one profile for good: the attendant (default) or the personal assistant."""

from __future__ import annotations

import json
from pathlib import Path

from tests.support import factories as f
from tests.unit.test_cli import NOW, init, run


def _config(base: Path) -> dict[str, object]:
    return json.loads((base / f.ORG / f.NUM / "config.json").read_text())


def _init_assistant(base: Path, *extra: str) -> tuple[int, dict[str, object]]:
    return run(
        base,
        "init",
        "--profile",
        "assistant",
        "--connected",
        f.CONNECTED,
        "--owner",
        "Marina",
        "--lang",
        "pt",
        "--harness",
        "codex",
        "--now",
        NOW,
        *extra,
    )


def test_a_new_attendant_workspace_records_its_profile(tmp_path: Path) -> None:
    assert init(tmp_path)[0] == 0
    assert _config(tmp_path)["profile"] == "attendant"


def test_an_assistant_workspace_needs_no_administrator_and_no_business_knowledge(
    tmp_path: Path,
) -> None:
    code, out = _init_assistant(tmp_path)
    assert code == 0 and out["ok"] is True
    cfg = _config(tmp_path)
    assert cfg["profile"] == "assistant" and cfg["business_name"] == "Marina"
    assert not (tmp_path / f.ORG / f.NUM / "admins.json").exists()
    assert not list((tmp_path / f.ORG / f.NUM / "knowledge").glob("*.md"))


def test_the_other_profile_is_refused_on_a_bound_workspace(tmp_path: Path) -> None:
    assert init(tmp_path)[0] == 0
    code, out = _init_assistant(tmp_path)
    assert code != 0 and out["error"] == "profile_mismatch"
    assert _config(tmp_path)["profile"] == "attendant"


def test_an_assistant_workspace_refuses_the_attendant_too(tmp_path: Path) -> None:
    assert _init_assistant(tmp_path)[0] == 0
    code, out = init(tmp_path)
    assert code != 0 and out["error"] == "profile_mismatch"


def test_an_old_workspace_without_the_field_is_an_attendant(tmp_path: Path) -> None:
    assert init(tmp_path)[0] == 0
    path = tmp_path / f.ORG / f.NUM / "config.json"
    cfg = json.loads(path.read_text())
    del cfg["profile"]
    path.write_text(json.dumps(cfg))
    assert init(tmp_path)[0] == 0  # same profile as before: accepted
    assert _init_assistant(tmp_path)[1]["error"] == "profile_mismatch"


def test_the_attendant_still_needs_an_administrator(tmp_path: Path) -> None:
    code, out = run(
        tmp_path,
        "init",
        "--connected",
        f.CONNECTED,
        "--business",
        "Loja",
        "--harness",
        "codex",
        "--now",
        NOW,
    )
    assert code != 0 and out["error"] == "admin_needed"
