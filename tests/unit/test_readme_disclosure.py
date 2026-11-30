"""The public README says what the installed service changes on the person's computer
(spec 2026-11-29, service D1 to D5)."""

from __future__ import annotations

from pathlib import Path

from tn_assist.profiles import KEEP_PREFIXES
from tn_assist.service import _CARRIED_ENV

README = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")


def _section(title: str) -> str:
    return README.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_reach_describes_the_service_and_the_stored_key() -> None:
    reach = _section("What it reaches")
    for expected in (
        "tn_assist service install",
        "~/Library/LaunchAgents",
        "~/.config/systemd/user",
        "only your user can read",
        "tn_assist service uninstall",
    ):
        assert expected in reach, expected


def test_reach_names_every_variable_the_service_carries() -> None:
    reach = _section("What it reaches")
    for prefix in KEEP_PREFIXES:
        assert f"`{prefix}`" in reach, prefix
    for name in _CARRIED_ENV:
        assert f"`{name}`" in reach, name


def test_run_section_agrees_with_the_service() -> None:
    runs = _section("What it runs and what it sends")
    assert "installs nothing" not in runs
    assert "installs no package" in runs
    assert "newest installed copy" in runs
    assert "as a service, from the file written at install" in runs


def test_update_section_says_what_happens_to_a_running_attendant() -> None:
    update = _section("Update")
    assert "service moves to the new version by itself" in update
    assert "stop it and start it again" in update
