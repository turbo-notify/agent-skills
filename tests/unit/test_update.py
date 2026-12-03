"""An install that lives in a git folder can move to the next release with one command.

Spec 2026-12-03, part 2 (every install can follow the next version). Real git repositories in a
temporary folder: an origin that publishes 1.6.3 and an install that is at 1.6.1.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.support.workspace import make_workspace
from tn_assist import update as selfupdate
from tn_assist.cli import main
from tn_assist.update import (
    UpdateRefused,
    checkout_of,
    install_kind,
    update_command,
    update_folder,
    update_install,
    update_plugin,
)
from tn_assist.version import check

PACKAGE_PATH = Path("skills/virtual-attendant/scripts/tn_assist")
ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.test",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.test",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
}


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, env=ENV, check=True
    )
    return done.stdout.strip()


def write_release(root: Path, version: str) -> None:
    package = root / PACKAGE_PATH
    package.mkdir(parents=True, exist_ok=True)
    for name in ("__main__.py", "cli.py", "runner.py"):
        (package / name).write_text("", encoding="utf-8")
    (package / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    (root / "notes.txt").write_text(f"release {version}\n", encoding="utf-8")
    (root / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    (root / "latest.json").write_text("{}", encoding="utf-8")
    (root / "skills" / "virtual-attendant" / "SKILL.md").write_text("skill\n", encoding="utf-8")


def release(root: Path, version: str, *, moving: str | None = None) -> None:
    write_release(root, version)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"release {version}")
    git(root, "tag", "-f", f"v{version}")
    if moving:
        git(root, "tag", "-f", moving)


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    root = tmp_path / "origin"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    release(root, "1.6.1", moving="v1")
    return root


def clone(origin: Path, tmp_path: Path, *, detached: bool) -> Path:
    target = tmp_path / "install"
    subprocess.run(
        ["git", "clone", "-q", str(origin), str(target)], check=True, env=ENV, capture_output=True
    )
    if detached:
        git(target, "checkout", "-q", "--detach", "v1")
    return target


def publish_next(origin: Path) -> None:
    release(origin, "1.6.3", moving="v1")


def installed_version(install: Path) -> str:
    text = (install / PACKAGE_PATH / "__init__.py").read_text(encoding="utf-8")
    return text.split('"')[1]


def test_a_folder_on_the_moving_tag_moves_to_the_newest_release_of_its_major(
    tmp_path: Path, origin: Path
) -> None:  # AC9
    install = clone(origin, tmp_path, detached=True)
    publish_next(origin)
    release(origin, "2.0.0")  # another major is never reached by a 1.x install
    result = update_folder(install / PACKAGE_PATH)
    assert (result["updated"], result["from"], result["to"]) == (True, "1.6.1", "1.6.3")
    assert installed_version(install) == "1.6.3"
    assert git(install, "rev-parse", "HEAD") == git(origin, "rev-parse", "v1.6.3^{commit}")


def test_a_folder_on_a_branch_fast_forwards_it(tmp_path: Path, origin: Path) -> None:  # AC11
    install = clone(origin, tmp_path, detached=False)
    publish_next(origin)
    result = update_folder(install / PACKAGE_PATH)
    assert (result["from"], result["to"]) == ("1.6.1", "1.6.3")
    assert git(install, "symbolic-ref", "--short", "HEAD") == "main"  # still on its branch
    assert installed_version(install) == "1.6.3"


def test_a_branch_that_cannot_fast_forward_is_left_alone(tmp_path: Path, origin: Path) -> None:
    install = clone(origin, tmp_path, detached=False)
    (install / "mine.txt").write_text("local work", encoding="utf-8")
    git(install, "add", "mine.txt")
    git(install, "commit", "-q", "-m", "local")
    publish_next(origin)
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH)
    assert refused.value.code == "not_fast_forward"
    assert installed_version(install) == "1.6.1"


def test_nothing_new_changes_nothing(tmp_path: Path, origin: Path) -> None:
    install = clone(origin, tmp_path, detached=True)
    before = git(install, "rev-parse", "HEAD")
    result = update_folder(install / PACKAGE_PATH)
    assert (result["updated"], result["from"], result["to"]) == (False, "1.6.1", "1.6.1")
    assert git(install, "rev-parse", "HEAD") == before


def test_hand_edited_files_stop_it_unless_the_person_says_to_discard_them(
    tmp_path: Path, origin: Path
) -> None:  # AC10
    install = clone(origin, tmp_path, detached=True)
    publish_next(origin)
    (install / "notes.txt").write_text("edited by hand", encoding="utf-8")
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH)
    assert refused.value.code == "local_changes"
    assert "notes.txt" in refused.value.message
    assert installed_version(install) == "1.6.1"
    assert (install / "notes.txt").read_text(encoding="utf-8") == "edited by hand"
    result = update_folder(install / PACKAGE_PATH, discard_local_changes=True)
    assert result["to"] == "1.6.3"
    assert (install / "notes.txt").read_text(encoding="utf-8") == "release 1.6.3\n"


def test_a_file_the_folder_does_not_track_never_blocks_it(tmp_path: Path, origin: Path) -> None:
    install = clone(origin, tmp_path, detached=True)
    publish_next(origin)
    (install / "scratch.txt").write_text("not tracked", encoding="utf-8")
    assert update_folder(install / PACKAGE_PATH)["to"] == "1.6.3"
    assert (install / "scratch.txt").exists()


def test_the_person_can_choose_the_release_to_follow(tmp_path: Path, origin: Path) -> None:
    install = clone(origin, tmp_path, detached=True)
    publish_next(origin)
    result = update_folder(install / PACKAGE_PATH, track="v1.6.3")
    assert result["to"] == "1.6.3"


@pytest.mark.parametrize("track", ["--upload-pack=touch /tmp/x", "-f", "no-such-tag", ""])
def test_a_track_that_is_not_a_release_name_is_refused_before_git_sees_it(
    tmp_path: Path, origin: Path, track: str
) -> None:
    install = clone(origin, tmp_path, detached=True)
    with pytest.raises(UpdateRefused):
        update_folder(install / PACKAGE_PATH, track=track)
    assert installed_version(install) == "1.6.1"


def test_an_unreachable_origin_changes_nothing_and_says_so(tmp_path: Path, origin: Path) -> None:
    install = clone(origin, tmp_path, detached=True)
    shutil.rmtree(origin)
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH)
    assert refused.value.code == "fetch_failed"
    assert installed_version(install) == "1.6.1"


def test_a_copy_installed_by_an_agent_program_is_sent_to_that_program(tmp_path: Path) -> None:
    cached = tmp_path / ".claude" / "plugins" / "cache" / "turbo-notify" / "turbo-notify" / "1.6.1"
    git(
        tmp_path, "init", "-q"
    )  # a git folder up the path must not make a plugin cache look like one
    write_release(cached, "1.6.1")
    (cached / ".git").mkdir()  # even a clone in the marketplaces folder
    assert checkout_of(cached / PACKAGE_PATH) is None
    with pytest.raises(UpdateRefused) as refused:
        update_folder(cached / PACKAGE_PATH)
    assert refused.value.code == "not_a_folder_install"
    assert "plugin" in refused.value.message


def test_a_copy_without_git_is_refused(tmp_path: Path) -> None:  # AC11
    plain = tmp_path / "plain"
    write_release(plain, "1.6.1")
    assert checkout_of(plain / PACKAGE_PATH) is None
    with pytest.raises(UpdateRefused) as refused:
        update_folder(plain / PACKAGE_PATH)
    assert refused.value.code == "not_a_folder_install"


def test_the_command_for_a_folder_install_runs_the_helper_of_that_folder(
    tmp_path: Path, origin: Path
) -> None:
    install = clone(origin, tmp_path, detached=True)
    command = update_command(install / PACKAGE_PATH)
    assert command is not None
    assert command.startswith("python3 ") and command.endswith(" update")
    assert str(install / PACKAGE_PATH) in command
    assert update_command(tmp_path / "elsewhere" / PACKAGE_PATH) is None


def test_the_notice_names_the_folder_command_when_the_install_is_a_folder(
    tmp_path: Path,
) -> None:  # AC12
    from datetime import datetime, timezone

    ws = make_workspace(tmp_path)
    latest = {"version": "1.6.3", "min_workspace_schema": 1}
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    notice = check(
        ws,
        "1.6.1",
        lambda: latest,
        now,
        harness="codex",
        update_command="python3 /srv/agent-skills/skills/virtual-attendant/tn_assist update",
    )
    assert notice is not None
    assert "tn_assist update" in notice.command
    assert "plugin" not in notice.command
    other = check(make_workspace(tmp_path / "other"), "1.6.1", lambda: latest, now, harness="codex")
    assert other is not None and "codex plugin" in other.command


def test_the_update_command_works_without_a_workspace_and_says_what_moved(
    tmp_path: Path,
    origin: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install = clone(origin, tmp_path, detached=True)
    publish_next(origin)
    monkeypatch.setattr(selfupdate, "PACKAGE", install / PACKAGE_PATH)
    code = main(["update"], base=None, org=None, number=None)
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True
    assert (out["from"], out["to"], out["updated"]) == ("1.6.1", "1.6.3", True)


def test_the_update_command_refuses_with_the_reason_in_the_answer(
    tmp_path: Path,
    origin: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install = clone(origin, tmp_path, detached=True)
    (install / "notes.txt").write_text("edited", encoding="utf-8")
    monkeypatch.setattr(selfupdate, "PACKAGE", install / PACKAGE_PATH)
    code = main(["update"], base=None, org=None, number=None)
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and out["ok"] is False and out["error"] == "local_changes"
    assert "--discard-local-changes" in out["message"]


def test_a_stale_launcher_is_renewed_at_start_an_equal_one_is_left_and_a_broken_one_never_lands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # AC13
    from tn_assist import launcher, service

    folder = tmp_path / "service"
    folder.mkdir()
    config = folder / "service.json"
    config.write_text("{}", encoding="utf-8")
    target = folder / "launcher.py"
    target.write_text("# an older launcher\n", encoding="utf-8")
    os.chmod(target, 0o600)
    assert service.refresh_launcher(config) is True
    assert target.read_bytes() == Path(launcher.__file__).read_bytes()
    assert oct(os.stat(target).st_mode & 0o777) == "0o600"  # permissions kept
    assert not (folder / "launcher.py.new").exists()
    before = os.stat(target).st_mtime_ns
    assert service.refresh_launcher(config) is False  # nothing to do
    assert os.stat(target).st_mtime_ns == before

    target.write_text("# stale again\n", encoding="utf-8")
    broken = tmp_path / "broken_launcher.py"
    broken.write_text("def (:\n", encoding="utf-8")
    monkeypatch.setattr(launcher, "__file__", str(broken))
    assert service.refresh_launcher(config) is False
    assert target.read_text(encoding="utf-8") == "# stale again\n"  # the old one stays

    target.unlink()  # a service folder without a launcher is not ours to recreate here
    monkeypatch.setattr(launcher, "__file__", str(Path(service.__file__).with_name("launcher.py")))
    assert service.refresh_launcher(config) is False


# --- review round 1: nothing is thrown away or moved before every check has passed ---------


def test_a_git_folder_that_is_not_the_skills_repository_is_never_touched(tmp_path: Path) -> None:
    dotfiles = tmp_path / "dotfiles"  # someone keeps ~/.claude in git, with a copy of the skill
    write_release(dotfiles, "1.6.1")
    for marker in ("VERSION", "latest.json"):
        (
            dotfiles / marker
        ).unlink()  # a copy of the skill folder only: the repository markers are missing
    git(dotfiles, "init", "-q", "-b", "main")
    assert checkout_of(dotfiles / PACKAGE_PATH) is None
    assert install_kind(dotfiles / PACKAGE_PATH, home=tmp_path / "h", env={}) == "other"
    with pytest.raises(UpdateRefused) as refused:
        update_install(dotfiles / PACKAGE_PATH, discard_local_changes=True)
    assert refused.value.code == "option_not_supported"
    with pytest.raises(UpdateRefused) as refused:
        update_install(dotfiles / PACKAGE_PATH)
    assert refused.value.code == "not_supported_here"


def test_discarding_changes_waits_until_the_target_is_known(tmp_path: Path, origin: Path) -> None:
    install = clone(origin, tmp_path, detached=True)
    publish_next(origin)
    (install / "notes.txt").write_text("my edit", encoding="utf-8")
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH, track="v9.9.9", discard_local_changes=True)
    assert refused.value.code == "unknown_track"
    assert (install / "notes.txt").read_text(encoding="utf-8") == "my edit"  # still there


def test_a_branch_that_cannot_fast_forward_keeps_the_edits_even_with_the_flag(
    tmp_path: Path, origin: Path
) -> None:
    install = clone(origin, tmp_path, detached=False)
    (install / "mine.txt").write_text("local work", encoding="utf-8")
    git(install, "add", "mine.txt")
    git(install, "commit", "-q", "-m", "local")
    publish_next(origin)
    (install / "notes.txt").write_text("my edit", encoding="utf-8")
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH, discard_local_changes=True)
    assert refused.value.code == "not_fast_forward"
    assert (install / "notes.txt").read_text(encoding="utf-8") == "my edit"


def test_a_folder_on_a_commit_of_its_own_is_not_moved_away_from_it(
    tmp_path: Path, origin: Path
) -> None:
    install = clone(origin, tmp_path, detached=True)
    (install / "mine.txt").write_text("local work", encoding="utf-8")
    git(install, "add", "mine.txt")
    git(install, "commit", "-q", "-m", "my own commit on a detached head")
    mine = git(install, "rev-parse", "HEAD")
    publish_next(origin)
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH)
    assert refused.value.code == "not_fast_forward" and "--track" in refused.value.message
    assert git(install, "rev-parse", "HEAD") == mine
    moved = update_folder(install / PACKAGE_PATH, track="v1.6.3", discard_local_changes=True)
    assert moved["to"] == "1.6.3"  # only when asked for in so many words


def test_a_folder_ahead_of_the_newest_release_is_not_taken_back(
    tmp_path: Path, origin: Path
) -> None:
    install = clone(origin, tmp_path, detached=False)
    write_release(install, "1.7.0")  # a development version, not tagged
    git(install, "add", "-A")
    git(install, "commit", "-q", "-m", "development 1.7.0")
    git(install, "checkout", "-q", "--detach", "HEAD")
    head = git(install, "rev-parse", "HEAD")
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH)
    assert refused.value.code == "not_fast_forward"
    assert git(install, "rev-parse", "HEAD") == head


# --- any client: the same command, the client's own steps ----------------------------------


def fake_cache(home: Path, program_dir: str, version: str) -> Path:
    cached = home / program_dir / "plugins" / "cache" / "turbo-notify" / "turbo-notify" / version
    write_release(cached, version)
    return cached / PACKAGE_PATH


@pytest.mark.parametrize(
    ("program_dir", "kind", "first"),
    [(".claude", "claude-code", "claude"), (".codex", "codex", "codex")],
)
def test_a_plugin_copy_runs_the_clients_own_update_commands(
    tmp_path: Path, program_dir: str, kind: str, first: str
) -> None:
    home = tmp_path / "home"
    package = fake_cache(home, program_dir, "1.6.1")
    assert install_kind(package, home=home, env={}) == kind
    ran: list[list[str]] = []

    def run(argv: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(argv)
        if len(ran) == 2:
            fake_cache(home, program_dir, "1.6.3")  # the client's second step lays the new copy
        return subprocess.CompletedProcess(argv, 0, "", "")

    result = update_plugin(
        package,
        kind,
        run=run,
        which=lambda name: f"/bin/{name}",
        home=home,
        env={},  # type: ignore[arg-type]
    )
    assert [c[0] for c in ran] == [first, first]
    assert "turbo-notify@turbo-notify" in " ".join(ran[1])
    assert (result["updated"], result["from"], result["to"]) == (True, "1.6.1", "1.6.3")
    assert result["restart"] is (kind == "claude-code")


def test_a_client_that_fails_or_is_not_installed_changes_nothing_and_says_so(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    package = fake_cache(home, ".claude", "1.6.1")
    with pytest.raises(UpdateRefused) as refused:
        update_plugin(package, "claude-code", which=lambda name: None, home=home, env={})  # type: ignore[arg-type]
    assert refused.value.code == "no_harness_program"
    assert "claude plugin update turbo-notify@turbo-notify" in refused.value.message

    def failing(argv: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 1, "", "marketplace unreachable")

    with pytest.raises(UpdateRefused) as refused:
        update_plugin(
            package,
            "claude-code",
            run=failing,
            which=lambda n: "/bin/x",
            home=home,
            env={},  # type: ignore[arg-type]
        )
    assert refused.value.code == "plugin_update_failed"
    assert "marketplace unreachable" in refused.value.message


def test_a_moved_config_folder_is_still_recognised(tmp_path: Path) -> None:
    moved = tmp_path / "elsewhere"
    package = fake_cache(moved.parent, "elsewhere", "1.6.1")
    kind = install_kind(package, home=tmp_path / "no-home", env={"CLAUDE_CONFIG_DIR": str(moved)})
    assert kind == "claude-code"


def test_every_other_client_is_told_its_own_step(tmp_path: Path) -> None:
    desktop = tmp_path / "somewhere" / PACKAGE_PATH
    write_release(tmp_path / "somewhere", "1.6.1")
    assert update_command(desktop) is None  # the notice keeps the client's hint for these
    with pytest.raises(UpdateRefused) as refused:
        update_install(desktop)
    message = refused.value.message
    assert refused.value.code == "not_supported_here"
    for client in ("Claude Desktop", "Antigravity", "npx skills update"):
        assert client in message


def test_the_notice_command_is_the_same_whatever_the_client(tmp_path: Path) -> None:
    home = tmp_path / "home"
    for program_dir in (".claude", ".codex"):
        package = fake_cache(home, program_dir, "1.6.1")
        assert update_command(package, home=home, env={}) is not None


# --- review round 2 ---------------------------------------------------------------------------


def test_an_untracked_file_where_the_release_adds_one_stops_it_before_anything_is_discarded(
    tmp_path: Path, origin: Path
) -> None:
    install = clone(origin, tmp_path, detached=True)
    (origin / "newfile.txt").write_text("from the release", encoding="utf-8")
    git(origin, "add", "-A")
    release(origin, "1.6.3", moving="v1")
    (install / "newfile.txt").write_text("mine, not tracked", encoding="utf-8")
    (install / "notes.txt").write_text("my edit", encoding="utf-8")
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH, discard_local_changes=True)
    assert refused.value.code == "untracked_in_the_way" and "newfile.txt" in refused.value.message
    assert (install / "notes.txt").read_text(
        encoding="utf-8"
    ) == "my edit"  # nothing was thrown away
    (install / "newfile.txt").unlink()
    assert update_folder(install / PACKAGE_PATH, discard_local_changes=True)["to"] == "1.6.3"


def test_a_clone_below_a_folder_named_plugins_is_still_a_git_folder(tmp_path: Path) -> None:
    root = tmp_path / "plugins" / "agent-skills"
    root.mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    release(root, "1.6.1", moving="v1")
    assert checkout_of(root / PACKAGE_PATH) == root.resolve()
    assert install_kind(root / PACKAGE_PATH, home=tmp_path / "h", env={}) == "git"
    cache = tmp_path / "h" / ".claude" / "plugins" / "cache" / "turbo-notify" / "turbo-notify" / "1"
    write_release(cache, "1.6.1")
    (cache / ".git").mkdir()  # a client's own folder stays one, even with a .git inside
    assert checkout_of(cache / PACKAGE_PATH) is None
    assert install_kind(cache / PACKAGE_PATH, home=tmp_path / "h", env={}) == "claude-code"


def test_the_advice_for_other_clients_names_the_gemini_step_too(tmp_path: Path) -> None:
    desktop = tmp_path / "somewhere" / PACKAGE_PATH
    write_release(tmp_path / "somewhere", "1.6.1")
    with pytest.raises(UpdateRefused) as refused:
        update_install(desktop)
    assert "gemini extensions update turbo-notify" in refused.value.message


def test_an_untracked_file_where_the_release_adds_a_folder_of_that_name_stops_it_too(
    tmp_path: Path, origin: Path
) -> None:
    install = clone(origin, tmp_path, detached=True)
    (origin / "docs").mkdir()
    (origin / "docs" / "guide.md").write_text("new", encoding="utf-8")
    release(origin, "1.6.3", moving="v1")
    (install / "docs").write_text("a file of mine called docs", encoding="utf-8")
    with pytest.raises(UpdateRefused) as refused:
        update_folder(install / PACKAGE_PATH)
    assert refused.value.code == "untracked_in_the_way" and "docs" in refused.value.message
