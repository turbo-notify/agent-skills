"""What a model decision is allowed to cause.

A model returns text; this module turns it into actions that trusted code carries out. It parses
strictly (unknown keys are refused), keeps the conversation state machine, enforces the caps and
the hand-off rules, and never lets a decision skip the guard that runs before anything is sent.
"""

from __future__ import annotations

import difflib
import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Union

from tn_assist import waiting_words as wait_words
from tn_assist.chat_text import for_whatsapp
from tn_assist.closing import (
    closes_conversation,
    plainly_not_asking,
    said_goodbye,
)
from tn_assist.config import (
    load_config,
    own_platform,
)
from tn_assist.egress import (
    check_egress,
    talks_about_price,
)
from tn_assist.guidance import current, keep
from tn_assist.i18n import STRINGS, Lang, t
from tn_assist.memory import (
    AUTO_RESUME_MIN_MINUTES,
    Card,
    Fact,
    Policy,
    append_line,
    read_lines,
    withdraw_line,
    write_episode,
)
from tn_assist.paths import ContactKey, InvalidContactKey, Workspace
from tn_assist.queue import (
    AGAIN,
    WorkItem,
    drop_outbox_for,
    enqueue,
)
from tn_assist.sanitize import clean_fact_value, clean_summary
from tn_assist.state import ContactState, load_state, save_state
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import parse_iso, utc_iso

Role = Literal["contact", "admin", "attendant"]
Mode = Literal["auto", "assist"]
MAX_REPLY_CHARS = 4000
_FACT_KEY = re.compile(r"^[a-z0-9_]{1,40}$")
_LANG = re.compile(r"^([a-z]{2,3})(-[A-Za-z]{2,4})?$", re.IGNORECASE)
#: What a model writes when it names the language instead of giving its code.
_LANGUAGE_NAMES = {
    "english": "en", "ingles": "en", "portuguese": "pt", "portugues": "pt", "spanish": "es",
    "espanol": "es", "espanhol": "es", "french": "fr", "frances": "fr", "francais": "fr",
    "italian": "it", "italiano": "it", "german": "de", "alemao": "de", "deutsch": "de",
}  # fmt: skip
_CONTACT_KEYS = frozenset(
    {
        "reply",
        "facts",
        "escalate",
        "language",
        "state",
        "quote",
        "no_reply_needed",
        "about_plans",  # asked for only on the platform's own attendant
        "about_retention",  # the same
        "read_pages",  # offered only when the business allowed pages of its site
    }
)
_MESSAGE_ID = re.compile(r"^msg_[0-9a-f]{32}$")
_CONSOLE_KEYS = frozenset({"reply", "command", "drafts", "read_pages", "remember"})
#: A draft is a chat message a person reads whole before sending it.
MAX_DRAFT_CHARS = 1500
#: The longest text WhatsApp accepts in a message that carries a button.
BUTTON_BODY_MAX = 1024
MAX_DRAFTS = 5
_BAD_DRAFT = (
    f'"drafts" must be a list of at most {MAX_DRAFTS} objects with exactly "to" (the number) and '
    f'"text" (1 to {MAX_DRAFT_CHARS} characters)'
)
_URGENCY = ("low", "normal", "high")
_BAD_FACT = (
    'a fact had a "key" that is not lowercase letters, digits and underscores, '
    'or a "value" that is not text'
)
LOOP_MIN_CHARS = 12
LOOP_SIMILARITY = 0.95
#: Messages older than this are history: resuming does not answer them out of the blue.
LEFT_UNANSWERED_WINDOW = timedelta(hours=24)
#: How often the people who were called hear that the customer wrote again.
WAITING_TELL_EVERY = timedelta(minutes=10)
#: How far back a fixed line counts as already said.
RECENT_SAID = 12
_PERSON_ROLES = ("attendant", "attendant_native")
LOOP_WINDOW = timedelta(minutes=10)
#: A chat is a stretch of conversation. After this long without an answer from the assistant, the
#: next answer opens a new chat and says again that it comes from an AI.
CHAT_WINDOW = timedelta(hours=24)


class InvalidDecision(ValueError):
    """The model's answer is not an acceptable decision.

    The message says which rule the answer broke and finishes the sentence "it was refused
    because ...". It is written here, from fixed words: it is shown to the model on the second try
    and kept in the log, so it never carries the customer's text or the model's own.
    """


@dataclass(frozen=True)
class Escalation:
    reason: str
    summary: str
    urgency: str


@dataclass(frozen=True)
class DecisionFact:
    key: str
    value: str


@dataclass(frozen=True)
class ProposedDraft:
    """A message the console model wrote for a customer. Only a person sends it."""

    to: str
    text: str


@dataclass(frozen=True)
class Remember:
    """Something the console model proposes to keep. A person confirms it with a command."""

    topic: str
    text: str
    visibility: str = "internal"


@dataclass(frozen=True)
class Decision:
    reply: str | None = None
    facts: tuple[DecisionFact, ...] = ()
    escalate: Escalation | None = None
    language: str | None = None
    state: str | None = None
    command: str | None = None
    quote: str | None = None
    drafts: tuple[ProposedDraft, ...] = ()
    #: The model says the customer only closed the conversation. Honoured only behind
    #: ``closing.closes_conversation``; without it, a reply of null still hands the customer over.
    no_reply_needed: bool = False
    #: The platform's own attendant only: the model says whether this is about price or plans.
    about_plans: bool | None = None
    #: The same attendant: the customer only asks how long message text is kept.
    about_retention: bool = False
    #: Console only: pages of the allowed list to read before answering, and what to keep.
    read_pages: tuple[str, ...] = ()
    remember: tuple[Remember, ...] = ()


@dataclass(frozen=True)
class Reply:
    """A normal message to the customer. ``quote_message_id`` is an EARLIER message, if any."""

    contact: str
    quote_message_id: str | None
    text: str
    idempotency_key: str


@dataclass(frozen=True)
class Draft:
    number: int
    contact: str
    text: str
    event_id: str
    quote_message_id: str | None


@dataclass(frozen=True)
class NotifyAdmins:
    text: str
    #: The conversation this notice asks to hand back: delivery adds the button for it.
    resume: str | None = None


@dataclass(frozen=True)
class NotifySelfChat:
    text: str
    resume: str | None = None


@dataclass(frozen=True)
class Say:
    """An answer to one person who is using the console. ``to`` is a number or ``"self"``.

    ``thread`` names the console chat that must keep these words once they have really left
    (``admin``, ``attendant`` or ``owner``); ``kept`` is the part of ``text`` that belongs to the
    conversation when the message also carries notices that code prints (``None``: all of it).
    A fixed-template answer (a command's result, a status, a failure notice) leaves ``thread``
    empty: the person can ask for it again and it would only crowd the window.
    """

    to: str
    text: str
    thread: str | None = None
    kept: str | None = None
    #: The console proposal this message asks about: a yes counts only after it has arrived.
    arms: str | None = None
    #: The one conversation this answer offers to hand back.
    resume: str | None = None


@dataclass(frozen=True)
class Silent:
    """A turn that was handled by saying nothing: the customer only closed the conversation."""

    contact: str


@dataclass(frozen=True)
class ErrandSend:
    """A message of the personal assistant to the counterpart of an errand.

    Delivered only if, at the moment of sending, the errand is still open and ``to`` is its
    counterpart (``assistant.guard_delivery``). ``not_before`` holds it, for example until morning.
    """

    errand_id: str
    to: str
    text: str
    kind: str  # first | reply | nudge | thanks
    idempotency_key: str
    quote_message_id: str | None = None
    not_before: str | None = None


Action = Union[Reply, Draft, NotifyAdmins, NotifySelfChat, Say, Silent, ErrandSend]
Guard = Callable[[Action], Action]


#: What a corrected answer to a customer may change: how it is said, never what is done.
_REWORDED = frozenset({"reply", "language"})


def _extract_json(raw: str) -> Any:
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise InvalidDecision("it had no JSON object in it")
        text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise InvalidDecision("it was not valid JSON") from error


def _corrected_reply(raw: str) -> Any:
    """The second of two answers to a customer, when only the wording of the reply changed.

    A model that notices a slip writes its answer again ("wait, they wrote in English"). The first
    answer still decides everything else: if the two differ in who is called, what is remembered
    or the state of the conversation, ``None``, and the turn is asked again. ``None`` too unless
    the output starts and ends with a whole object.
    """
    decoder = json.JSONDecoder()
    text = raw.strip()
    try:
        first, end = decoder.raw_decode(text)
        second, stop = decoder.raw_decode(text, text.index("{", end))
    except ValueError:  # no second object, or one that was cut
        return None
    if stop != len(text) or not isinstance(first, dict):
        return None
    same = {k: v for k, v in first.items() if k not in _REWORDED}
    return second if same == {k: v for k, v in second.items() if k not in _REWORDED} else None


def _text(value: Any, name: str, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit:
        raise InvalidDecision(f'"{name}" must be text of at most {limit} characters, or null')
    return value


def _language(value: Any) -> str | None:
    """The language code of a decision, or ``None``.

    The field only chooses the language of the AI line and is stored for the administrators, so a
    value that cannot be read must not cost the customer their answer (the same rule as ``quote``).
    A code is kept (``pt``, ``pt-BR``), a language name is read as its code, and anything else is
    dropped: free text is never stored.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = _LANG.match(text)
    if match:
        return match.group(1).lower() + (match.group(2) or "")
    folded = unicodedata.normalize("NFKD", text.lower())
    word = "".join(ch for ch in folded if not unicodedata.combining(ch)).split()[:1]
    return _LANGUAGE_NAMES.get(word[0].strip(".,;:()") if word else "")


def _proposed_drafts(raw: Any) -> tuple[ProposedDraft, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) > MAX_DRAFTS:
        raise InvalidDecision(_BAD_DRAFT)
    drafts = []
    for entry in raw:
        if not isinstance(entry, dict) or set(entry) != {"to", "text"}:
            raise InvalidDecision(_BAD_DRAFT)
        to, text = entry["to"], entry["text"]
        if not isinstance(to, str) or not isinstance(text, str):
            raise InvalidDecision(_BAD_DRAFT)
        if not text.strip() or len(text) > MAX_DRAFT_CHARS or len(to) > 40:
            raise InvalidDecision(_BAD_DRAFT)
        drafts.append(ProposedDraft(to, text.strip()))
    return tuple(drafts)


MAX_WANTED_PAGES = 3
MAX_PROPOSED_NOTES = 3
_NOTE_VISIBILITY = ("public", "internal")


def _wanted_pages(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and len(v) <= 300 for v in value):
        raise InvalidDecision('"read_pages" must be a list of page addresses from the list')
    return tuple(value[:MAX_WANTED_PAGES])


def _proposed_notes(value: Any) -> tuple[Remember, ...]:
    if value is None:
        return ()
    shape = '"remember" must be a list of objects with "topic", "text" and optional "visibility"'
    if not isinstance(value, list) or len(value) > MAX_PROPOSED_NOTES:
        raise InvalidDecision(f"{shape}, at most {MAX_PROPOSED_NOTES}")
    notes = []
    for entry in value:
        if not isinstance(entry, dict) or not {"topic", "text"} <= set(entry) <= {
            "topic",
            "text",
            "visibility",
        }:
            raise InvalidDecision(shape)
        topic = _text(entry["topic"], "topic", 60)
        text = _text(entry["text"], "text", 600)
        visibility = entry.get("visibility") or "internal"
        if not topic or not text or visibility not in _NOTE_VISIBILITY:
            raise InvalidDecision(shape)
        notes.append(Remember(clean_fact_value(topic, 60), clean_fact_value(text, 600), visibility))
    return tuple(note for note in notes if note.topic and note.text)


def parse_decision(role: Role, raw: str) -> Decision:
    data = _corrected_reply(raw) if role == "contact" else None
    if data is None:
        data = _extract_json(raw)
    if not isinstance(data, dict):
        raise InvalidDecision("it was not a single JSON object")
    allowed = _CONTACT_KEYS if role == "contact" else _CONSOLE_KEYS
    if set(data) - allowed:
        # the field names the model used are not repeated: only the ones that are allowed
        raise InvalidDecision(
            "it had a field that is not in the format (the fields are "
            + ", ".join(sorted(allowed))
            + ")"
        )
    reply = _text(data.get("reply"), "reply", MAX_REPLY_CHARS)
    if role != "contact":
        reply = reply if reply and reply.strip() else None
        return Decision(
            reply=reply,
            command=_text(data.get("command"), "command", 500),
            drafts=_proposed_drafts(data.get("drafts")),
            read_pages=_wanted_pages(data.get("read_pages")),
            remember=_proposed_notes(data.get("remember")),
        )
    facts_raw = data.get("facts", [])
    if not isinstance(facts_raw, list):
        raise InvalidDecision('"facts" must be a list')
    facts = []
    for entry in facts_raw:
        if not isinstance(entry, dict) or set(entry) != {"key", "value"}:
            raise InvalidDecision('each item of "facts" must have exactly a "key" and a "value"')
        key, value = entry["key"], entry["value"]
        if not isinstance(key, str) or not _FACT_KEY.match(key) or not isinstance(value, str):
            raise InvalidDecision(_BAD_FACT)
        if key.startswith("note_"):
            continue  # notes are the team's: a customer's words must not pose as one
        facts.append(DecisionFact(key, clean_fact_value(value)))
    escalation = None
    if data.get("escalate") is not None:
        raw_esc = data["escalate"]
        if not isinstance(raw_esc, dict) or set(raw_esc) != {"reason", "summary", "urgency"}:
            raise InvalidDecision(
                '"escalate" must be null or an object with exactly "reason", "summary" and '
                '"urgency"'
            )
        urgency = raw_esc["urgency"]
        if urgency not in _URGENCY:
            raise InvalidDecision('"urgency" must be "low", "normal" or "high"')
        escalation = Escalation(
            _text(raw_esc["reason"], "reason", 300) or "",
            _text(raw_esc["summary"], "summary", 600) or "",
            urgency,
        )
    language = _language(data.get("language"))
    state = data.get("state")
    if state not in (None, "do_not_contact"):
        raise InvalidDecision('"state" must be null or "do_not_contact"')
    quote = data.get("quote")
    if not isinstance(quote, str) or not _MESSAGE_ID.match(quote):
        quote = None  # a quote is a nicety: a bad id means a plain message, not a failed turn
    silent = data.get("no_reply_needed")
    if silent is not None and not isinstance(silent, bool):
        raise InvalidDecision('"no_reply_needed" must be true, false or null')
    if reply is not None and not reply.strip():
        reply = None  # an empty reply is no reply: silence is only ever asked for in words
    about = data.get("about_plans")
    return Decision(
        reply,
        tuple(facts),
        escalation,
        language,
        state,
        quote=quote,
        no_reply_needed=bool(silent),
        about_plans=about if isinstance(about, bool) else None,
        about_retention=data.get("about_retention") is True,
        read_pages=_wanted_pages(data.get("read_pages")),
    )


@dataclass(frozen=True)
class Compaction:
    summary: str
    facts: tuple[DecisionFact, ...]


def parse_compaction(raw: str) -> Compaction:
    data = _extract_json(raw)
    if not isinstance(data, dict) or set(data) - {"summary", "facts"} or "summary" not in data:
        raise InvalidDecision('it must be an object with a "summary" and, optionally, "facts"')
    summary = _text(data["summary"], "summary", 2000)
    if not summary or not summary.strip():
        raise InvalidDecision("the summary was empty")
    facts_raw = data.get("facts", [])
    if not isinstance(facts_raw, list):
        raise InvalidDecision('"facts" must be a list')
    facts = []
    for entry in facts_raw:
        if not isinstance(entry, dict) or set(entry) != {"key", "value"}:
            raise InvalidDecision('each item of "facts" must have exactly a "key" and a "value"')
        key, value = entry["key"], entry["value"]
        if not isinstance(key, str) or not _FACT_KEY.match(key) or not isinstance(value, str):
            raise InvalidDecision(_BAD_FACT)
        if key.startswith("note_"):
            continue
        facts.append(DecisionFact(key, clean_fact_value(value)))
    cleaned = clean_summary(summary)
    if not cleaned:
        raise InvalidDecision("the summary was empty")
    return Compaction(cleaned, tuple(facts))


def apply_compaction(ws: Workspace, item: WorkItem, compaction: Compaction, now: datetime) -> Path:
    assert item.contact is not None
    key = ContactKey.parse(item.contact)
    path = write_episode(
        ws, key, compaction.summary, covers=(item.event_ids[0], item.event_ids[-1]), now=now
    )
    if compaction.facts:
        card = Card.load(ws, key)
        card.merge([Fact(f.key, f.value, "inferred", utc_iso(now)) for f in compaction.facts])
        card.save()
    return path


# --- drafts -----------------------------------------------------------------------------


def _drafts_path(ws: Workspace) -> Path:
    return ws.path("drafts.json")


def list_drafts(ws: Workspace) -> list[dict[str, Any]]:
    data = read_json(_drafts_path(ws), {})
    return list(data.get("drafts", [])) if isinstance(data, dict) else []


def _add_draft(
    ws: Workspace,
    contact: str,
    text: str,
    event_id: str,
    quote_message_id: str | None,
    now: datetime,
    *,
    blocked: bool = False,
    closes: bool = False,
    after: str | None = None,
) -> Draft:
    data = read_json(_drafts_path(ws), {})
    data = data if isinstance(data, dict) else {}
    number = int(data.get("next", 1))
    drafts = list(data.get("drafts", []))
    drafts.append(
        {
            "n": number,
            "contact": contact,
            "text": text,
            "event_id": event_id,
            "quote_message_id": quote_message_id,
            "created_at": utc_iso(now),
            "blocked": blocked,
            "closes": closes,
            "after": after,
        }
    )
    write_json_atomic(_drafts_path(ws), {"next": number + 1, "drafts": drafts})
    return Draft(number, contact, text, event_id, quote_message_id)


def drop_console_drafts(ws: Workspace, contact: str) -> None:
    """A console draft was written for one moment of a conversation and does not outlive it."""
    data = read_json(_drafts_path(ws), {})
    if isinstance(data, dict) and data.get("drafts"):
        data["drafts"] = [
            d for d in data["drafts"] if not (d.get("contact") == contact and d.get("closes"))
        ]
        write_json_atomic(_drafts_path(ws), data)


def last_customer_message(ws: Workspace, key: ContactKey) -> str | None:
    """The id of the newest thing the customer wrote."""
    lines = [ln for ln in read_lines(ws, key) if ln.role == "contact" and ln.kind == "message"]
    return lines[-1].event_id if lines else None


def add_console_draft(
    ws: Workspace, key: ContactKey, text: str, event_id: str, now: datetime
) -> Draft:
    """The draft a person asked the console for. It replaces an older one of the same customer,
    and sending it closes a conversation that waits for a person."""
    drop_drafts_for(ws, str(key))
    return _add_draft(
        ws, str(key), text, event_id, None, now, closes=True, after=last_customer_message(ws, key)
    )


def pop_draft(ws: Workspace, number: int) -> dict[str, Any] | None:
    data = read_json(_drafts_path(ws), {})
    drafts = list(data.get("drafts", [])) if isinstance(data, dict) else []
    found: dict[str, Any] | None = next((d for d in drafts if d["n"] == number), None)
    if found is None:
        return None
    rest = [d for d in drafts if d["n"] != number]
    write_json_atomic(_drafts_path(ws), {"next": data.get("next", number + 1), "drafts": rest})
    return found


# --- escalations ------------------------------------------------------------------------


def _escalation_path(ws: Workspace, key: ContactKey) -> Path:
    return ws.path("escalations", f"{key}.json")


def open_escalations(ws: Workspace) -> list[dict[str, Any]]:
    directory = ws.path("escalations")
    if not directory.is_dir():
        return []
    rows = [read_json(p, None) for p in sorted(directory.glob("*.json"))]
    return sorted([r for r in rows if isinstance(r, dict)], key=lambda r: r["opened_at"])


def _lang(ws: Workspace) -> Literal["pt", "en"]:
    return "en" if load_config(ws).get("lang") == "en" else "pt"


def customer_lang(ws: Workspace, key: ContactKey) -> Literal["pt", "en"]:
    """The language for a text the helper writes to this customer.

    The model reports the language of each reply and trusted code keeps it. The AI line, and a
    hand-off or an opt-out confirmation the model left out, follow it, so an English customer of a
    Portuguese business is not answered in Portuguese. A customer whose language is neither gets
    the language of the workspace.
    """
    spoken = (load_state(ws, key).language or "").lower()
    if spoken.startswith("pt"):
        return "pt"
    if spoken.startswith("en"):
        return "en"
    return _lang(ws)


def display_name(ws: Workspace, key: ContactKey) -> str:
    fact = Card.load(ws, key).get("name")
    return fact.value if fact else str(key)


def _last_inbound(ws: Workspace, key: ContactKey) -> str:
    """The customer's last message as a person can read it: never an empty line."""
    lines = [ln for ln in read_lines(ws, key) if ln.role == "contact" and ln.kind == "message"]
    if not lines:
        return ""
    last = lines[-1]
    text = last.text.strip()
    if last.type != "text" and (not text or _PLATFORM_LABEL.fullmatch(text)):
        known = f"media_{last.type}"
        return t(known if known in STRINGS else "media_other", _lang(ws))
    return last.text[:200].replace("\n", " ")


#: What the platform shows for a message with no text of its own, such as "[Image]".
_PLATFORM_LABEL = re.compile(r"\[[^\]\n]{0,40}\]")


def _notices(text: str, resume: ContactKey | None = None) -> list[Action]:
    back = str(resume) if resume else None
    return [NotifyAdmins(text, back), NotifySelfChat(text, back)]


def _fit_button(build: Callable[[str], str], summary: str) -> str:
    """A notice that must stay short enough for its button gives up part of the summary."""
    text = build(summary)
    over = len(text) - BUTTON_BODY_MAX
    return text if over <= 0 else build(summary[: max(0, len(summary) - over - 1)] + "…")


# --- state machine ----------------------------------------------------------------------


class OptedOut(Exception):
    """The customer asked not to be contacted; only an explicit override may change that."""


def drop_drafts_for(ws: Workspace, contact: str) -> None:
    data = read_json(_drafts_path(ws), {})
    if isinstance(data, dict) and data.get("drafts"):
        data["drafts"] = [d for d in data["drafts"] if d.get("contact") != contact]
        write_json_atomic(_drafts_path(ws), data)


def still_serving(ws: Workspace, key: ContactKey) -> bool:
    """A person was called and has not spoken yet: the assistant stays with the customer."""
    record = load_state(ws, key)
    if record.state is not ContactState.HANDOFF or not record.since:
        return False
    since = parse_iso(record.since)
    return not any(
        line.role in _PERSON_ROLES and parse_iso(line.at) >= since for line in read_lines(ws, key)
    )


def answerable(ws: Workspace, key: ContactKey) -> bool:
    """Whether a customer's message gets a turn of the model."""
    if load_config(ws).get("paused"):
        return False
    return load_state(ws, key).state is ContactState.ACTIVE or still_serving(ws, key)


def _answer_what_was_left(ws: Workspace, key: ContactKey, now: datetime) -> bool:
    """Queue a turn for the customer's messages nobody answered, if they are recent."""
    left: list[str] = []
    spoken = sorted((ln for ln in read_lines(ws, key) if ln.kind == "message"), key=lambda x: x.at)
    for line in reversed(spoken):
        if line.role != "contact" or now - parse_iso(line.at) > LEFT_UNANSWERED_WINDOW:
            break
        left.append(line.event_id)
    if not left or load_config(ws).get("paused"):
        return False
    item = WorkItem.new("contact", str(key), tuple(reversed(left)), now)
    drop_drafts_for(ws, str(key))  # a draft from before must not go out beside the new answer
    # a new answer to an old message: its own identity, the same across retries of this turn
    enqueue(ws, replace(item, id=f"{item.id}{AGAIN}{int(now.timestamp())}"))
    return True


def resume_contact(
    ws: Workspace, key: ContactKey, *, by: str, now: datetime, override_opt_out: bool = False
) -> bool:
    """Give a conversation back to the assistant. ``True`` when what was left will be answered."""
    opted_out = load_state(ws, key).state is ContactState.DO_NOT_CONTACT
    if opted_out and not override_opt_out:
        raise OptedOut(str(key))
    keep(ws, key, "", by=by, now=now)
    record = replace(
        load_state(ws, key),
        state=ContactState.ACTIVE,
        reason=None,
        human_takeover=False,
        since=utc_iso(now),
    )
    save_state(ws, key, record)
    drop_console_drafts(ws, str(key))
    path = _escalation_path(ws, key)
    if path.exists():
        path.unlink()
    # who had asked to stop is not written to again until they write
    return not opted_out and _answer_what_was_left(ws, key, now)


def _tell_waiting(
    ws: Workspace, key: ContactKey, said: str, now: datetime, *, capped: bool = False
) -> list[Action]:
    """The people who were called learn that the customer wrote again, not at every message, and
    once that the reply limit now leaves the customer without an answer."""
    row = read_json(_escalation_path(ws, key), None)
    if not isinstance(row, dict):
        return []
    told = row.get("last_told_at")
    first_capped = capped and not row.get("told_capped")
    if not first_capped and told and now - parse_iso(told) < WAITING_TELL_EVERY:
        return []
    row["told_capped"] = capped
    row["last_told_at"] = utc_iso(now)
    write_json_atomic(_escalation_path(ws, key), row)
    lang, name, last = _lang(ws), display_name(ws, key), _last_inbound(ws, key)

    def notice(wrote: str, reply: str) -> str:
        return t(
            "waiting_wrote",
            lang,
            name=name,
            number=str(key),
            last=wrote,
            reply=reply,
        )

    reply = said or t("waiting_nothing", lang)
    text = _fit_button(lambda shorter: notice(last, shorter), reply)
    if len(text) > BUTTON_BODY_MAX:  # a very long message gives way too
        text = _fit_button(lambda shorter: notice(shorter, "…"), last)
    return _notices(text, key)


def _last_said(ws: Workspace, key: ContactKey) -> str:
    for line in reversed(read_lines(ws, key)):
        if line.role == "assistant" and line.kind == "message":
            return line.text
    return ""


def _asked_lately(ws: Workspace, key: ContactKey) -> bool:
    """The assistant's last own words (fixed waiting lines skipped) end with a question."""
    for line in reversed(read_lines(ws, key)):
        if line.role == "assistant" and line.kind == "message":
            if wait_words.is_fixed_line(line.text):
                continue
            return wait_words.asked_something(line.text)
    return False


#: How long after the assistant's last words a "?" counts as a customer who waits for news: sooner
#: than that it is a reply to what was just said, and the model answers it.
NUDGE_AFTER = timedelta(minutes=10)


def _since_last_said(ws: Workspace, key: ContactKey, item: WorkItem, now: datetime) -> timedelta:
    """How long the customer waited after the assistant's last words, up to when they wrote (not
    to when the runner got to it: an asleep Mac or a retry must not turn an answer to the
    assistant's own question into a nudge). A long time when the assistant never wrote."""
    lines = read_lines(ws, key)
    wanted = set(item.event_ids)
    wrote = min(
        (
            parse_iso(ln.at)
            for ln in lines
            if ln.event_id in wanted and ln.role == "contact" and ln.at
        ),
        default=now,
    )
    for line in reversed(lines):
        if line.role == "assistant" and line.kind == "message" and line.at:
            said_at = parse_iso(line.at)
            if said_at <= wrote:
                return wrote - said_at
    return timedelta(days=1)


def _waiting_words(
    ws: Workspace, key: ContactKey, item: WorkItem, decision: Decision, lang: Lang, now: datetime
) -> str:
    """What the customer who waits for a person is told (spec 2026-12-07 natural waiting replies).

    A nudge ("?") is answered by the code, whatever the model wrote: the model cannot know the
    state of the team. Otherwise the model's own words stay, minus a closing offer of more help;
    when it wrote nothing, or only a hand-off line, the next waiting wording not said lately
    takes its place."""
    said = _said_lately(ws, key)
    hours = wait_words.answer_time_hours(load_config(ws))
    open_q = _asked_lately(ws, key)
    spoken = (load_state(ws, key).language or "").lower()
    lines_exist = not spoken or spoken.startswith(("pt", "en"))  # the fixed lines are pt and en
    if (
        lines_exist
        and _since_last_said(ws, key, item, now) >= NUDGE_AFTER
        and wait_words.is_nudge(_turn_texts(ws, key, item))
    ):
        return wait_words.pick(said, lang, wait_words.NUDGE_KEYS, hours, open_question=open_q) or ""
    reply = decision.reply
    business = str(load_config(ws).get("business_name") or "")
    if reply is not None:
        reply = wait_words.strip_closing_offer(reply, business).strip() or None
    if reply is not None:
        reply = wait_words.drop_said(reply, said).strip() or None
    if reply is not None:  # an offer that was only last once the copied line was gone
        reply = wait_words.strip_closing_offer(reply, business).strip() or None
    if reply is not None and wait_words.is_fixed_line(reply):
        reply = None
    if reply is None:
        return (
            wait_words.pick(said, lang, wait_words.WAITING_KEYS, hours, open_question=open_q) or ""
        )
    return reply


def _keep_serving(
    ws: Workspace,
    key: ContactKey,
    ctx: _Context,
    decision: Decision,
    now: datetime,
    mode: Mode,
    item: WorkItem,
) -> list[Action]:
    """A turn while a person is awaited: answer, add no second call, say who wrote."""
    lang = customer_lang(ws, key)
    reply = _waiting_words(ws, key, item, decision, lang, now)
    if wait_words.normalize(reply) == wait_words.normalize(_last_said(ws, key)):
        reply = ""  # the same sentence twice is a machine talking
    if reply:
        ctx.say(reply)
    lang_team = _lang(ws)
    if ctx.blocked:
        told = t("reply_blocked_waiting", lang_team, why=ctx.why)
        return ctx.out + _tell_waiting(ws, key, told, now)
    _remember(ws, key, decision, now)
    if reply and mode == "auto":
        _count_reply(ws, key, now)
    # 8: a draft is not an answer the customer got
    told = reply if mode == "auto" or not reply else t("waiting_drafted", lang_team, text=reply)
    return ctx.out + _tell_waiting(ws, key, told, now)


def _recent(stamps: list[str], now: datetime, window: timedelta) -> int:
    return sum(1 for s in stamps if now - parse_iso(s) < window)


def _resumed_at(ws: Workspace, key: ContactKey) -> datetime | None:
    """When an active conversation was last given back: what came before is not held against it."""
    record = load_state(ws, key)
    if record.state is not ContactState.ACTIVE or not record.since:
        return None
    return parse_iso(record.since)


def _looks_like_loop(ws: Workspace, key: ContactKey) -> bool:
    since = _resumed_at(ws, key)
    lines = [
        ln
        for ln in read_lines(ws, key)
        if ln.role == "contact"
        and ln.kind == "message"
        and (since is None or not ln.at or parse_iso(ln.at) > since)
    ]
    if len(lines) < 2:
        return False
    a, b = lines[-2], lines[-1]
    norm = [re.sub(r"\W+", " ", ln.text.lower()).strip() for ln in (a, b)]
    if min(len(n) for n in norm) < LOOP_MIN_CHARS:
        return False
    try:
        close = abs(parse_iso(b.at) - parse_iso(a.at)) <= LOOP_WINDOW
    except ValueError:
        close = True
    return close and difflib.SequenceMatcher(None, norm[0], norm[1]).ratio() >= LOOP_SIMILARITY


def _pause(
    ws: Workspace, key: ContactKey, reason_key: str, now: datetime, record: Any
) -> list[Action]:
    lang = _lang(ws)
    save_state(
        ws, key, replace(record, state=ContactState.PAUSED, reason=reason_key, since=utc_iso(now))
    )
    return _notices(
        t("contact_paused", lang, number=str(key), reason=t(f"reason_{reason_key}", lang)), key
    )


def _open_escalation(
    ws: Workspace, key: ContactKey, esc: Escalation, now: datetime, record: Any
) -> list[Action]:
    lang = _lang(ws)
    drop_console_drafts(ws, str(key))
    save_state(
        ws, key, replace(record, state=ContactState.HANDOFF, reason="escalated", since=utc_iso(now))
    )
    write_json_atomic(
        _escalation_path(ws, key),
        {
            "contact": str(key),
            "reason": esc.reason,
            "summary": esc.summary,
            "urgency": esc.urgency,
            "opened_at": utc_iso(now),
            "last_reminder_at": None,
        },
    )
    name, last = display_name(ws, key), _last_inbound(ws, key)

    def notice(summary: str) -> str:
        return t(
            "escalation_notice",
            lang,
            name=name,
            number=str(key),
            reason=esc.reason,
            summary=summary,
            last=last,
        )

    return _notices(_fit_button(notice, esc.summary), key)


def hand_over_undelivered(
    ws: Workspace, contact: str, message_key: str, cause: str, now: datetime
) -> list[Action]:
    """An answer the platform will never deliver: it was not said, and a person has to know who
    got nothing. A customer who asked to stop keeps that state."""
    key = ContactKey.parse(contact)
    withdraw_line(ws, key, f"reply-{message_key}")
    record = load_state(ws, key)
    lang = _lang(ws)
    known = f"cause_{cause}"
    shown = f"{t(known, lang)} ({cause})" if known in STRINGS else cause
    name = display_name(ws, key)
    told = _notices(t("not_delivered_notice", lang, name=name, number=str(key), cause=shown))
    if record.state is ContactState.DO_NOT_CONTACT:
        return told
    # a conversation that is already stopped says here how to give it back
    back = _notices(
        t("not_delivered_notice", lang, name=name, number=str(key), cause=shown)
        + "\n"
        + t("resume_hint", lang, number=str(key)),
        key,
    )
    if record.state is ContactState.PAUSED:
        return back
    reason = t("reason_not_delivered", lang, cause=shown)
    row = read_json(_escalation_path(ws, key), None)
    if record.state is ContactState.HANDOFF and isinstance(row, dict):
        # why the person is needed matters more than the message that did not arrive
        if reason not in str(row.get("reason", "")):
            row["reason"] = f"{row.get('reason', '')} ({reason})"
            write_json_atomic(_escalation_path(ws, key), row)
        return back
    return _open_escalation(ws, key, Escalation(reason, "", "high"), now, record)


def due_auto_resumes(ws: Workspace, now: datetime) -> list[Action]:
    """Give a conversation back when no person has written for ``auto_resume_after_minutes``.

    Only a human takeover is handed back: a pause by an administrator, an escalation waiting for a
    person and a customer who asked to stop all stay as they are. ``since`` is the moment of the
    last message a person wrote, so a conversation that is still going is never handed back.
    """
    minutes = Policy.load(ws).auto_resume_after_minutes
    if (
        isinstance(minutes, bool)
        or not isinstance(minutes, int)
        or minutes < AUTO_RESUME_MIN_MINUTES
    ):
        return []
    lang = _lang(ws)
    actions: list[Action] = []
    root = ws.root / "contacts"
    for directory in sorted(root.iterdir()) if root.is_dir() else []:
        try:
            key = ContactKey.parse(directory.name)
        except InvalidContactKey:
            continue
        record = load_state(ws, key)
        if (
            record.state is not ContactState.PAUSED
            or not record.human_takeover
            or record.reason != "takeover"  # an administrator's pause after it stays paused
            or not record.since
            or now - parse_iso(record.since) < timedelta(minutes=minutes)
        ):
            continue
        resume_contact(ws, key, by="auto", now=now)
        actions += _notices(
            t(
                "auto_resumed",
                lang,
                name=display_name(ws, key),
                number=str(key),
                minutes=str(minutes),
            )
        )
    return actions


def skip_reminder(ws: Workspace, key: ContactKey, now: datetime) -> None:
    """Another message already says that this conversation waits for a person."""
    row = read_json(_escalation_path(ws, key), None)
    if isinstance(row, dict) and not row.get("last_reminder_at"):
        row["last_reminder_at"] = utc_iso(now)
        write_json_atomic(_escalation_path(ws, key), row)


def due_reminders(ws: Workspace, now: datetime) -> list[Action]:
    policy = Policy.load(ws)
    lang = _lang(ws)
    actions: list[Action] = list(due_auto_resumes(ws, now))
    for row in open_escalations(ws):
        if row.get("last_reminder_at"):
            continue
        waited = now - parse_iso(row["opened_at"])
        if waited >= timedelta(hours=policy.handoff_reminder_hours):
            key = ContactKey.parse(row["contact"])
            if load_state(ws, key).state is not ContactState.HANDOFF:
                continue  # a person already took it, or it was paused
            row["last_reminder_at"] = utc_iso(now)
            write_json_atomic(_escalation_path(ws, key), row)
            actions += _notices(
                t(
                    "escalation_reminder",
                    lang,
                    name=display_name(ws, key),
                    number=str(key),
                    hours=str(policy.handoff_reminder_hours),
                ),
                key,
            )
    return actions


def report_failure(ws: Workspace, cause: str, cycle: str, now: datetime) -> list[Action]:
    """One notice per cause and billing cycle: retrying the same refusal helps nobody."""
    data = read_json(ws.path("failures.json"), {})
    data = data if isinstance(data, dict) else {}
    if data.get(cause) == cycle:
        return []
    data[cause] = cycle
    write_json_atomic(ws.path("failures.json"), data)
    lang = _lang(ws)
    key = f"cause_{cause}"
    shown = f"{t(key, lang)} ({cause})" if key in STRINGS else cause
    return _notices(t("send_failure_notice", lang, cause=shown))


# --- applying a contact decision --------------------------------------------------------


@dataclass
class _Context:
    ws: Workspace
    key: ContactKey
    item: WorkItem
    now: datetime
    mode: Mode
    guard: Guard | None
    out: list[Action] = field(default_factory=list)
    blocked: bool = False

    quote: str | None = None
    #: Why a reply was refused, in the team's words.
    why: str = ""
    #: Words of the business's pages read for this turn: public, so a reply may repeat them.
    published: str = ""

    def _event_id(self) -> str:
        return self.item.event_ids[-1]

    def _reply_id(self) -> str:
        """What names this answer: the message it answers, and the turn when it is a second one."""
        again = self.item.id.partition(AGAIN)[2]
        return f"{self._event_id()}{AGAIN}{again}" if again else self._event_id()

    def _quote_target(self) -> str | None:
        """An EARLIER message of this customer's own conversation, or nothing.

        The newest message is answered with a normal message, so it is never the quote. An id the
        model made up or took from somewhere else is never used.
        """
        if not self.quote:
            return None
        newest = self._event_id()
        lines = read_lines(self.ws, self.key)
        if any(ln.message_id == self.quote and ln.event_id == newest for ln in lines):
            return None
        return self.quote if any(ln.message_id == self.quote for ln in lines) else None

    def _opens_a_chat(self) -> bool:
        """True when the assistant has not answered this customer within the chat window."""
        cutoff = self.now - CHAT_WINDOW
        return not any(
            ln.role == "assistant" and parse_iso(ln.at) >= cutoff
            for ln in read_lines(self.ws, self.key)
            if ln.at
        )

    def _notice_is_on(self) -> bool:
        return load_config(self.ws).get("ai_notice") is True

    def _with_disclosure(self, text: str) -> str:
        """When the business turned it on, the first answer of each chat says it comes from an AI.

        Off by default (the owner finds it tiresome). Trusted code adds it, never the model, and
        the egress check has already passed the text it precedes. Off or on, the assistant never
        says it is a person: asked, it says it is a virtual attendant (references/privacy.md).
        """
        notice = t("ai_disclosure", customer_lang(self.ws, self.key))
        return f"{notice}\n\n{text}"

    def _emit(self, text: str, *, blocked: bool = False, disclose: bool = True) -> None:
        event_id = self._reply_id()
        if disclose and not blocked and self._notice_is_on() and self._opens_a_chat():
            text = self._with_disclosure(text)
        quote_id = self._quote_target()
        action: Action
        if self.mode == "assist":
            action = _add_draft(
                self.ws, str(self.key), text, event_id, quote_id, self.now, blocked=blocked
            )
        else:
            action = Reply(str(self.key), quote_id, text, event_id)
            # what we say is part of the conversation: the next turn must see it
            append_line(
                self.ws,
                self.key,
                role="assistant",
                text=text,
                event_id=f"reply-{event_id}",
                at=utc_iso(self.now),
            )
        self.out.append(self.guard(action) if self.guard else action)

    def say(self, text: str, *, disclose: bool = True) -> None:
        """Queue a message to the customer, after the egress guard. Nothing skips this check."""
        text = for_whatsapp(text)
        verdict = check_egress(self.ws, text, contact=self.key, published=self.published)
        if verdict.ok:
            self._emit(text, disclose=disclose)
            return
        self.blocked = True
        lang = _lang(self.ws)
        why = ", ".join(t(f"egress_{r}", lang) for r in verdict.reasons)
        _count(self.ws, "egress_blocked")
        if load_state(self.ws, self.key).state is ContactState.DO_NOT_CONTACT:
            # the customer asked for silence: keep it, only tell the people
            self.out += _notices(t("reply_blocked_notice", lang, number=str(self.key), why=why))
            return
        self.why = why
        if load_state(self.ws, self.key).state is ContactState.HANDOFF:
            # already waiting: no second call, no second notice of one, and no sentence twice
            said = _said_lately(self.ws, self.key)
            line = (
                None
                if wait_words.said_any(said, (*wait_words.WAITING_KEYS, *wait_words.NUDGE_KEYS))
                else wait_words.pick(
                    said,
                    customer_lang(self.ws, self.key),
                    wait_words.WAITING_KEYS,
                    wait_words.answer_time_hours(load_config(self.ws)),
                    open_question=_asked_lately(self.ws, self.key),
                )
            )
            if self.mode == "auto" and line and line not in _last_said(self.ws, self.key):
                self._emit(line)
                _count_reply(self.ws, self.key, self.now)
            return
        if self.mode == "assist":
            self._emit(t("blocked_draft", lang, why=why), blocked=True)
        else:
            self._emit(
                wait_words.hand_off(
                    _said_lately(self.ws, self.key),
                    customer_lang(self.ws, self.key),
                    quiet=False,
                    hours=wait_words.answer_time_hours(load_config(self.ws)),
                    open_question=_asked_lately(self.ws, self.key),
                )
            )
        reason = t("reason_reply_blocked", lang, why=why)
        self.out += _open_escalation(
            self.ws,
            self.key,
            Escalation(reason, "", "normal"),
            self.now,
            load_state(self.ws, self.key),
        )


def _without_a_price(
    ws: Workspace,
    item: WorkItem,
    key: ContactKey,
    decision: Decision,
    escalating: bool,
    page: str,
    waiting: bool = False,
) -> tuple[str | None, bool]:
    """The fixed words that replace the model's reply on the platform's own attendant (``None``:
    keep it), and whether the conversation also goes to a person.

    While a person is awaited (``waiting``) the customer is already with the team: a request for
    an exception, priority or a person is answered with the waiting words, never with the pricing
    page, and nothing here calls a person a second time."""
    lang = customer_lang(ws, key)
    wrote = _unanswered_texts(ws, key, item)
    if waiting:
        return _without_a_price_while_waiting(ws, item, key, decision, page, lang)
    # after a goodbye, the line that calls a person asks for nothing
    hours = wait_words.answer_time_hours(load_config(ws))
    quiet = said_goodbye(wrote)

    def called() -> str:
        """The line that calls a person: the follow-up wording when one was said lately."""
        return wait_words.hand_off(
            _said_lately(ws, key),
            lang,
            quiet=quiet,
            hours=hours,
            open_question=_asked_lately(ws, key),
        )

    # how long text is kept is not a price: it gets its own fixed words and page. The figures stay
    # on the page, because they change
    if decision.about_retention and not escalating and decision.state != "do_not_contact":
        line = t("retention_line", lang, url=page)
        if line in _said_lately(ws, key):  # asked again: the page did not answer
            return called(), True
        return line, False
    worded = decision.about_plans is True or talks_about_price(decision.reply or "")
    # the customer spoke of money and the answer seems not to: it cannot be checked, and it may be
    # a problem the pricing page would not solve
    unsure = not worded and (
        decision.about_plans is None or talks_about_price("\n".join(_asked(ws, key, item)))
    )
    if not worded and not unsure:
        return None, False
    if decision.state == "do_not_contact":
        return t("dnc_default", lang), False
    if escalating or unsure:
        return called(), not escalating
    said = _said_lately(ws, key)
    line = t("pricing_page", lang, url=page)
    again = t("pricing_again", lang, url=page)
    if again in said:
        return called(), True
    if line in said:  # the same sentence twice reads as a machine that did not listen
        return again, False
    return line, False


def _without_a_price_while_waiting(
    ws: Workspace, item: WorkItem, key: ContactKey, decision: Decision, page: str, lang: Lang
) -> tuple[str | None, bool]:
    """The price safeguard for a customer who already waits for a person: no second call.

    The pricing page answers only a customer the model itself marked as asking about plans, and
    never one who asks the team for an exception, priority or a person. Any other turn that
    touches money (the reply words it, or the customer spoke of it and the model did not say) gets
    the waiting words: the team decides, and a page cannot."""
    asked = _asked(ws, key, item)
    hours = wait_words.answer_time_hours(load_config(ws))
    said = _said_lately(ws, key)
    if decision.state == "do_not_contact":
        return t("dnc_default", lang), False
    asks_plans = decision.about_plans is True
    exception = wait_words.asks_for_exception(asked)

    def holding() -> tuple[str | None, bool]:
        line = wait_words.pick(
            said,
            lang,
            wait_words.WAITING_KEYS,
            hours,
            open_question=_asked_lately(ws, key),
        )
        return line or "", False

    if decision.about_retention and not asks_plans and not exception:
        line = t("retention_line", lang, url=page)
        return (line, False) if line not in said else holding()
    talks = talks_about_price(decision.reply or "")
    unsure = (
        not asks_plans
        and not talks
        and (decision.about_plans is None or talks_about_price("\n".join(asked)))
    )
    if not (asks_plans or talks or decision.about_retention or unsure):
        return None, False
    if not asks_plans or exception:
        return holding()
    line = t("pricing_page", lang, url=page)
    again = t("pricing_again", lang, url=page)
    if again in said:
        return holding()
    return (again, False) if line in said else (line, False)


def _said_lately(ws: Workspace, key: ContactKey) -> str:
    """The assistant's last words to this customer, to avoid saying a fixed line twice."""
    return " ".join(ln.text for ln in read_lines(ws, key)[-RECENT_SAID:] if ln.role == "assistant")


def _asked(ws: Workspace, key: ContactKey, item: WorkItem) -> list[str]:
    """Whatever is held of the messages this turn answers, a preview included: enough to tell
    what they are about."""
    wanted = set(item.event_ids)
    return [
        ln.text
        for ln in read_lines(ws, key)
        if ln.event_id in wanted and ln.role == "contact" and ln.text
    ]


def _turn_texts(ws: Workspace, key: ContactKey, item: WorkItem) -> list[str]:
    """What the customer wrote in each message this turn answers; a photo or a voice note with no
    words counts as an empty text, so a "?" beside one is not taken for a nudge."""
    wanted = set(item.event_ids)
    return [
        (ln.text or "") if ln.type == "text" else ""
        for ln in read_lines(ws, key)
        if ln.event_id in wanted and ln.role == "contact" and ln.kind == "message"
    ]


def _unanswered_texts(ws: Workspace, key: ContactKey, item: WorkItem) -> list[str]:
    """What the customer wrote in the messages this turn answers, as stored.

    Nothing when any of them was not read in full (the platform sends only a short preview, and
    a message that could no longer be fetched stays a preview): a guard that decides on a cut-off
    text decides on less than the customer wrote.
    """
    wanted = set(item.event_ids)
    lines = [
        ln
        for ln in read_lines(ws, key)
        if ln.event_id in wanted and ln.role == "contact" and ln.kind == "message"
    ]
    if any(ln.truncated or not ln.hydrated for ln in lines):
        return []
    return [ln.text or "" for ln in lines]


def _count(ws: Workspace, name: str) -> None:
    stats = read_json(ws.path("stats.json"), {})
    stats = stats if isinstance(stats, dict) else {}
    stats[name] = int(stats.get(name, 0)) + 1
    write_json_atomic(ws.path("stats.json"), stats)


def _count_reply(ws: Workspace, key: ContactKey, now: datetime) -> None:
    record = load_state(ws, key)
    stamps = list(record.counters.get("replies", []))[-99:] + [utc_iso(now)]
    save_state(ws, key, replace(record, counters={**record.counters, "replies": stamps}))


def _remember(ws: Workspace, key: ContactKey, decision: Decision, now: datetime) -> None:
    if not decision.facts:
        return
    card = Card.load(ws, key)
    card.merge([Fact(f.key, f.value, "inferred", utc_iso(now)) for f in decision.facts])
    card.save()


def apply_contact_decision(
    ws: Workspace,
    item: WorkItem,
    decision: Decision,
    now: datetime,
    *,
    mode: Mode,
    guard: Guard | None = None,
    published: str = "",
) -> list[Action]:
    assert item.contact is not None
    key = ContactKey.parse(item.contact)
    record = load_state(ws, key)
    if not answerable(ws, key):
        return []
    waiting = record.state is ContactState.HANDOFF
    # what the team said to do may be said to this customer; every other check stays
    published = "\n".join(part for part in (published, current(ws, key, now)) if part)
    ctx = _Context(ws, key, item, now, mode, guard, quote=decision.quote, published=published)
    policy = Policy.load(ws)
    lang = _lang(ws)

    # Saying nothing is an explicit decision of the model, honoured only when the customer's words
    # allow it (closing.py). Nothing is sent, so the reply caps and the loop guard have nothing to
    # protect, and the turn is handled: the item is completed and the customer stays active.
    silence = (
        decision.no_reply_needed
        and decision.reply is None
        and decision.escalate is None
        and decision.state is None
    )
    if silence and closes_conversation(_unanswered_texts(ws, key, item)):
        if decision.language:
            save_state(ws, key, replace(record, language=decision.language))
        _remember(ws, key, decision, now)
        _count(ws, "silenced")
        return [Silent(str(key))]

    # while a person is awaited the call stays open: these guards only quieten the assistant, and
    # the people called hear that the customer wrote and got nothing
    if _looks_like_loop(ws, key):
        if waiting:
            return _tell_waiting(ws, key, "", now)
        return _pause(ws, key, "repeated_messages", now, record)

    stamps = list(record.counters.get("replies", []))
    since = _resumed_at(ws, key)
    if since is not None:
        stamps = [s for s in stamps if parse_iso(s) >= since]
    if (
        _recent(stamps, now, timedelta(hours=1)) >= policy.reply_cap_per_hour
        or _recent(stamps, now, timedelta(days=1)) >= policy.reply_cap_per_day
    ):
        if waiting:
            return _tell_waiting(ws, key, "", now, capped=True)
        return _pause(ws, key, "rate_cap", now, record)

    if decision.language:
        record = replace(load_state(ws, key), language=decision.language)
        save_state(ws, key, record)

    escalation = decision.escalate
    if escalation is None and decision.reply is None and decision.state is None:
        # a reply of null hands the customer over; so does a silence the words did not allow
        reason = "reason_silence_refused" if silence else "reason_empty_decision"
        escalation = Escalation(t(reason, lang), "", "normal")

    # Turbo Notify's own attendant never words a price: the pricing page is named by this code
    page = own_platform(load_config(ws))
    safeguard_words = False  # the reply is a fixed line the code chose, not a model copy
    if page and decision.reply:
        words, handing = _without_a_price(
            ws, item, key, decision, escalation is not None, page, waiting
        )
        if words is not None:
            decision = replace(decision, reply=words)
            safeguard_words = True
        if handing:
            escalation = Escalation(t("reason_price_unsure", lang), "", "normal")

    if decision.state == "do_not_contact":
        save_state(
            ws,
            key,
            replace(load_state(ws, key), state=ContactState.DO_NOT_CONTACT, since=utc_iso(now)),
        )
        drop_drafts_for(ws, str(key))  # nothing prepared before the opt-out may go out afterwards
        drop_outbox_for(ws, str(key))  # nor a reply that was queued but not yet delivered
        # the customer asked for silence: a confirmation, not a chat to introduce ourselves in
        ctx.say(decision.reply or t("dnc_default", customer_lang(ws, key)), disclose=False)
        if not ctx.blocked:
            _remember(ws, key, decision, now)
        return ctx.out

    if waiting:
        return _keep_serving(ws, key, ctx, decision, now, mode, item)

    if escalation is not None:
        # a silence the words did not allow calls a person; where they asked no question (a long
        # goodbye, mostly) the line asks for nothing
        quiet = silence and plainly_not_asking(_unanswered_texts(ws, key, item))
        hand_line = wait_words.hand_off(
            _said_lately(ws, key),
            customer_lang(ws, key),
            quiet=quiet,
            hours=wait_words.answer_time_hours(load_config(ws)),
            open_question=_asked_lately(ws, key),
        )
        own_words = decision.reply
        if own_words and not safeguard_words:
            own_words = wait_words.drop_said(own_words, _said_lately(ws, key)).strip()
            if wait_words.is_fixed_line(own_words):
                own_words = ""  # a copied hand-off line is not an answer
        ctx.say(own_words or hand_line)
        if not ctx.blocked:
            _remember(ws, key, decision, now)
            ctx.out += _open_escalation(ws, key, escalation, now, load_state(ws, key))
        return ctx.out

    if decision.reply:
        ctx.say(decision.reply)
    if not ctx.blocked:
        _remember(ws, key, decision, now)
        if decision.reply and mode == "auto":
            _count_reply(ws, key, now)
    return ctx.out
