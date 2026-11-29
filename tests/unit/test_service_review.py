"""Defects found by the adversarial review of the service and the readiness check (1.5.20)."""

from __future__ import annotations

import json
import plistlib
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.support import factories as f
from tests.unit.test_doctor import KEY, NOW, ready, states
from tests.unit.test_service import Recorder, cached, copy_of, install
from tn_assist import doctor, launcher, service
from tn_assist.closing import is_closing
from tn_assist.config import load_config, save_config
from tn_assist.runner import ApiError, RestApi

# --- the key never appears in an error ---------------------------------------------------


@pytest.mark.parametrize("bad", [KEY + "\r", KEY + "\nX-Other: 1", "not a key", " "])
def test_a_malformed_key_is_said_without_showing_it(tmp_path: Path, bad: str) -> None:
    ws, options = ready(tmp_path)
    asked: list[str] = []
    options.update({"key": bad, "numbers": lambda key: asked.append(key)})
    report = doctor.check(ws, **options)
    found = states(report)["key"]
    if bad.strip() == KEY:  # only surrounding white space: the same key, used clean
        assert asked == [KEY]
    else:
        assert found == "missing" and asked == []
    assert "k" * 32 not in json.dumps(report)


def test_the_client_never_raises_with_the_key_in_the_message() -> None:
    api = RestApi("http://127.0.0.1:9", KEY + "\nX: 1", f.NUM, timeout=1)
    with pytest.raises(ApiError) as raised:
        api.numbers()
    assert "k" * 32 not in str(raised.value) and "k" * 32 not in repr(
        raised.value.__context__ or ""
    )


# --- the service has what a terminal run has ---------------------------------------------


def test_the_model_sign_in_of_the_terminal_reaches_the_service(tmp_path: Path) -> None:
    environ = {
        "ANTHROPIC_API_KEY": "sk-ant-secret",
        "ANTHROPIC_BASE_URL": "https://gateway.example.test",
        "OPENAI_API_KEY": "sk-openai-secret",
        "XDG_CONFIG_HOME": "/home/x/.config",
        "UNRELATED": "no",
        "TURBO_NOTIFY_API_KEY": KEY,
    }
    _, result, _, _ = install(tmp_path, "darwin", environ=environ)
    folder = Path(result["folder"])
    config = json.loads((folder / "service.json").read_text())
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENAI_API_KEY", "XDG_CONFIG_HOME"):
        assert config["env"][name] == environ[name], name
    assert "UNRELATED" not in config["env"] and "TURBO_NOTIFY_API_KEY" not in config["env"]
    assert b"sk-ant-secret" not in Path(result["definition"]).read_bytes()


def test_the_path_names_real_folders_and_includes_node(tmp_path: Path) -> None:
    real = tmp_path / "node" / "bin"
    real.mkdir(parents=True)
    other = tmp_path / "nvm" / "bin"
    other.mkdir(parents=True)
    shell_only = tmp_path / "multishell_123"
    shell_only.symlink_to(real)
    where = {"codex": str(shell_only / "codex"), "node": str(other / "node")}
    _, result, _, _ = install(tmp_path, "darwin", which=where.get)
    path = plistlib.loads(Path(result["definition"]).read_bytes())["EnvironmentVariables"]["PATH"]
    folders = path.split(":")
    assert str(real.resolve()) in folders and str(other.resolve()) in folders
    assert str(shell_only) not in folders


def test_a_dollar_in_a_path_is_not_expanded_by_the_unit(tmp_path: Path) -> None:
    _, result, _, _ = install(tmp_path, "linux", python="/opt/py$HOME/python3")
    unit = Path(result["definition"]).read_text()
    assert 'ExecStart="/opt/py$$HOME/python3"' in unit


def test_a_reinstall_waits_for_the_old_one_to_leave(tmp_path: Path) -> None:
    tries: list[int] = []

    def run(argv: list[str]) -> tuple[int, str]:
        if "bootstrap" in argv:
            tries.append(1)
            return (5, "Input/output error") if len(tries) < 3 else (0, "")
        return 0, ""

    waited: list[float] = []
    install(tmp_path, "darwin", run=run, sleep=waited.append)
    assert len(tries) == 3 and len(waited) == 2


# --- updates with the agent program's folder moved ---------------------------------------


@pytest.mark.parametrize("variable", ["CLAUDE_CONFIG_DIR", "CODEX_HOME"])
def test_plugins_installed_in_a_moved_folder_are_found(tmp_path: Path, variable: str) -> None:
    moved = tmp_path / "moved"
    source = copy_of(tmp_path / "source", "1.5.20")
    newest = copy_of(moved / "plugins" / "cache" / "m" / "turbo-notify" / "1.5.22", "1.5.22")
    found = launcher.newest(source, tmp_path / "home", {variable: str(moved)})
    assert found is not None and found.path == newest
    config = tmp_path / "service.json"
    config.write_text(
        json.dumps(
            {"source": str(source), "home": str(tmp_path / "home"), "env": {variable: str(moved)}}
        )
    )
    assert service.newer_installed(config) is True


def test_the_status_looks_in_the_moved_folder_too(tmp_path: Path) -> None:
    moved = tmp_path / "moved"
    copy_of(moved / "plugins" / "cache" / "m" / "turbo-notify" / "99.0.0", "99.0.0")
    cached(tmp_path / "home", ".codex", "1.5.1")
    ws, _, _, options = install(tmp_path, "darwin", environ={"CODEX_HOME": str(moved)})
    state = service.status(ws, platform="darwin", home=options["home"], run=Recorder())
    assert state["newest"] == "99.0.0"


# --- ready means that something can answer -----------------------------------------------


@pytest.mark.parametrize(
    ("harness", "word"), [("api", "run --harness api"), ("", "service install")]
)
def test_a_silent_unattended_attendant_is_not_ready(
    tmp_path: Path, harness: str, word: str
) -> None:
    ws, options = ready(tmp_path)
    config = load_config(ws)
    config["harness"] = harness
    save_config(ws, config)
    options.update(
        {"service": {"installed": False, "running": False}, "now": NOW + timedelta(days=1)}
    )
    report = doctor.check(ws, **options)
    running = {c["id"]: c for c in report["checks"]}["running"]
    assert report["ready"] is False and running["state"] == "missing"
    assert word in running["next"]
    assert "enquanto o aplicativo" not in " ".join(report["lines"])


def test_the_installed_service_decides_which_program_is_checked(tmp_path: Path) -> None:
    ws, options = ready(tmp_path)
    config = load_config(ws)
    config["harness"] = "claude-desktop"
    save_config(ws, config)
    options["service"] = {
        "installed": True, "running": True, "keep_awake": True, "interval": 20,
        "harness": "codex",
    }  # fmt: skip
    options["which"] = lambda name: None
    report = doctor.check(ws, **options)
    agent = {c["id"]: c for c in report["checks"]}["agent"]
    assert report["ready"] is False and agent["state"] == "missing" and "codex" in agent["next"]


def test_the_command_checks_the_key_the_service_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.unit.test_cli import init, run

    init(tmp_path)
    folder = tmp_path / "service" / f.NUM
    folder.mkdir(parents=True)
    stored = "tn_live_" + "s" * 32
    (folder / "key").write_text(stored + "\n")
    monkeypatch.setenv("TURBO_NOTIFY_API_KEY", KEY)
    monkeypatch.setattr("tn_assist.cli._system", lambda argv: (1, ""))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "home")
    monkeypatch.setattr(
        "tn_assist.service.status",
        lambda ws, **kw: {"installed": True, "running": True, "harness": "codex"},
    )
    used: list[str] = []

    def numbers(self: RestApi) -> Any:
        used.append(self._key)
        return {"data": []}

    monkeypatch.setattr(RestApi, "numbers", numbers)
    run(tmp_path, "doctor")
    assert used == [stored]


# --- a closing is never a question -------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["ok viu isso", "ok vc viu isso", "obrigado, voce viu a resposta", "ok viu o retorno"],
)
def test_asking_whether_someone_saw_something_is_not_a_closing(text: str) -> None:
    assert not is_closing(text)


@pytest.mark.parametrize("text", ["valeu, viu", "obrigado viu", "show brigada viu", "viu, obg"])
def test_viu_at_the_end_of_a_thanks_still_closes(text: str) -> None:
    assert is_closing(text)


# --- an update does not wait for the service manager -------------------------------------


@pytest.mark.parametrize("newer", [True, False])
def test_an_update_hands_the_same_process_to_the_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, newer: bool
) -> None:
    from tests.unit.test_cli import init, run

    init(tmp_path)
    folder = tmp_path / "service" / f.NUM
    folder.mkdir(parents=True)
    config = folder / "service.json"
    config.write_text("{}")
    monkeypatch.setenv("TURBO_NOTIFY_API_KEY", KEY)
    monkeypatch.setattr("tn_assist.runner.run_forever", lambda *a, **k: newer)
    replaced: list[list[str]] = []
    monkeypatch.setattr("os.execv", lambda path, argv: replaced.append(argv))
    code, out = run(tmp_path, "run", "--harness", "codex", "--service", str(config))
    assert code == 0 and out["for_update"] is newer
    expected = [[sys.executable, str(folder / "launcher.py"), str(config)]] if newer else []
    assert replaced == expected
