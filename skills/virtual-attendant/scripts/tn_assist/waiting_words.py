"""The words for a customer who waits for a person (spec 2026-12-07 natural waiting replies).

Not to be confused with ``waiting.py``, which lists the conversations that are stopped.

Nothing here sends: it chooses text. The rules it keeps:

- a fixed line is never sent twice while it is still among the assistant's last words, so a
  customer who writes again gets the next wording, not the same sentence;
- a customer who only nudges ("?", "any news"), ten minutes or more after the assistant's last
  words and in Portuguese or English, is answered by the code with a line that acknowledges the
  wait, whatever the model wrote, because the model cannot know the state of the team;
- while a person is awaited, a closing offer of more help is cut from the model's reply;
- the business's usual answer time (``answer-time``), when set, is said once, on the first line
  the helper writes (hand-off, waiting or nudge).

Standard library only.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from functools import lru_cache
from typing import Any

from tn_assist.i18n import STRINGS, Lang, t

#: Waiting lines in the order they are used; the first one not said lately wins.
WAITING_KEYS = ("waiting_default", "waiting_still", "waiting_open")
#: Lines for a customer who nudges.
NUDGE_KEYS = ("waiting_sorry", "waiting_sorry_again", "waiting_sorry_third")
#: Every line that tells a customer a person was called or is awaited.
HAND_OFF_KEYS = ("handoff_default", "handoff_followup", "handoff_quiet", *WAITING_KEYS, *NUDGE_KEYS)
#: The lines that carry the answer time when the business set one.
_WITH_TIME = frozenset(HAND_OFF_KEYS)

MIN_HOURS = 2
MAX_HOURS = 72


def answer_time_hours(config: Mapping[str, Any]) -> int:
    """The business's usual answer time in hours, or 0 when none is set."""
    value = config.get("answer_time_hours")
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if MIN_HOURS <= value <= MAX_HOURS else 0


_APOSTROPHES = {ord(mark): "'" for mark in "\u2019\u2018\u02bc\u0060\u00b4"}


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower().translate(_APOSTROPHES))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize(text: str) -> str:
    """``text`` with typographic apostrophes made straight and white space collapsed, so a line a
    model copied with a curly apostrophe or another line break is still the same line."""
    return " ".join(text.translate(_APOSTROPHES).split())


_MARKS_ONLY = re.compile(r"^[\s?!.¿¡…]+$")
_NUDGE_WORDS = frozenset(
    {
        # english
        "news", "update", "updates", "waiting", "reply", "answer", "anyone", "status", "progress",
        # portuguese
        "novidade", "novidades", "atualizacao", "aguardando", "esperando", "resposta", "retorno",
        "cade", "alguem",
    }
)  # fmt: skip
# Words that may stand beside a nudge word. Every word of a nudge must be in one of the two lists,
# so a real question that happens to hold "still" or "retorno" is never taken for a nudge.
_NUDGE_FILLERS = frozenset(
    {
        "any", "is", "are", "the", "my", "yet", "a", "what", "s", "about", "please", "pls", "still",
        "there", "and", "then", "nothing", "request", "e", "ai", "ja", "tem", "teve", "alguma",
        "algum", "o", "do", "da", "meu", "minha", "pedido", "por", "favor", "entao", "nada",
        "ainda", "alo", "hello", "hey", "hi", "oi", "ola",
    }
)  # fmt: skip
NUDGE_MAX_WORDS = 5
# Whole messages made only of fillers that still nudge, marks taken off.
_NUDGE_PHRASES = frozenset(
    {
        "hello", "hey", "hi", "oi", "ola", "alo", "anyone there", "what about my request",
        "e o meu pedido", "e meu pedido", "and my request",
    }
)  # fmt: skip


def is_nudge(texts: Sequence[str]) -> bool:
    """Every unanswered message only asks whether anything happened: marks alone, or a few words
    all taken from a closed list, with a word of waiting or a known phrase. A real question is
    never a nudge, whatever ordinary word it holds."""
    if not texts:
        return False
    for text in texts:
        plain = _plain(text).strip()
        if not plain:
            return False
        if _MARKS_ONLY.match(plain):
            continue
        words = re.findall(r"[a-z]+", plain)
        if not words or len(words) > NUDGE_MAX_WORDS:
            return False
        if not all(word in _NUDGE_WORDS or word in _NUDGE_FILLERS for word in words):
            return False
        if not _NUDGE_WORDS.intersection(words) and " ".join(words) not in _NUDGE_PHRASES:
            return False
    return True


# Stems of what a customer says when asking the team for something outside the price list: an
# exception, a waiver, priority, a person. A message with one is a request for the team, not a
# question about the pricing page. Matched on plain (accent-free, lower case) text.
_ASK = (
    r"(?:pode|podem|poderia|poderiam|consegue|conseguem|da pra|tem como|teria como)\W+"
    r"(?:me\W+|nos\W+)?"
)
_EXCEPTION_STEMS = re.compile(
    r"(?<![a-z])(?:exception|excecao|waive|prioriz|prioriti[sz]|"
    r"(?:can|could|would|please)\W+(?:you\W+)?(?:\w+\W+){0,3}priority|"
    r"(?:can|could|would)\W+(?:you|i|we)\W+(?:\w+\W+){0,5}(?:for free\b|free of charge)|"
    r"(?:free of charge|for free|de graca)\W+(?:please|pls|por favor)|"
    r"can'?t afford|cannot afford|nao posso pagar|nao tenho como pagar|can'?t pay|cannot pay|"
    r"uma vez so|so uma vez|"
    r"falar com (?:um |uma |o |a )?(?:atendente|humano|pessoa)|"
    r"(?:quero|preciso)\W+(?:de\W+)?(?:um\W+|uma\W+)?(?:humano|pessoa|atendente)|"
    r"(?:speak|talk)\W+(?:with|to)\W+(?:a\W+)?(?:human|person|someone)|need\W+a\W+human|"
    + _ASK
    + r"(?:\w+\W+){0,3}prioridade|"
    + _ASK
    + r"(?:\w+\W+){0,4}de graca|"
    + _ASK
    + r"liberar|"
    + _ASK
    + r"(?:\w+\W+){0,2}so mais um|so mais um\W+\w+\W+(?:gratis|de graca)|"
    r"so desta vez|so dessa vez|"
    r"just this once|just this one|only this one)"
)


def asks_for_exception(texts: Sequence[str]) -> bool:
    """The customer asks the team for something (an exception, priority, a person) rather than
    what a plan costs."""
    return _EXCEPTION_STEMS.search(_plain(" ".join(texts))) is not None


# The last sentence of a reply that only offers more help. It must START with the offer (up to
# three lead words, as in "And is there anything else?"), so a question that asks for a detail the
# team needs ("While you wait, what is your order number?") stays. A tail says the offer is
# general: it ends the sentence, or goes on with an offer of help, or is about the product or the
# business ("anything else about Turbo Notify?"), never about the case ("anything else about the
# box?").
_TAIL_EN = (
    r"(?:\W*$|\W+(?:i|we|that|which|to|for|today)\b|\W+you\W*(?:d|would|need|want|like|wish)\b"
    r"|\W+(?:about|regarding)\W+(?:the\W+|our\W+)?(?:product|service|us@BIZ@)\W*$)"
)
_TAIL_PT = (
    r"(?:\W*$|\W+(?:que\ (?:eu|posso|possa)|que\ (?:voce|vc)\ (?:queira|quer|gostaria)"
    r"|em|para|pra|hoje|por)\b"
    r"|\W+sobre\W+(?:o\W+|a\W+|nosso\W+|nossa\W+)?(?:produto|servico|nos@BIZ@)\W*$)"
)
_OFFER_SHAPE = r"""^\W*(?:\w+\W+){0,3}?(?:
        (?:is\ there|are\ there|do\ you\ need|would\ you\ like|anything)\b
          .*\b(?:else|further)@EN@
      | anything\ more@EN@
      | (?:any\ )?(?:other|more|further)\ questions?\b(?!\s*:)
      | (?:can|may)\ i\ (?:help|assist)(?:\ you)?
          (?:\W*$|\W+(?:with|in)\W+(?:anything|something)\W+(?:else|more)\b)
      | mais\ (?:alguma|algum)\ (?:duvida|pergunta)\b(?!\s*:)
      | (?:alguma\ )?outra\ (?:duvida|pergunta)\b(?!\s*:)
      | mais\ (?:alguma|algum)\ coisa@PT@
      | algo\ mais\ (?:que|em\ que)\b
      | posso\ (?:te\ |lhe\ )?ajudar(?:\W*$|\W+(?:em|com)\W+(?:mais|algo|outra|outro)\b)
      | precisa\ de\ mais\ (?:alguma|algum|nada|ajuda)\b
    )"""


@lru_cache(maxsize=8)
def _offer_pattern(business: str) -> re.Pattern[str]:
    """The pattern of a closing offer; ``business`` (the name the business gives itself) makes
    "anything else about <business>?" an offer too."""
    words = re.findall(r"[a-z0-9]+", _plain(business))
    named = "|" + r"\W+".join(re.escape(word) for word in words) if words else ""
    shape = _OFFER_SHAPE.replace("@EN@", _TAIL_EN).replace("@PT@", _TAIL_PT)
    return re.compile(shape.replace("@BIZ@", named), re.VERBOSE | re.DOTALL)


# A sentence ends at a mark followed by white space, or at a line break: never inside "$12.50".
_BOUNDARY = re.compile(r"[.!?](?=\s)|\n")


def _is_decoration(char: str) -> bool:
    """White space, a symbol (emoji), a format or control character or a combining mark."""
    return (
        char.isspace()
        or unicodedata.category(char)[0] in {"S", "C"}
        or (unicodedata.category(char) == "Mn")
    )


def strip_closing_offer(reply: str, business: str = "") -> str:
    """``reply`` without a last sentence that only asks whether there is anything else.

    Only a question that ends the reply is ever cut, and only when that last sentence opens as an
    offer of more help. Nothing else in the reply is touched; an empty result means the whole
    reply was the offer."""
    text = reply.rstrip()
    end = len(text)
    while end and _is_decoration(text[end - 1]):
        end -= 1  # an emoji or a symbol after the question does not hide the offer
    text = text[:end]
    if not text.endswith("?"):
        return reply
    cut = max((m.start() for m in _BOUNDARY.finditer(text, 0, len(text) - 1)), default=-1)
    last = text[cut + 1 :].strip()
    if _offer_pattern(business).match(_plain(last)):
        return text[: cut + 1].rstrip()
    return reply


#: The line that says nothing else is needed: wrong right after the assistant asked the customer
#: something, because the team still needs the answer.
_CLOSED = frozenset({"waiting_default"})


def asked_something(said_last: str) -> bool:
    """The assistant's last message ends with a question."""
    return said_last.rstrip().endswith("?")


def compose(key: str, lang: Lang, hours: int = 0, said: str = "") -> str:
    """The line for ``key`` in ``lang``, with the answer time after it when it carries one and
    that sentence was not said lately."""
    line = t(key, lang)
    if hours and key in _WITH_TIME:
        stated = t("answer_time_line", lang, hours=str(hours))
        if stated not in normalize(said):
            line = f"{line} {stated}"
    return line


def said_any(said: str, keys: Sequence[str]) -> bool:
    """One of the lines, in either language and with or without the answer time, is in ``said``."""
    languages: tuple[Lang, Lang] = ("pt", "en")
    heard = normalize(said)
    return any(normalize(t(key, lang)) in heard for key in keys for lang in languages)


def pick(
    said: str, lang: Lang, keys: Sequence[str], hours: int = 0, *, open_question: bool = False
) -> str | None:
    """The first line of ``keys`` that is not among the last words said, or ``None`` when every
    wording was used lately (the caller then says nothing rather than repeat itself).

    With ``open_question`` (the assistant just asked the customer something) the lines that say
    nothing else is needed are skipped."""
    for key in keys:
        if open_question and key in _CLOSED:
            continue
        if not said_any(said, (key,)):
            return compose(key, lang, hours, said)
    return None


def hand_off(
    said: str, lang: Lang, *, quiet: bool, hours: int = 0, open_question: bool = False
) -> str:
    """The line that calls a person when the model gave no words of its own.

    After a goodbye it asks for nothing. After a hand-off or waiting line was said lately it
    reads as "I passed that on", not as a first contact."""
    if quiet:
        return compose("handoff_quiet", lang, hours, said)
    if said_any(said, HAND_OFF_KEYS):
        if not said_any(said, ("handoff_followup",)):
            return compose("handoff_followup", lang, hours, said)
        return pick(said, lang, WAITING_KEYS, hours, open_question=open_question) or t(
            "waiting_open", lang
        )
    return compose("handoff_default", lang, hours, said)


def is_fixed_line(text: str) -> bool:
    """``text`` is exactly one of the lines above, in either language, with or without the answer
    time after it: a model that copied a hand-off line did not answer."""
    body = normalize(text)
    languages: tuple[Lang, Lang] = ("pt", "en")
    for lang in languages:
        before, after = STRINGS["answer_time_line"][lang].split("{hours}")
        body = re.sub(rf"\s*{re.escape(before)}\d+{re.escape(after)}$", "", body)
    return any(body == normalize(t(key, lang)) for key in HAND_OFF_KEYS for lang in languages)


def _loose(text: str) -> str:
    """``text`` as a pattern that any white space, a line break included, may separate."""
    return r"\s+".join(re.escape(word) for word in text.split())


def drop_said(reply: str, said: str) -> str:
    """``reply`` without any fixed line (either language, with or without the answer time) that
    is among the words said lately: a model that copied it and added something kept only what
    is new, with its own line breaks. Empty when nothing with a word is left. Unchanged when no
    such line is in it."""
    heard = normalize(said)
    body = reply.translate(_APOSTROPHES)
    changed = False
    languages: tuple[Lang, Lang] = ("pt", "en")
    for lang in languages:
        before, after = STRINGS["answer_time_line"][lang].split("{hours}")
        time_part = rf"(?:\s*{_loose(before)}\s*\d+\s*{_loose(after)})?"
        for key in HAND_OFF_KEYS:
            line = normalize(t(key, lang))
            if line in heard:
                body, count = re.subn(_loose(line) + time_part, "", body, flags=re.IGNORECASE)
                changed = changed or count > 0
    if not changed:
        return reply
    body = re.sub(r"[\"'“”«»]\s*[\"'“”«»]", "", body)  # the quotes of a line that was taken out
    body = re.sub(r"[^.!?\n]*:\s*$", "", body.rstrip())  # a lead-in ("I said:") with nothing after
    for lang in languages:  # the time sentence, said lately, goes with the line it belongs to
        before, after = STRINGS["answer_time_line"][lang].split("{hours}")
        pattern = re.compile(rf"{_loose(before)}\s*\d+\s*{_loose(after)}", re.IGNORECASE)
        body = pattern.sub(lambda m: "" if normalize(m.group(0)) in heard else m.group(0), body)
    body = re.sub(r"[ \t]{2,}", " ", body)
    body = re.sub(r"[ \t]*\n[ \t]*", "\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return body if re.search(r"\w", body) else ""
