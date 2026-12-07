"""The words for a customer who waits for a person (spec 2026-12-07 natural waiting replies).

Not to be confused with ``waiting.py``, which lists the conversations that are stopped.

Nothing here sends: it chooses text. The rules it keeps:

- a fixed line is never sent twice while it is still among the assistant's last words, so a
  customer who writes again gets the next wording, not the same sentence;
- a customer who only nudges ("?", "any news") is answered by the code with a line that
  acknowledges the wait, whatever the model wrote, because the model cannot know the state of the
  team;
- while a person is awaited, a closing offer of more help is cut from the model's reply;
- the business's usual answer time (``answer-time``), when set, is said in the hand-off and first
  waiting lines.

Standard library only.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

from tn_assist.i18n import Lang, t

#: Waiting lines in the order they are used; the first one not said lately wins.
WAITING_KEYS = ("waiting_default", "waiting_still", "waiting_open")
#: Lines for a customer who nudges.
NUDGE_KEYS = ("waiting_sorry", "waiting_sorry_again", "waiting_sorry_third")
#: Every line that tells a customer a person was called or is awaited.
HAND_OFF_KEYS = ("handoff_default", "handoff_followup", "handoff_quiet", *WAITING_KEYS, *NUDGE_KEYS)
#: The lines that carry the answer time when the business set one.
_WITH_TIME = frozenset({"handoff_default", "waiting_default", "waiting_sorry"})

MIN_HOURS = 2
MAX_HOURS = 72


def answer_time_hours(config: Mapping[str, Any]) -> int:
    """The business's usual answer time in hours, or 0 when none is set."""
    value = config.get("answer_time_hours")
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if MIN_HOURS <= value <= MAX_HOURS else 0


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


_MARKS_ONLY = re.compile(r"^[\s?!.¿¡…]+$")
_NUDGE_WORDS = frozenset(
    {
        # english
        "anyone", "news", "update", "updates", "waiting", "still", "reply", "answer", "respond",
        "there", "status", "progress",
        # portuguese
        "alguem", "novidade", "novidades", "atualizacao", "aguardando", "esperando", "ainda",
        "resposta", "responde", "responder", "cade", "alo", "retorno",
    }
)  # fmt: skip
NUDGE_MAX_WORDS = 5
# Whole messages that nudge on their own, with the marks taken off.
_NUDGE_PHRASES = frozenset(
    {"e entao", "entao", "and then", "hello", "hey", "hi", "oi", "ola", "alo", "anyone there"}
)


def is_nudge(texts: Sequence[str]) -> bool:
    """Every unanswered message only asks whether anything happened: marks alone, or a few words
    with a word of waiting. A real question is never a nudge."""
    if not texts:
        return False
    for text in texts:
        plain = _plain(text).strip()
        if not plain:
            return False
        if _MARKS_ONLY.match(plain):
            continue
        words = re.findall(r"[a-z]+", plain)
        if " ".join(words) in _NUDGE_PHRASES:
            continue
        if not words or len(words) > NUDGE_MAX_WORDS or not _NUDGE_WORDS.intersection(words):
            return False
    return True


# Stems of what a customer says when asking the team for something outside the price list: an
# exception, a waiver, priority, a person. A message with one is a request for the team, not a
# question about the pricing page. Matched on plain (accent-free, lower case) text.
_EXCEPTION_STEMS = (
    "exception", "excecao", "free of charge", "for free", "de graca", "gratuit", "waive",
    "prioriz", "priorit", "urgent", "human", "humano", "instructor", "professor", "student",
    "estudante", "aluno", "afford", "nao posso pagar", "can't pay", "cannot pay", "discount",
    "desconto", "one-time", "uma vez so", "support agent", "atendente", "the team", "a equipe",
)  # fmt: skip


def asks_for_exception(texts: Sequence[str]) -> bool:
    """The customer asks the team for something (an exception, priority, a person) rather than
    what a plan costs."""
    plain = _plain(" ".join(texts))
    return any(stem in plain for stem in _EXCEPTION_STEMS)


# The last sentence of a reply that only offers more help. A question that asks for a detail the
# team needs is not here on purpose: "What is your order number?" stays.
_OFFER = re.compile(
    r"""(?:
        \b(?:is\ there|are\ there|do\ you\ need|would\ you\ like|anything)\b
          .*\b(?:else|more|further)\b
      | \bcan\ i\ (?:help|assist)\b
      | \bmay\ i\ (?:help|assist)\b
      | \bwhile\ you\ (?:wait|are\ waiting)\b
      | \bmore\ (?:questions|doubts)\b
      | \bmais\ (?:alguma|algum)\b
      | \balgo\ mais\b
      | \bposso\ (?:te\ |lhe\ )?ajudar\b
      | \bprecisa\ de\ mais\b
      | \benquanto\ (?:isso|aguarda|espera|voce\ espera|voce\ aguarda)\b
      | \boutra\ duvida\b
    )""",
    re.VERBOSE | re.DOTALL,
)


def strip_closing_offer(reply: str) -> str:
    """``reply`` without a last sentence that only asks whether there is anything else.

    Only a question that ends the reply is ever cut, and only when it reads as an offer of more
    help. Nothing else in the reply is touched; an empty result means the whole reply was the
    offer."""
    text = reply.rstrip()
    if not text.endswith("?"):
        return reply
    cut = max(text.rfind(mark, 0, len(text) - 1) for mark in ".!?\n")
    last = text[cut + 1 :].strip()
    if _OFFER.search(_plain(last)):
        return text[: cut + 1].rstrip()
    return reply


def compose(key: str, lang: Lang, hours: int = 0) -> str:
    """The line for ``key`` in ``lang``, with the answer time after it when it carries one."""
    line = t(key, lang)
    if hours and key in _WITH_TIME:
        line = f"{line} {t('answer_time_line', lang, hours=str(hours))}"
    return line


def said_any(said: str, keys: Sequence[str]) -> bool:
    """One of the lines, in either language and with or without the answer time, is in ``said``."""
    languages: tuple[Lang, Lang] = ("pt", "en")
    return any(t(key, lang) in said for key in keys for lang in languages)


def pick(said: str, lang: Lang, keys: Sequence[str], hours: int = 0) -> str | None:
    """The first line of ``keys`` that is not among the last words said, or ``None`` when every
    wording was used lately (the caller then says nothing rather than repeat itself)."""
    for key in keys:
        if t(key, lang) not in said:
            return compose(key, lang, hours)
    return None


def hand_off(said: str, lang: Lang, *, quiet: bool, hours: int = 0) -> str:
    """The line that calls a person when the model gave no words of its own.

    After a goodbye it asks for nothing. After a hand-off or waiting line was said lately it
    reads as "I passed that on", not as a first contact."""
    if quiet:
        return t("handoff_quiet", lang)
    if said_any(said, HAND_OFF_KEYS):
        if t("handoff_followup", lang) not in said:
            return t("handoff_followup", lang)
        return pick(said, lang, WAITING_KEYS, hours) or t("waiting_open", lang)
    return compose("handoff_default", lang, hours)
