"""The attendant as a service of the person's own user account (spec 2026-11-29, D1 to D5).

A launch agent on macOS, a user unit on Linux. The service runs a launcher kept in the data
folder, which starts the newest installed copy of the skill; when a newer copy appears the running
attendant hands its process back to the launcher, which starts it at once. The API key lives in a
file only its owner can read, outside the workspace (which export and migration copy), and is
never written to the service definition or to a log.
"""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from tn_assist import __version__, launcher
from tn_assist.paths import Workspace
from tn_assist.profiles import KEEP_PREFIXES
from tn_assist.store import read_json

LABEL_PREFIX = "com.turbonotify.attendant"
HARNESS_PROGRAMS = {"claude-code": "claude", "codex": "codex"}
KEY_PATTERN = re.compile(r"tn_[A-Za-z0-9_\-]{8,200}")
#: Settings of the person's shell that the attendant needs when the system starts it: where the
#: agent programs live and how they sign in, as the child of a runner in a terminal receives them.
_CARRIED_ENV = ("CODEX_HOME", "TURBO_NOTIFY_API_URL", "TURBO_NOTIFY_MCP_URL")
#: Values that belong to one login session and would be stale in a later one.
_SESSION_ONLY_ENV = ("XDG_RUNTIME_DIR", "XDG_SESSION_")
_SYSTEM_PATH = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin")

_LOAD_ATTEMPTS = 10

Run = Callable[[list[str]], tuple[int, str]]
Which = Callable[[str], "str | None"]


class ServiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def label_for(ws: Workspace) -> str:
    return f"{LABEL_PREFIX}.{ws.num_id[-8:]}"


def folder_for(ws: Workspace) -> Path:
    """Beside the organization folders, so nothing that copies a workspace copies the key."""
    return ws.root.parent.parent / "service" / ws.num_id


def definition_for(ws: Workspace, platform: str, home: Path) -> Path:
    if platform == "darwin":
        return home / "Library" / "LaunchAgents" / f"{label_for(ws)}.plist"
    if platform.startswith("linux"):
        return home / ".config" / "systemd" / "user" / f"{label_for(ws)}.service"
    raise ServiceError("unsupported_system", "the service can be installed on macOS and Linux only")


def _private(path: Path, text: str) -> None:
    """A file only its owner can read, never open to others even for a moment."""
    path.unlink(missing_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)


def _quoted(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{escaped}"'


def _launch_agent(label: str, command: list[str], path: str, folder: Path) -> bytes:
    return plistlib.dumps(
        {
            "Label": label,
            "ProgramArguments": command,
            "EnvironmentVariables": {"PATH": path},
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 60,
            "StandardOutPath": str(folder / "service.log"),
            "StandardErrorPath": str(folder / "service.log"),
        }
    )


def _user_unit(command: list[str], path: str) -> str:
    return (
        "[Unit]\n"
        "Description=Turbo Notify virtual attendant for WhatsApp\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        f"Environment={_quoted('PATH=' + path)}\n"
        f"ExecStart={' '.join(_quoted(part.replace('$', '$$')) for part in command)}\n"
        "Restart=always\n"
        "RestartSec=60\n\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def _carried(environ: Mapping[str, str]) -> dict[str, str]:
    return {
        name: value
        for name, value in environ.items()
        if value
        and (name in _CARRIED_ENV or name.startswith(KEEP_PREFIXES))
        and not name.startswith(_SESSION_ONLY_ENV)
    }


def _search_path(found: str, which: Which) -> str:
    """The real folders of the agent program and of Node, which some installs of it need. A
    shell's own temporary folder would be gone at the next start."""
    folders = [os.path.realpath(os.path.dirname(found))]
    node = which("node")
    if node:
        folders.append(os.path.realpath(os.path.dirname(node)))
    return ":".join(dict.fromkeys((*folders, *_SYSTEM_PATH)))


def _domain() -> str:
    return f"gui/{os.getuid()}"


def install(
    ws: Workspace,
    *,
    harness: str,
    interval: int,
    key: str,
    keep_awake: bool,
    model: str | None,
    platform: str,
    home: Path,
    python: str,
    source: Path,
    which: Which,
    run: Run,
    environ: Mapping[str, str],
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    definition = definition_for(ws, platform, home)  # refuses an unsupported system first
    program = HARNESS_PROGRAMS.get(harness)
    if program is None:
        raise ServiceError("unsupported_harness", "the service runs with claude-code or codex only")
    key = key.strip()
    if not key:
        raise ServiceError("no_key", "set TURBO_NOTIFY_API_KEY in this terminal and try again")
    if not KEY_PATTERN.fullmatch(key):
        raise ServiceError("bad_key", "TURBO_NOTIFY_API_KEY does not look like an API key")
    found = which(program)
    if not found:
        raise ServiceError("no_harness", f"the program '{program}' was not found on this computer")
    folder = folder_for(ws)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder.parent, 0o700)
    os.chmod(folder, 0o700)
    _private(folder / "key", key + "\n")
    shutil.copyfile(Path(launcher.__file__), folder / "launcher.py")
    env = {
        "TN_ASSIST_BASE": str(ws.root.parent.parent),
        "TN_ASSIST_ORG": ws.org_id,
        "TN_ASSIST_NUMBER": ws.num_id,
        **_carried(environ),
    }
    config = {
        "source": str(source),
        "home": str(home),
        "harness": harness,
        "interval": interval,
        "model": model,
        "keep_awake": keep_awake and platform == "darwin",
        "env": env,
    }
    _private(folder / "service.json", json.dumps(config, indent=2))
    path = _search_path(found, which)
    command = [python, str(folder / "launcher.py"), str(folder / "service.json")]
    label = label_for(ws)
    definition.parent.mkdir(parents=True, exist_ok=True)
    if platform == "darwin":
        if keep_awake:
            command = ["/usr/bin/caffeinate", "-i", "-s", *command]
        definition.write_bytes(_launch_agent(label, command, path, folder))
        run(["launchctl", "bootout", f"{_domain()}/{label}"])  # fine when nothing was loaded
        starts = [["launchctl", "bootstrap", _domain(), str(definition)]]
    else:
        definition.write_text(_user_unit(command, path), encoding="utf-8")
        unit = f"{label}.service"
        starts = [
            ["systemctl", "--user", "daemon-reload"],
            ["systemctl", "--user", "enable", "--now", unit],
            ["systemctl", "--user", "restart", unit],
        ]
    for argv in starts:
        code, output = run(argv)
        # launchd refuses to load a service while the one just removed is still leaving
        attempts = 1
        while code != 0 and "bootstrap" in argv and attempts < _LOAD_ATTEMPTS:
            sleep(1.0)
            code, output = run(argv)
            attempts += 1
        if code != 0:
            raise ServiceError("start_failed", f"{' '.join(argv[:3])} failed: {output.strip()}")
    return {
        "label": label,
        "definition": str(definition),
        "folder": str(folder),
        "log": str(folder / "service.log") if platform == "darwin" else "journalctl --user",
        "keep_awake": config["keep_awake"],
        "version": __version__,
    }


def status(ws: Workspace, *, platform: str, home: Path, run: Run) -> dict[str, Any]:
    definition = definition_for(ws, platform, home)
    folder = folder_for(ws)
    label = label_for(ws)
    installed = definition.is_file() and (folder / "service.json").is_file()
    running = False
    if installed and platform == "darwin":
        code, output = run(["launchctl", "print", f"{_domain()}/{label}"])
        running = code == 0 and "state = running" in output
    elif installed:
        code, output = run(["systemctl", "--user", "is-active", f"{label}.service"])
        running = code == 0
    config = read_json(folder / "service.json", {}) if installed else {}
    config = config if isinstance(config, dict) else {}
    started = read_json(folder / "running.json", {}) if installed else {}
    started = started if isinstance(started, dict) else {}
    found = None
    if config.get("source"):
        found = launcher.newest(Path(config["source"]), home, config.get("env"))
    cursor = read_json(ws.path("cursor.json"), {})
    return {
        "installed": installed,
        "running": running,
        "label": label,
        "harness": config.get("harness"),
        "interval": config.get("interval"),
        "keep_awake": bool(config.get("keep_awake")),
        "version": started.get("version"),
        "newest": ".".join(str(part) for part in found.version) if found else None,
        "last_cycle_at": cursor.get("last_tick_at") if isinstance(cursor, dict) else None,
    }


def uninstall(ws: Workspace, *, platform: str, home: Path, run: Run) -> dict[str, Any]:
    definition = definition_for(ws, platform, home)
    folder = folder_for(ws)
    label = label_for(ws)
    removed = definition.is_file() or folder.is_dir()
    if definition.is_file():
        if platform == "darwin":
            run(["launchctl", "bootout", f"{_domain()}/{label}"])
        else:
            run(["systemctl", "--user", "disable", "--now", f"{label}.service"])
        definition.unlink()
        if platform != "darwin":
            run(["systemctl", "--user", "daemon-reload"])
    if folder.is_dir():
        shutil.rmtree(folder)
    return {"removed": removed, "label": label}


def newer_installed(config_path: Path) -> bool:
    """Whether the service would now start a newer copy than the one that is running."""
    config = read_json(config_path, {})
    if not isinstance(config, dict) or not config.get("source") or not config.get("home"):
        return False
    found = launcher.newest(Path(config["source"]), Path(config["home"]), config.get("env"))
    running = tuple(int(part) for part in __version__.split("."))
    return found is not None and found.version > running


def refresh_launcher(config_path: Path) -> bool:
    """Make the launcher in the data folder the one of the running version.

    ``service install`` copies the launcher once; a later version may start differently. Done at
    each start of the service, only when the text differs and only when the new text compiles,
    written aside and swapped in whole so the service can never be left without a launcher.
    Returns whether it was replaced; a failure leaves the old launcher in place.
    """
    target = config_path.parent / "launcher.py"
    source = Path(launcher.__file__)
    try:
        wanted = source.read_bytes()
        compile(wanted, str(target), "exec")
        if not target.is_file() or target.read_bytes() == wanted:
            return False
        aside = target.with_name("launcher.py.new")
        aside.write_bytes(wanted)
        os.chmod(aside, os.stat(target).st_mode & 0o777)
        os.replace(aside, target)
    except (OSError, SyntaxError, ValueError):
        return False
    return True
