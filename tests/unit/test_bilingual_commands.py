"""Portuguese and English are both first class: every command, argument and answer works in each."""

from __future__ import annotations

import json
import re
from pathlib import Path
from string import Formatter

import pytest

from tests.support import factories as f
from tests.unit.test_console import NOW, escalate, run, setup
from tn_assist.commands import _ALIASES, AUTHORIZATION, parse_command
from tn_assist.config import load_config
from tn_assist.console import _DISPLAY
from tn_assist.i18n import STRINGS
from tn_assist.pack import build_pack
from tn_assist.paths import ContactKey
from tn_assist.queue import WorkItem, enqueue
from tn_assist.state import ContactState, load_state

#: Commands a text may show, by language. "confirm" and the aliases are not in the help table.
WORDS = {
    "pt": {pt.split()[0] for pt, _ in _DISPLAY.values()}
    | {"confirmar", "encerrar", "pronto", "publico", "interno"},
    "en": {en.split()[0] for _, en in _DISPLAY.values()}
    | {"confirm", "close", "done", "public", "internal"},
}
_SLASH = re.compile(r"(?<![\w/.:~-])/([a-zà-ú]+)(?![\w/.-])")


def test_every_command_has_a_word_in_each_language() -> None:
    for name in AUTHORIZATION:
        if name in ("confirm", "done", "public", "internal"):
            continue
        assert name in _DISPLAY, name
        for typed in _DISPLAY[name]:
            command = parse_command(f"/{typed} x")
            assert command is not None and command.name == name, typed


@pytest.mark.parametrize(
    ("pt", "en"),
    [
        ("pronto", "done"),
        ("publico", "public"),
        ("interno", "internal"),
        ("confirmar", "confirm"),
        ("encerrar", "close"),
        ("retomar", "resume"),
    ],
)
def test_the_commands_outside_the_help_table_have_both_words(pt: str, en: str) -> None:
    assert _ALIASES[pt] == _ALIASES[en]


def test_texts_only_show_commands_of_their_own_language() -> None:
    wrong = [
        (key, lang, word)
        for key, by_lang in STRINGS.items()
        for lang, text in by_lang.items()
        for word in _SLASH.findall(text)
        if word not in WORDS[lang]
    ]
    assert wrong == []


def test_both_languages_fill_the_same_fields() -> None:
    def fields(text: str) -> set[str]:
        return {name for _, name, _, _ in Formatter().parse(text) if name}

    for key, by_lang in STRINGS.items():
        assert fields(by_lang["pt"]) == fields(by_lang["en"]), key


@pytest.mark.parametrize("lang", ["pt", "en"])
@pytest.mark.parametrize(
    "command", ["/devolver todos", "/handback all", "/encerrar tudo", "/close all"]
)
def test_everyone_works_with_either_words_in_either_language(
    tmp_path: Path, lang: str, command: str
) -> None:
    ws = setup(tmp_path, lang=lang)
    escalate(ws, f.ANA)
    text = run(ws, command).text
    assert load_state(ws, ContactKey.parse(f.ANA)).state is ContactState.ACTIVE
    assert ("Back with the assistant" in text) is (lang == "en")
    assert ("Voltaram ao assistente" in text) is (lang == "pt")


@pytest.mark.parametrize("typed", ["+1 (415) 555-0123", "+44 20 7946 0958", "1-415-555-0123"])
def test_numbers_written_the_english_way_are_understood(tmp_path: Path, typed: str) -> None:
    ws = setup(tmp_path, lang="en")
    number = re.sub(r"\D", "", typed)
    escalate(ws, number)
    run(ws, f"/handback {typed}")
    assert load_state(ws, ContactKey.parse(number)).state is ContactState.ACTIVE


@pytest.mark.parametrize(
    ("word", "mode"),
    [
        ("auto", "auto"),
        ("automatic", "auto"),
        ("automático", "auto"),
        ("assist", "assist"),
        ("assisted", "assist"),
        ("assistido", "assist"),
    ],
)
def test_mode_words(tmp_path: Path, word: str, mode: str) -> None:
    ws = setup(tmp_path, lang="en")
    run(ws, f"/mode {word}")
    assert load_config(ws)["mode"] == mode


@pytest.mark.parametrize(
    ("word", "lang"),
    [("en", "en"), ("english", "en"), ("inglês", "en"), ("pt", "pt"), ("português", "pt")],
)
def test_language_words(tmp_path: Path, word: str, lang: str) -> None:
    ws = setup(tmp_path, lang="pt" if lang == "en" else "en")
    run(ws, f"/lang {word}")
    assert load_config(ws)["lang"] == lang


@pytest.mark.parametrize(
    ("lang", "shown", "hidden"),
    [("pt", "/devolver", "/handback"), ("en", "/handback", "/devolver")],
)
def test_the_console_model_is_given_the_command_in_the_language_of_the_business(
    tmp_path: Path, lang: str, shown: str, hidden: str
) -> None:
    ws = setup(tmp_path, lang=lang)
    escalate(ws, f.ANA, reason="asks for a discount")
    e = f.self_chat_native(text="what is open?")
    from tn_assist.events import parse_events
    from tn_assist.ingest import ingest

    ingest(ws, parse_events(f.payload(e)), NOW)
    item = enqueue(ws, WorkItem.new("attendant", None, (e["id"],), NOW))
    text = build_pack(ws, item, now=NOW, boundary="b0").text
    assert shown in text and hidden not in text
    assert json.dumps(text)  # one plain string
