"""The attendant as a user service (spec 2026-11-29 service and readiness, D1 to D5, AC1 to AC4)."""

from __future__ import annotations

import json
import os
import plistlib
import stat
from pathlib import Path
from typing import Any

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeApi
from tests.support.workspace import make_workspace
from tn_assist import __version__, launcher, service
from tn_assist.runner import RunnerConfig, run_forever

KEY = "tn_live_" + "k" * 32


def copy_of(root: Path, version: str, *, broken: bool = False) -> Path:
    """An installed copy of the skill, as far as the launcher looks."""
    package = root / "skills" / "virtual-attendant" / "scripts" / "tn_assist"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(f'__version__ = "{version}"\n')
    names = ["__main__.py", "cli.py", "runner.py"]
    for name in names[:1] if broken else names:
        (package / name).write_text("")
    return package


def cached(home: Path, harness: str, version: str, **kw: Any) -> Path:
    root = home / harness / "plugins" / "cache" / "some-market" / "turbo-notify" / version
    return copy_of(root, version, **kw)


# --- the launcher -----------------------------------------------------------------------


def test_the_launcher_runs_the_newest_installed_copy(tmp_path: Path) -> None:
    home = tmp_path / "home"
    source = copy_of(tmp_path / "source", "1.5.20")
    cached(home, ".claude", "1.5.19")
    newest = cached(home, ".codex", "1.5.21")
    cached(home, ".codex", "1.6.0", broken=True)  # a half written copy is skipped
    found = launcher.newest(source, home)
    assert found is not None and found.path == newest and found.version == (1, 5, 21)


def test_versions_are_compared_as_numbers(tmp_path: Path) -> None:
    home = tmp_path / "home"
    source = copy_of(tmp_path / "source", "1.5.9")
    newest = cached(home, ".claude", "1.5.10")
    found = launcher.newest(source, home)
    assert found is not None and found.path == newest


def test_the_source_wins_a_tie_and_nothing_found_is_none(tmp_path: Path) -> None:
    home = tmp_path / "home"
    source = copy_of(tmp_path / "source", "1.5.20")
    cached(home, ".claude", "1.5.20")
    found = launcher.newest(source, home)
    assert found is not None and found.path == source
    assert launcher.newest(tmp_path / "gone", tmp_path / "empty") is None


def test_the_launcher_starts_it_with_the_stored_key_and_records_what_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    source = copy_of(tmp_path / "source", "1.5.20")
    folder = tmp_path / "service"
    folder.mkdir()
    (folder / "key").write_text(KEY + "\n")
    config = folder / "service.json"
    config.write_text(
        json.dumps(
            {
                "source": str(source),
                "home": str(home),
                "harness": "codex",
                "interval": 30,
                "model": None,
                "env": {"TN_ASSIST_BASE": "/b", "TN_ASSIST_ORG": f.ORG, "TN_ASSIST_NUMBER": f.NUM},
            }
        )
    )
    started: list[tuple[str, list[str], dict[str, str]]] = []
    monkeypatch.setattr(os, "execve", lambda path, argv, env: started.append((path, argv, env)))
    launcher.main([str(config)])
    [(_, argv, env)] = started
    assert argv[1:] == [
        str(source), "run", "--harness", "codex", "--interval", "30", "--service", str(config),
    ]  # fmt: skip
    assert env["TURBO_NOTIFY_API_KEY"] == KEY and env["TN_ASSIST_NUMBER"] == f.NUM
    running = json.loads((folder / "running.json").read_text())
    assert running["version"] == "1.5.20" and running["path"] == str(source)
    assert KEY not in (folder / "running.json").read_text()


# --- the definition ---------------------------------------------------------------------


class Recorder:
    def __init__(self, replies: dict[str, tuple[int, str]] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.replies = replies or {}

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        self.calls.append(argv)
        for word, reply in self.replies.items():
            if word in argv:
                return reply
        return 0, ""


def install(tmp_path: Path, platform: str, **kw: Any):  # type: ignore[no-untyped-def]
    ws = make_workspace(tmp_path / "base")
    recorder = Recorder()
    options: dict[str, Any] = {
        "harness": "codex",
        "interval": 20,
        "key": KEY,
        "keep_awake": False,
        "model": None,
        "platform": platform,
        "home": tmp_path / "home",
        "python": "/usr/bin/python3",
        "source": copy_of(tmp_path / "source", __version__),
        "which": lambda name: f"/opt/tools/{name}",
        "run": recorder,
        "environ": {},
    }
    options.update(kw)
    result = service.install(ws, **options)
    return ws, result, recorder, options


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_install_on_macos_writes_a_launch_agent_without_the_key(tmp_path: Path) -> None:
    ws, result, recorder, options = install(tmp_path, "darwin")
    definition = Path(result["definition"])
    assert definition.parent == tmp_path / "home" / "Library" / "LaunchAgents"
    raw = definition.read_bytes()
    assert KEY.encode() not in raw
    plist = plistlib.loads(raw)
    folder = Path(result["folder"])
    assert plist["Label"] == result["label"] and plist["Label"].endswith(ws.num_id[-8:])
    assert plist["RunAtLoad"] is True and plist["KeepAlive"] is True
    assert plist["ProgramArguments"] == [
        "/usr/bin/python3", str(folder / "launcher.py"), str(folder / "service.json"),
    ]  # fmt: skip
    assert "/opt/tools" in plist["EnvironmentVariables"]["PATH"]
    assert [c[1] for c in recorder.calls] == ["bootout", "bootstrap"]
    assert (folder / "key").read_text().strip() == KEY
    assert mode_of(folder) == 0o700 and mode_of(folder / "key") == 0o600
    assert KEY not in (folder / "service.json").read_text()
    assert ws.root not in folder.parents  # never inside what export and backup copy


def test_keeping_the_computer_awake_is_a_choice(tmp_path: Path) -> None:
    _, result, _, _ = install(tmp_path, "darwin", keep_awake=True)
    plist = plistlib.loads(Path(result["definition"]).read_bytes())
    assert plist["ProgramArguments"][:3] == ["/usr/bin/caffeinate", "-i", "-s"]


def test_install_on_linux_writes_a_user_unit_that_restarts(tmp_path: Path) -> None:
    _, result, recorder, _ = install(tmp_path, "linux")
    unit = Path(result["definition"]).read_text()
    assert KEY not in unit
    assert "Restart=always" in unit and "WantedBy=default.target" in unit
    assert 'ExecStart="/usr/bin/python3"' in unit
    unit_name = result["label"] + ".service"
    assert ["systemctl", "--user", "enable", "--now", unit_name] in recorder.calls


def test_installing_twice_replaces_cleanly(tmp_path: Path) -> None:
    ws, first, _, options = install(tmp_path, "darwin")
    options["interval"] = 45
    second = service.install(ws, **options)
    assert second["definition"] == first["definition"]
    config = json.loads((Path(second["folder"]) / "service.json").read_text())
    assert config["interval"] == 45


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"key": ""}, "no_key"),
        ({"which": lambda name: None}, "no_harness"),
        ({"platform": "win32"}, "unsupported_system"),
        ({"harness": "claude-desktop"}, "unsupported_harness"),
        ({"key": "tn_live_abc\nTOKEN=1"}, "bad_key"),
    ],
)
def test_install_refuses_what_cannot_work_and_writes_nothing(
    tmp_path: Path, change: dict[str, Any], error: str
) -> None:
    with pytest.raises(service.ServiceError) as raised:
        install(tmp_path, change.pop("platform", "darwin"), **change)
    assert raised.value.code == error
    assert not list((tmp_path / "base").rglob("key"))
    assert not (tmp_path / "home" / "Library").exists()


def test_a_failed_start_is_said(tmp_path: Path) -> None:
    with pytest.raises(service.ServiceError) as raised:
        install(tmp_path, "darwin", run=Recorder({"bootstrap": (5, "Input/output error")}))
    assert raised.value.code == "start_failed" and "Input/output error" in str(raised.value)


def test_status_and_uninstall(tmp_path: Path) -> None:
    ws, result, _, options = install(tmp_path, "darwin")
    running = Recorder({"print": (0, "\tstate = running\n")})
    state = service.status(ws, platform="darwin", home=options["home"], run=running)
    assert state["installed"] is True and state["running"] is True
    assert state["keep_awake"] is False and state["newest"] == __version__
    gone = service.uninstall(ws, platform="darwin", home=options["home"], run=Recorder())
    assert gone["removed"] is True
    assert not Path(result["definition"]).exists() and not Path(result["folder"]).exists()
    again = service.uninstall(ws, platform="darwin", home=options["home"], run=Recorder())
    assert again["removed"] is False
    after = service.status(ws, platform="darwin", home=options["home"], run=Recorder())
    assert after["installed"] is False and after["running"] is False


# --- restarting into a newer copy -------------------------------------------------------


def service_config(tmp_path: Path) -> Path:
    folder = tmp_path / "service"
    folder.mkdir()
    config = folder / "service.json"
    source = Path(service.__file__).parent
    config.write_text(json.dumps({"source": str(source), "home": str(tmp_path / "home")}))
    return config


def test_a_newer_copy_is_seen_and_the_same_one_is_not(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    assert service.newer_installed(config) is False
    cached(tmp_path / "home", ".codex", "99.0.0")
    assert service.newer_installed(config) is True


def test_the_runner_ends_after_the_cycle_when_told_to(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    api = FakeApi()
    api.add(f.inbound_text(preview="antiga"))
    cfg = RunnerConfig(ws, "claude-code", api_key=KEY)
    asked: list[int] = []

    def stop() -> bool:
        asked.append(1)
        return True

    run_forever(cfg, api, should_stop=stop, sleep=lambda s: pytest.fail("must not wait"))
    assert asked == [1] and api.event_calls >= 1
