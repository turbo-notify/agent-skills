"""Starts the newest installed copy of the attendant.

``service install`` puts a copy of this file in the data folder, and that copy is what the system
service runs. It uses the standard library only and imports nothing from the package, so it keeps
working while the installed versions change under it.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

#: Where the agent programs keep installed plugins, under the user's home.
PLUGIN_CACHES = ((".claude", "plugins", "cache"), (".codex", "plugins", "cache"))
_PACKAGE = "*/turbo-notify/*/skills/virtual-attendant/scripts/tn_assist"
_NEEDED = ("__init__.py", "__main__.py", "cli.py", "runner.py")
_VERSION = re.compile(r'^__version__ = "(\d+)\.(\d+)\.(\d+)"', re.MULTILINE)
KEY_ENV = "TURBO_NOTIFY_API_KEY"


class Copy(NamedTuple):
    version: tuple[int, int, int]
    path: Path


def version_of(package: Path) -> tuple[int, int, int] | None:
    """The version of a complete copy, or ``None`` when it cannot be trusted to start."""
    try:
        if not all((package / name).is_file() for name in _NEEDED):
            return None
        found = _VERSION.search((package / "__init__.py").read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return None
    if not found:
        return None
    major, minor, patch = (int(part) for part in found.groups())
    return major, minor, patch


def _candidates(source: Path, home: Path) -> Iterator[Path]:
    yield source
    for parts in PLUGIN_CACHES:
        yield from sorted(home.joinpath(*parts).glob(_PACKAGE))


def newest(source: Path, home: Path) -> Copy | None:
    """The highest version among the install source and the plugin caches; the source wins a tie."""
    best: Copy | None = None
    for package in _candidates(source, home):
        version = version_of(package)
        if version is not None and (best is None or version > best.version):
            best = Copy(version, package)
    return best


def main(argv: list[str] | None = None) -> int:
    config_path = Path((argv if argv is not None else sys.argv[1:])[0])
    config = json.loads(config_path.read_text(encoding="utf-8"))
    found = newest(Path(config["source"]), Path(config["home"]))
    if found is None:
        print("no installed copy of the attendant was found", file=sys.stderr)
        return 78
    folder = config_path.parent
    env = dict(os.environ)
    env.update(config.get("env", {}))
    env[KEY_ENV] = (folder / "key").read_text(encoding="utf-8").strip()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    running = {
        "version": ".".join(str(part) for part in found.version),
        "path": str(found.path),
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (folder / "running.json").write_text(json.dumps(running), encoding="utf-8")
    command = [
        sys.executable, str(found.path), "run", "--harness", str(config["harness"]),
        "--interval", str(config["interval"]), "--service", str(config_path),
    ]  # fmt: skip
    if config.get("model"):
        command += ["--model", str(config["model"])]
    os.execve(sys.executable, command, env)
    return 0  # only reached when execve is replaced in a test


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
