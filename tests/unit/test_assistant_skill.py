"""The personal assistant skill: its text, its links and the facts it states match the code."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.support import copy_rules
from tn_assist import assistant_text as tx
from tn_assist.assistant import MAX_AUTO_MESSAGES, parse
from tn_assist.cli import _parser as build_parser
from tn_assist.errands import (
    DEADLINE_DEFAULT,
    DEADLINE_MAX,
    DRAFT_TTL,
    FOLLOW_UP_DEFAULT_MINUTES,
    MAX_NUDGES,
    NIGHT_END_HOUR,
    NIGHT_START_HOUR,
    Limits,
)

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "personal-assistant"
CHAT = ROOT / "skills" / "run-whatsapp-errands"
FILES = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md")), CHAT / "SKILL.md"]


def _text(name: str) -> str:
    return (SKILL / name).read_text(encoding="utf-8")


def test_the_skill_has_frontmatter_a_use_and_stays_readable() -> None:
    lines = _text("SKILL.md").splitlines()
    assert lines[0] == "---"
    front = "\n".join(lines[1 : lines.index("---", 1)])
    assert re.search(r"^name: personal-assistant$", front, re.MULTILINE)
    description = re.search(r"^description: (.+)$", front, re.MULTILINE)
    assert description is not None and "WhatsApp" in description.group(1)
    assert "Use when" in description.group(1) and len(description.group(1)) <= 600
    assert len(lines) <= 150


def test_every_reference_is_linked_and_every_link_resolves() -> None:
    skill = _text("SKILL.md")
    for ref in sorted((SKILL / "references").glob("*.md")):
        assert f"references/{ref.name}" in skill, ref.name
    for path in FILES:
        for target in re.findall(
            r"\]\(([^)#]+\.md)(?:#[^)]*)?\)", path.read_text(encoding="utf-8")
        ):
            assert (path.parent / target).exists(), (path.name, target)


def test_the_copy_guards_pass_on_the_text() -> None:
    triples = [(str(p.relative_to(ROOT)), "", p.read_text(encoding="utf-8")) for p in FILES]
    assert copy_rules.scan(triples) == []
    for path in FILES:
        assert not re.search("[–—]", path.read_text(encoding="utf-8")), path.name


def test_the_commands_the_text_cites_exist() -> None:
    parser = build_parser()
    choices = next(a.choices for a in parser._actions if getattr(a, "choices", None))  # noqa: SLF001
    cited = set()
    for path in FILES:
        cited |= set(re.findall(r"tn_assist ([a-z][a-z-]+)", path.read_text(encoding="utf-8")))
    assert cited and cited <= set(choices), cited - set(choices)


def test_the_commands_the_owner_is_told_to_type_are_the_ones_the_helper_runs() -> None:
    console = _text("references/console.md")
    for word in re.findall(r"`/([a-z]+)", console):
        assert parse(f"/{word} 1") is not None, word
    for text in tx.STRINGS.values():
        for lang_text in text.values():
            for word in re.findall(r"(?<![\w/])/([a-z]+)", lang_text):
                if word in {
                    "ok",
                    "send",
                    "cancel",
                    "continue",
                    "errands",
                    "level",
                    "intro",
                    "pause",
                }:
                    assert parse(f"/{word}") is not None or word in {"errands"}, word


def test_the_limits_the_text_states_are_the_limits_the_code_enforces() -> None:
    errands = _text("references/errands.md").lower()
    assert f"at most {Limits.HARD_OPEN} open errands" in errands
    assert f"{Limits.HARD_FIRST} new chats a day" in errands
    assert f"{NIGHT_START_HOUR}:00 and 0{NIGHT_END_HOUR}:00" in errands
    assert f"up to {MAX_AUTO_MESSAGES} messages" in errands
    assert "at most 30 days, 7 by default" in errands
    assert DEADLINE_DEFAULT.days == 7 and DEADLINE_MAX.days == 30
    assert f"{FOLLOW_UP_DEFAULT_MINUTES // 60} hours by default" in errands
    assert f"at most {'two' if MAX_NUDGES == 2 else MAX_NUDGES} reminders" in errands
    assert f"expires after {DRAFT_TTL.total_seconds() // 3600:.0f} hours" in errands
    setup = _text("references/setup.md")
    assert (
        f"at most {Limits.HARD_OPEN} open errands and {Limits.HARD_FIRST} new chats a day" in setup
    )


def test_the_chat_skill_stays_short_and_says_what_a_chat_cannot_do() -> None:
    text = (CHAT / "SKILL.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 40
    for needle in ("cannot wait for the answer", "personal assistant skill", "never claims to be"):
        assert needle in text, needle


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_text_offers_a_plan(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"\b(?:upgrad\w*|subscri\w*)\b", text, re.IGNORECASE)
