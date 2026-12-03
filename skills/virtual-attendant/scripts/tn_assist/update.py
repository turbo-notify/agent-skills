"""``tn_assist update``: one command that moves this copy to the newest release, in any client.

What it does depends on how this copy was installed, and it never depends on which agent program
is asking:

* a git folder (the install from a clone): fetches the release tags of the folder's own
  ``origin`` and moves the folder to the newest release of its major version;
* a copy that the Claude Code or the Codex plugin system installed: runs that program's own
  documented update commands (nothing is downloaded or run by this helper);
* anything else (Claude Desktop or Cowork, Antigravity, ``npx skills``): says the exact step of that
  client and changes nothing.

It never runs code of the new copy and never runs by itself: a person types it. A running service
that was installed from this copy moves into the new copy after its next cycle
(``service.newer_installed``). It needs no workspace.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal

from tn_assist.launcher import PLUGIN_CACHES, newest, version_of

#: The package this module belongs to; the CLI updates the copy it runs from.
PACKAGE = Path(__file__).resolve().parent
_LAYOUT = ("skills", "virtual-attendant", "scripts", "tn_assist")
#: Files that only the agent-skills repository has at its root: a git folder without them is some
#: other repository (a dotfiles repository holding a copy of the skill, for example).
_MARKERS = (("VERSION",), ("latest.json",), ("skills", "virtual-attendant", "SKILL.md"))
_RELEASE_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
_REF = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]*$")
_TIMEOUT_SECONDS = 120
_PLUGIN = "turbo-notify"

Kind = Literal["git", "claude-code", "codex", "other"]
Run = Callable[[list[str]], "subprocess.CompletedProcess[str]"]
Which = Callable[[str], "str | None"]

#: The documented update commands of the clients that have a command line for plugins.
_PLUGIN_COMMANDS: dict[str, tuple[tuple[str, ...], ...]] = {
    "claude-code": (
        ("claude", "plugin", "marketplace", "update", _PLUGIN),
        ("claude", "plugin", "update", f"{_PLUGIN}@{_PLUGIN}"),
    ),
    "codex": (
        ("codex", "plugin", "marketplace", "upgrade"),
        ("codex", "plugin", "add", f"{_PLUGIN}@{_PLUGIN}"),
    ),
}
_ADVICE = (
    "this copy was not installed from a git folder or by the Claude Code or Codex plugin "
    "commands, so update it the way you installed it: Claude Desktop or Cowork, remove the "
    "turbo-notify marketplace on the Plugins page and add it again; Antigravity, run the "
    "install command again (agy plugin install https://github.com/turbo-notify/agent-skills); "
    "Gemini CLI, run gemini extensions update turbo-notify; npx skills, run npx skills update"
)


class UpdateRefused(Exception):
    """The update did not happen and nothing was changed; ``code`` says why."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def _in_plugin_folder(path: Path) -> bool:
    """Under ``plugins/cache`` or ``plugins/marketplaces``: a client's own folders, not a clone
    that happens to live below a folder somebody named ``plugins``."""
    pairs = set(zip(path.parts, path.parts[1:]))
    return ("plugins", "cache") in pairs or ("plugins", "marketplaces") in pairs


def checkout_of(package: Path) -> Path | None:
    """The agent-skills git folder this copy lives in, or ``None``."""
    package = package.resolve()
    if package.parts[-len(_LAYOUT) :] != _LAYOUT:
        return None
    root = package.parents[len(_LAYOUT) - 1]
    if _in_plugin_folder(root) or not (root / ".git").exists():
        return None
    if not all(root.joinpath(*marker).is_file() for marker in _MARKERS):
        return None
    return root


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def install_kind(
    package: Path | None = None,
    *,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Kind:
    """How this copy was installed, from where it lives."""
    package = (package or PACKAGE).resolve()
    if checkout_of(package) is not None:
        return "git"
    home = home or Path.home()
    env = os.environ if env is None else env
    for kind, parts, moved in (
        ("claude-code", PLUGIN_CACHES[0], "CLAUDE_CONFIG_DIR"),
        ("codex", PLUGIN_CACHES[1], "CODEX_HOME"),
    ):
        caches = [home.joinpath(*parts)]
        if env.get(moved):
            caches.append(Path(env[moved], "plugins", "cache"))
        if any(_inside(package, cache) for cache in caches):
            return "claude-code" if kind == "claude-code" else "codex"
    return "other"


def update_command(
    package: Path | None = None,
    *,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """The one command that updates this copy, when this helper can do it (``None``: it cannot)."""
    package = (package or PACKAGE).resolve()
    if install_kind(package, home=home, env=env) == "other":
        return None
    return f"python3 {shlex.quote(str(package))} update"


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            check=False,
            env=env,
        )
    except FileNotFoundError as error:
        raise UpdateRefused("no_git", "git was not found on this computer") from error
    except subprocess.TimeoutExpired as error:
        raise UpdateRefused("git_timeout", f"git {args[0]} did not answer in time") from error


def _tail(done: subprocess.CompletedProcess[str]) -> str:
    lines = (done.stderr or done.stdout).strip().splitlines()
    return lines[-1] if lines else f"exit {done.returncode}"


def _must(root: Path, code: str, *args: str) -> str:
    done = _git(root, *args)
    if done.returncode != 0:
        raise UpdateRefused(code, f"git {args[0]} failed: {_tail(done)}")
    return done.stdout.strip()


def _version(package: Path) -> tuple[int, int, int]:
    found = version_of(package)
    if found is None:
        raise UpdateRefused("no_version", "the version of this copy could not be read")
    return found


def _text(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


def _newest_release(root: Path, major: int) -> str:
    tags = _must(root, "list_failed", "tag", "--list", "v*").splitlines()
    found = [
        (tuple(int(p) for p in match.groups()), tag)
        for tag in tags
        if (match := _RELEASE_TAG.match(tag)) and int(match.group(1)) == major
    ]
    if not found:
        raise UpdateRefused("no_release", f"no release of version {major} was found")
    return max(found)[1]


def _commit(root: Path, ref: str, otherwise: UpdateRefused) -> str:
    done = _git(root, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
    if done.returncode != 0:
        raise otherwise
    return done.stdout.strip()


def _is_ancestor(root: Path, older: str, newer: str) -> bool:
    return _git(root, "merge-base", "--is-ancestor", older, newer).returncode == 0


def _refuse_if_untracked_in_the_way(root: Path, target: str) -> None:
    """A file git does not track, where the release adds one of its own, would stop the move
    after the hand-made changes were already discarded: name it first."""
    untracked = _must(root, "list_failed", "ls-files", "--others", "--exclude-standard", "-z")
    if not untracked:
        return
    added = set(
        _must(root, "list_failed", "ls-tree", "-r", "-z", "--name-only", target).split("\0")
    )
    blocking = sorted(
        name
        for name in untracked.split("\0")
        if name and any(path == name or path.startswith(f"{name}/") for path in added)
    )
    if blocking:
        raise UpdateRefused(
            "untracked_in_the_way",
            f"files of this folder that the version does not track are where it adds its own "
            f"({', '.join(blocking[:5])}); move or remove them and run the command again",
        )


def update_folder(
    package: Path | None = None, *, track: str | None = None, discard_local_changes: bool = False
) -> dict[str, Any]:
    """Move a git folder to the newest release of its track and say what moved.

    Everything that can refuse is checked before anything is thrown away or moved.
    """
    package = (package or PACKAGE).resolve()
    root = checkout_of(package)
    if root is None:
        raise UpdateRefused("not_a_folder_install", _ADVICE)
    if track is not None and not _REF.fullmatch(track):
        raise UpdateRefused("unknown_track", "the track must be a release tag such as v1.6.3")
    before = _version(package)
    head = _must(root, "head_failed", "rev-parse", "HEAD")
    status = _git(root, "status", "--porcelain", "--untracked-files=no")
    if status.returncode != 0:
        raise UpdateRefused("status_failed", f"git status failed: {_tail(status)}")
    changed = status.stdout.splitlines()  # not stripped: the first column is a space when unstaged
    if changed and not discard_local_changes:
        names = ", ".join(line[3:] for line in changed[:5])
        raise UpdateRefused(
            "local_changes",
            f"files of this folder were changed by hand ({names}); run the command again with "
            "--discard-local-changes to throw those changes away and update",
        )
    fetched = _git(root, "fetch", "--tags", "--force", "origin")
    if fetched.returncode != 0:
        raise UpdateRefused("fetch_failed", f"could not reach the repository: {_tail(fetched)}")
    branch = _git(root, "symbolic-ref", "-q", "--short", "HEAD")
    on_branch = branch.returncode == 0 and track is None
    if on_branch:
        name = branch.stdout.strip()
        ref = f"origin/{name}"
        target = _commit(
            root,
            f"refs/remotes/{ref}",
            UpdateRefused("not_fast_forward", f"the branch {name} has no {ref} to follow"),
        )
        forced = False
    else:
        ref = track or _newest_release(root, before[0])
        target = _commit(
            root,
            f"refs/tags/{ref}",
            UpdateRefused("unknown_track", f"{ref} is not a release of this repository"),
        )
        forced = track is not None and discard_local_changes  # asked for, in so many words
    if head != target:
        _refuse_if_untracked_in_the_way(root, target)
    if head != target and not forced and not _is_ancestor(root, head, target):
        raise UpdateRefused(
            "not_fast_forward",
            "this folder is on a commit that is not before the newest release (work of its own, "
            "or ahead of the release); to move it anyway, name the release with --track and add "
            "--discard-local-changes",
        )
    if head != target:  # everything is checked: only now is anything thrown away or moved
        if changed:
            _must(root, "reset_failed", "reset", "--hard", "HEAD")
        if on_branch:
            _must(root, "not_fast_forward", "merge", "--ff-only", target)
        else:
            _must(root, "checkout_failed", "checkout", "-q", "--detach", target)
    after = _version(package)
    return {
        "updated": head != target,
        "from": _text(before),
        "to": _text(after),
        "ref": ref,
        "kind": "git",
        "folder": str(root),
    }


def _system(argv: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            argv, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired as error:
        raise UpdateRefused("plugin_update_failed", f"{argv[0]} did not answer in time") from error


def update_plugin(
    package: Path,
    kind: Kind,
    *,
    run: Run = _system,
    which: Which = shutil.which,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run the update commands of the client that installed this copy, as that client documents."""
    commands = _PLUGIN_COMMANDS[kind]
    program = commands[0][0]
    if which(program) is None:
        shown = "; ".join(" ".join(c) for c in commands)
        raise UpdateRefused(
            "no_harness_program",
            f"the program '{program}' was not found on this computer; run these where it is "
            f"installed: {shown}",
        )
    home = home or Path.home()
    env = os.environ if env is None else env
    before = _version(package)
    for command in commands:
        done = run(list(command))
        if done.returncode != 0:
            raise UpdateRefused(
                "plugin_update_failed", f"{' '.join(command)} failed: {_tail(done)}"
            )
    found = newest(package, home, env)
    after = found.version if found is not None else before
    return {
        "updated": after > before,
        "from": _text(before),
        "to": _text(after),
        "kind": kind,
        "restart": kind == "claude-code",  # Claude Code loads plugins when it starts
    }


def update_install(
    package: Path | None = None, *, track: str | None = None, discard_local_changes: bool = False
) -> dict[str, Any]:
    """The one entry point: update this copy the way it was installed."""
    package = (package or PACKAGE).resolve()
    kind = install_kind(package)
    if kind == "git":
        return update_folder(package, track=track, discard_local_changes=discard_local_changes)
    if track is not None or discard_local_changes:
        raise UpdateRefused(
            "option_not_supported", "--track and --discard-local-changes apply to a git folder only"
        )
    if kind == "other":
        raise UpdateRefused("not_supported_here", _ADVICE)
    return update_plugin(package, kind)
