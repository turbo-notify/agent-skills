"""What each console command does. Pure workspace operations, no network, no model.

Every handler returns text for the person plus any actions for trusted code to carry out (sending a
draft, for example). Authorization and confirmation happen here, before anything changes.
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from tn_assist import __version__, outage
from tn_assist.admins import (
    ConnectedNumberNeedsConfigurator,
    ConnectedNumberNeedsConfirmation,
    LastAdministratorError,
    NotAnAdministrator,
    Registry,
)
from tn_assist.apply import (
    Action,
    OptedOut,
    Reply,
    drop_drafts_for,
    last_customer_message,
    list_drafts,
    pop_draft,
    resume_contact,
)
from tn_assist.commands import (
    AUTHORIZATION,
    Command,
    authorize,
    confirm,
    issue_confirmation,
    needs_confirmation,
    parse_command,
)
from tn_assist.config import load_config, save_config
from tn_assist.guidance import GUIDANCE_MAX, keep
from tn_assist.i18n import t
from tn_assist.knowledge import keep_for_the_team
from tn_assist.memory import AUTO_RESUME_MIN_MINUTES, Card, Fact, Policy, append_line, read_lines
from tn_assist.paths import ContactKey, InvalidContactKey, Workspace
from tn_assist.queue import drop_outbox_for, pending_count
from tn_assist.remember import save_note
from tn_assist.room import room_lines
from tn_assist.sanitize import clean_fact_value, clean_summary
from tn_assist.sources import (
    NeedsConfirmation,
    SourceClass,
    SourceRegistry,
    WriteToolError,
)
from tn_assist.state import (
    ContactState,
    load_state,
    mark_takeover,
    pause_unless_opted_out,
    save_state,
)
from tn_assist.store import append_jsonl, read_json, write_json_atomic
from tn_assist.timeutil import local_minute, parse_iso, utc_iso
from tn_assist.waiting import contact_keys, queue_entries, team_numbers, unanswered, why
from tn_assist.waiting import display_name as _name

Role = Literal["admin", "attendant"]
_DISPLAY = {
    "help": ("ajuda", "help"),
    "status": ("status", "status"),
    "queue": ("fila", "queue"),
    "send": ("enviar", "send"),
    "resume": ("devolver", "handback"),
    "takeover": ("assumir", "takeover"),
    "contact": ("cliente", "contact"),
    "thread": ("conversa", "thread"),
    "note": ("nota", "note"),
    "contacts": ("clientes", "contacts"),
    "admins": ("admins", "admins"),
    "admin_add": ("admin add", "admin add"),
    "admin_remove": ("admin remover", "admin remove"),
    "teach": ("ensinar", "teach"),
    "kb": ("conhecimento", "kb"),
    "save": ("gravar", "save"),
    "sources": ("fontes", "sources"),
    "pause": ("pausar", "pause"),
    "activate": ("ativar", "unpause"),
    "forget": ("esquecer", "forget"),
    "mode": ("modo", "mode"),
    "policy": ("politica", "policy"),
    "lang": ("idioma", "lang"),
}
_HELP_ORDER = [name for name in _DISPLAY if name != "policy"]  # internal numbers stay unadvertised
#: What /ajuda shows; "/ajuda tudo" shows the rest.
_DAILY = ("queue", "resume", "takeover", "send", "status", "pause", "activate", "teach")
# what may be the rest of a list rather than an instruction: a number, a sign or a joining word
_GOES_ON = re.compile(r"[+(]?\d|[,;&+/|-]|(?:e|and|ou|or|tambem|also|mais|plus)(?!\w)")
MIN_NUMBER_PIECE = 8  # fewer digits than this are not a way to name a customer
PUBLISH_BY_ITSELF = timedelta(minutes=10)  # a bare /publico only right after /pronto
_LIST_SPLIT = re.compile(r"[,;]|(?<!\S)(?:e|and)(?!\S)", re.IGNORECASE)
_TARGET = re.compile(r"\+?[0-9().-]+")
_EVERYONE = {"todos", "tudo", "all"}
_LIST_LIMIT = 15
_LANGUAGE_WORDS = {
    "pt-br": "pt",
    "portugues": "pt",
    "portuguese": "pt",
    "ingles": "en",
    "english": "en",
}
_REMOVE_WORDS = {"remove", "remover", "rm", "delete", "apagar"}
_CLASS_WORDS = {
    "publica": SourceClass.PUBLIC,
    "public": SourceClass.PUBLIC,
    "publico": SourceClass.PUBLIC,
    "interna": SourceClass.INTERNAL,
    "internal": SourceClass.INTERNAL,
    "interno": SourceClass.INTERNAL,
    "admin": SourceClass.ADMIN_ONLY,
    "admin_only": SourceClass.ADMIN_ONLY,
    "desligada": SourceClass.OFF,
    "off": SourceClass.OFF,
    "desligado": SourceClass.OFF,
}


@dataclass
class CommandResult:
    text: str
    actions: list[Action] = field(default_factory=list)
    #: The one conversation this answer offers to hand back (delivery adds the button).
    resume: str | None = None


def _lang(ws: Workspace) -> Literal["pt", "en"]:
    return "en" if load_config(ws).get("lang") == "en" else "pt"


def _fold(text: str) -> str:
    base = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in base if not unicodedata.combining(ch))


def _clean_pasted(text: str) -> str:
    """A number pasted from WhatsApp carries direction marks and dashes of other kinds."""
    out = []
    for ch in text:
        category = unicodedata.category(ch)
        if category == "Cf":
            continue
        if category == "Pd" or ch == "\u2212":
            ch = "-"
        elif category == "Zs":
            ch = " "
        out.append(ch)
    return "".join(out).strip()


def _find(ws: Workspace, query: str) -> list[ContactKey]:
    query = _clean_pasted(query)
    try:
        key = ContactKey.parse(query)
        if (ws.root / "contacts" / str(key)).is_dir():
            return [key]
    except InvalidContactKey:
        pass
    folded = _fold(query)
    if len(folded) < 2:
        return []
    digits = re.sub(r"[ +().-]", "", folded)
    if digits.isdigit() and len(digits) < MIN_NUMBER_PIECE:
        return []  # a few digits are not a number: they must not pick whoever holds them
    return [
        k
        for k in contact_keys(ws)
        if folded in _fold(_clean_pasted(_name(ws, k))) or folded in str(k)
    ]


# --- queue ------------------------------------------------------------------------------


def _snapshot_path(ws: Workspace) -> Path:
    return ws.path("queue-view.json")


def exact_command(ws: Workspace, cmd: Command) -> tuple[ContactKey, str] | None:
    """The one customer a command points at now and the command pinned to that number, words
    included; ``None`` for everyone, several, none or unsure."""
    if not cmd.args or _is_everyone(cmd.args[0]):
        return None
    whom, guidance, unclear = cmd.tail, "", ""
    if cmd.name == "resume":
        whom, guidance, unclear = _split_guidance(ws, cmd.tail)
    targets = _targets(ws, whom)
    if unclear or len(targets) != 1:
        return None
    key = _resolve(ws, targets[0])[0]
    if key is None:
        return None
    exact = f"{cmd.raw.split()[0]} {key}"
    return key, f"{exact}: {guidance}" if guidance else exact


def _is_everyone(word: str) -> bool:
    return _fold(word).rstrip(".,:") in _EVERYONE


def _points_at(ws: Workspace, text: str) -> bool:
    """Whether ``text`` is nothing but customers: numbers, positions or a name."""
    text = text.strip().rstrip(".")
    return bool(text) and (_is_list(ws, text) or bool(_find(ws, text)))


def _is_list(ws: Workspace, text: str) -> bool:
    if _known(ws, text) is not None:
        return True
    parts = [part.strip() for part in _LIST_SPLIT.split(text.rstrip(".")) if part.strip()]
    return bool(parts) and all(
        _known(ws, part) is not None or all(_TARGET.fullmatch(word) for word in part.split())
        for part in parts
    )


def _leading_target(ws: Workspace, text: str) -> tuple[str, str]:
    """One number, however it is written, or one queue position at the start of ``text``."""
    words = text.split()
    for end in range(len(words), 0, -1):
        whom = " ".join(words[:end]).rstrip(",;:")
        if _known(ws, whom) is not None:
            return whom, " ".join(words[end:])
    first = words[0].rstrip(",;:") if words else ""
    if first.isdigit() and len(first) <= 3:
        return first, " ".join(words[1:])
    return text, ""


def _split_guidance(ws: Workspace, tail: str) -> tuple[str, str, str]:
    """``(whom, what to do, why it cannot be read)``. The words come after ":", or after one
    number or queue position on the same line or on the next. When in doubt nothing is done: a
    mistake here would reach the wrong customer."""
    text = _clean_pasted(tail)
    colon = re.match(r"^([^:\n]+):(?!/)\s*(.*)$", text, re.DOTALL)
    if colon and _points_at(ws, colon.group(1)):
        whom, words = colon.group(1), colon.group(2).strip()
        explicit = True
    else:
        explicit = False
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > 1 and _points_at(ws, lines[0]) and _points_at(ws, lines[1]):
            if all(_points_at(ws, line) for line in lines):
                return ", ".join(line.rstrip(",;") for line in lines), "", ""
            return lines[0], " ".join(lines[1:]), "guidance_one"
        if len(lines) > 1 and _points_at(ws, lines[0]):
            whom, words = lines[0], "\n".join(lines[1:])
        elif _is_list(ws, text):
            return text, "", ""
        else:
            whom, words = _leading_target(ws, text)
    if not words:
        return whom.strip(), "", ""
    if not explicit and _GOES_ON.match(_fold(words)):
        return whom, words, "guidance_colon"
    if len(_targets(ws, whom)) != 1 or _is_everyone(whom):
        return whom, words, "guidance_one"
    if len(words) > GUIDANCE_MAX:
        return whom, words, "guidance_long"
    return whom.strip(), clean_summary(words, GUIDANCE_MAX), ""


def _resolve(ws: Workspace, arg: str) -> tuple[ContactKey | None, str | None]:
    """A queue position (from the last /fila), a number or part of a name."""
    if arg.isdigit() and len(arg) <= 3:
        data = read_json(_snapshot_path(ws), {})
        entries = data.get("entries", []) if isinstance(data, dict) else []
        position = int(arg)
        if 1 <= position <= len(entries):
            return ContactKey.parse(entries[position - 1]), None
        return None, "need_queue"
    found = _find(ws, arg)
    if len(found) == 1:
        return found[0], None
    if not found:
        return None, "not_found"
    return None, "ambiguous:" + ", ".join(_name(ws, k) for k in found[:5])


def _known(ws: Workspace, text: str) -> ContactKey | None:
    """The customer whose whole number ``text`` is, however it is written."""
    try:
        key = ContactKey.parse(text)
    except InvalidContactKey:
        return None
    return key if (ws.root / "contacts" / str(key)).is_dir() else None


def _targets(ws: Workspace, tail: str) -> list[str]:
    """What the person pointed at: one number however it was written, several positions or
    numbers, or one name."""
    cleaned = _clean_pasted(tail).rstrip(".")
    if not cleaned:
        return []
    whole = _known(ws, cleaned)
    if whole is not None:
        return [str(whole)]
    targets: list[str] = []
    for part in _LIST_SPLIT.split(cleaned):
        part = part.strip()
        if not part:
            continue
        key = _known(ws, part)
        words = part.split()
        if key is not None:
            targets.append(str(key))
        elif all(_TARGET.fullmatch(word) for word in words):
            targets += words
        else:
            return [cleaned]  # words that are not numbers: a name
    return targets


def _resolve_listed(ws: Workspace, target: str) -> tuple[ContactKey | None, str | None]:
    """In a list a target is a queue position or a whole number, never a piece of one: the
    pieces of a number typed with spaces must not point at other customers."""
    if target.isdigit() and len(target) <= 3:
        return _resolve(ws, target)
    key = _known(ws, target)
    return (key, None) if key is not None else (None, "not_found")


def _problem(ws: Workspace, code: str) -> CommandResult:
    lang = _lang(ws)
    if code == "need_queue":
        return CommandResult(t("resume_need_queue", lang))
    if code.startswith("ambiguous:"):
        return CommandResult(t("ambiguous", lang, names=code.split(":", 1)[1]))
    return CommandResult(t("not_found", lang))


# --- the commands -----------------------------------------------------------------------


def _help_lines(ws: Workspace, role: Role, names: Sequence[str]) -> list[str]:
    lang = _lang(ws)
    return [t(f"help_{name}", lang) for name in names if role in AUTHORIZATION.get(name, ())]


def _help(ws: Workspace, role: Role, *, everything: bool = False) -> str:
    lang = _lang(ws)
    lines = [t("help_header", lang)]
    lines += _help_lines(ws, role, _HELP_ORDER if everything else _DAILY)
    if not everything:
        lines.append(t("help_more", lang))
    return "\n".join(lines)


def _status(ws: Workspace, role: Role, now: datetime) -> str:
    lang = _lang(ws)
    cursor = read_json(ws.path("cursor.json"), {})
    stamp = cursor.get("last_tick_at") if isinstance(cursor, dict) else None
    last = local_minute(str(stamp), lang) if stamp else t("status_never", lang)
    config = load_config(ws)
    mode = t("mode_auto" if config.get("mode") == "auto" else "mode_assist", lang)
    keys = contact_keys(ws)
    asked_to_stop = sum(load_state(ws, k).state is ContactState.DO_NOT_CONTACT for k in keys)
    text = t(
        "status_text",
        lang,
        total=str(len(keys)),
        dnc=str(asked_to_stop),
        last=str(last),
        backlog=str(pending_count(ws)),
        waiting=str(len(queue_entries(ws))),
        drafts=str(len(list_drafts(ws))),
        mode=mode,
        paused=t("paused_suffix", lang) if config.get("paused") else "",
        version=__version__,
    )
    if Registry.load(ws).connected_is_admin():
        text += "\n" + t("status_connected_admin", lang)
    room = room_lines(ws, now)
    return "\n".join([text, *room])


def _queue_result(ws: Workspace, role: Role) -> CommandResult:
    """The queue as text; with exactly one person waiting, also the way to hand them back."""
    text = _queue(ws, role)
    entries = queue_entries(ws)
    return CommandResult(text, resume=entries[0].contact if len(entries) == 1 else None)


def _queue(ws: Workspace, role: Role) -> str:
    lang = _lang(ws)
    entries = queue_entries(ws)
    write_json_atomic(_snapshot_path(ws), {"entries": [e.contact for e in entries]})
    drafts = list_drafts(ws)
    if not entries and not drafts:
        return t("queue_empty", lang)
    lines: list[str] = []
    if entries:
        lines.append(t("queue_waiting", lang))
        for e in entries:
            key = ContactKey.parse(e.contact)
            line = t(
                "queue_entry",
                lang,
                n=str(e.n),
                name=_name(ws, key),
                number=e.contact,
                reason=why(e, lang),
            )
            count = unanswered(ws, key)
            if count:
                line += f" · {t('unanswered_count', lang, count=str(count))}"
            lines.append(line)
        lines.append(t("queue_hint", lang))
        if role == "admin":
            lines.append(t("queue_hint_all", lang))
    if drafts:
        lines.append(t("queue_drafts", lang))
        for d in drafts:
            key = ContactKey.parse(d["contact"])
            lines.append(
                t("queue_draft", lang, n=str(d["n"]), name=_name(ws, key), text=d["text"][:120])
            )
    return "\n".join(lines)


def _listing(ws: Workspace, lines: list[str]) -> list[str]:
    if len(lines) <= _LIST_LIMIT:
        return lines
    rest = str(len(lines) - _LIST_LIMIT)
    return [*lines[:_LIST_LIMIT], t("list_more", _lang(ws), count=rest)]


def _resumed_line(ws: Workspace, key: ContactKey) -> str:
    lang = _lang(ws)
    line = t("resumed_line", lang, name=_name(ws, key), number=str(key))
    count = unanswered(ws, key)
    return f"{line} · {t('unanswered_count', lang, count=str(count))}" if count else line


def _after_resume(ws: Workspace, keys: list[ContactKey], answering: set[str]) -> list[str]:
    """What the person should expect now: when the assistant answers, and what was left behind."""
    lang = _lang(ws)
    paused = bool(load_config(ws).get("paused"))
    lines = [t("resume_still_paused" if paused else "resume_all_next", lang)]
    if answering:
        lines.append(t("answering_left", lang))
    left = [key for key in keys if unanswered(ws, key) and str(key) not in answering]
    if left:
        lines.append(t("unanswered_hint", lang, number=str(left[0])))
    return lines


def _resume_all(ws: Workspace, actor: str, now: datetime) -> CommandResult:
    """Lift the global pause and give back everyone waiting for a person. A conversation a person
    holds, a pause and an opt-out are left as they are, and the answer says so."""
    lang = _lang(ws)
    config = load_config(ws)
    was_paused = bool(config.get("paused"))
    if was_paused:
        config["paused"] = False
        save_config(ws, config)
    back: list[ContactKey] = []
    answering: set[str] = set()
    stays: list[str] = []

    def stay(key: ContactKey, reason: str) -> None:
        line = t("stays_line", lang, name=_name(ws, key), number=str(key), reason=reason)
        stays.append(line)

    for entry in queue_entries(ws):
        key = ContactKey.parse(entry.contact)
        if entry.state is ContactState.HANDOFF:
            if resume_contact(ws, key, by=actor, now=now):
                answering.add(str(key))
            back.append(key)
        elif entry.state is ContactState.PAUSED:
            stay(key, why(entry, lang))
    team = team_numbers(ws)
    for key in contact_keys(ws):
        if str(key) not in team and load_state(ws, key).state is ContactState.DO_NOT_CONTACT:
            stay(key, t("why_opted_out", lang))
    lines = [t("resume_all_unpaused", lang)] if was_paused else []
    if back:
        lines.append(t("resume_all_back", lang))
        lines += _listing(ws, [_resumed_line(ws, key) for key in back])
        lines += _after_resume(ws, back, answering)
    else:
        lines.append(t("resume_all_nobody", lang))
    if stays:
        lines += [t("resume_all_stays", lang), *_listing(ws, stays), t("resume_one_hint", lang)]
    return CommandResult("\n".join(lines))


def _resume_many(
    ws: Workspace, keys: list[ContactKey], role: Role, actor: str, now: datetime
) -> CommandResult:
    lang = _lang(ws)
    done: list[ContactKey] = []
    answering: set[str] = set()
    refused: list[str] = []
    for key in keys:
        if load_state(ws, key).state is ContactState.DO_NOT_CONTACT:
            # an opt-out is only undone one at a time, with its confirmation code
            text = "resume_alone" if role == "admin" else "dnc_admin_only"
            refused.append(t(text, lang, name=_name(ws, key), number=str(key)))
            continue
        if resume_contact(ws, key, by=actor, now=now):
            answering.add(str(key))
        done.append(key)
    lines: list[str] = []
    if done:
        lines.append(t("resume_all_back", lang))
        lines += _listing(ws, [_resumed_line(ws, key) for key in done])
        lines += _after_resume(ws, done, answering)
    return CommandResult("\n".join(lines + refused))


def _resume(
    ws: Workspace, cmd: Command, role: Role, actor: str, now: datetime, confirmed: bool
) -> CommandResult:
    lang = _lang(ws)
    if cmd.args and _is_everyone(cmd.args[0]):
        if role != "admin":
            return CommandResult(t("resume_all_admin_only", lang))
        if len(cmd.args) > 1:
            # "everyone except 2" must never resume number 2
            return CommandResult(t("resume_all_extra", lang))
        return _resume_all(ws, actor, now)
    whom, guidance, unclear = _split_guidance(ws, cmd.tail)
    if unclear:
        number = whom.strip() if unclear == "guidance_colon" else ""
        return CommandResult(t(unclear, lang, number=number, limit=str(GUIDANCE_MAX)))
    if guidance and cmd.cut:
        return CommandResult(t("message_cut", lang))
    targets = _targets(ws, whom)
    keys: list[ContactKey] = []
    if not targets:
        entries = queue_entries(ws)
        if not entries:
            return CommandResult(t("resume_nobody", lang))
        if len(entries) > 1:
            return CommandResult(t("resume_need_queue", lang))
        keys.append(ContactKey.parse(entries[0].contact))
    resolve = _resolve_listed if len(targets) > 1 else _resolve
    for target in targets:
        found, problem = resolve(ws, target)
        if found is None:
            result = _problem(ws, problem or "not_found")
            if len(targets) > 1:
                note = t("resume_nothing_changed", lang, target=target)
                return CommandResult(f"{note}\n{result.text}")
            if len(cmd.args) > 1:
                return CommandResult(f"{result.text}\n{t('guidance_hint', lang)}")
            return result
        if found not in keys:
            keys.append(found)
    if len(keys) > 1:
        return _resume_many(ws, keys, role, actor, now)
    key = keys[0]
    opted_out = load_state(ws, key).state is ContactState.DO_NOT_CONTACT
    if opted_out and role != "admin":
        return CommandResult(t("dnc_admin_only", lang, name=_name(ws, key)))
    if opted_out and not confirmed:
        # the code is for THIS customer: a queue position could point at someone else by then
        pinned = f"/devolver {key}: {guidance}" if guidance else f"/devolver {key}"
        bound = parse_command(pinned) or cmd
        code = issue_confirmation(ws, actor, bound, now)
        return CommandResult(
            t("confirm_resume", lang, name=_name(ws, key), number=str(key), code=code)
        )
    try:
        answering = resume_contact(
            ws, key, by=actor, now=now, override_opt_out=opted_out and confirmed
        )
    except OptedOut:
        return CommandResult(t("dnc_admin_only", lang, name=_name(ws, key)))
    keep(ws, key, guidance, by=actor, now=now)
    lines = [t("resume_done", lang, name=_name(ws, key))]
    if load_config(ws).get("paused"):
        lines.append(t("resume_still_paused", lang))
    count = unanswered(ws, key)
    if answering:
        lines.append(t("guidance_now" if guidance else "answering_left", lang))
    else:
        if count:
            lines.append(t("unanswered_count", lang, count=str(count)))
            lines.append(t("unanswered_hint", lang, number=str(key)))
        if guidance:
            lines.append(t("guidance_next", lang))
    return CommandResult("\n".join(lines))


def _takeover(ws: Workspace, cmd: Command, now: datetime) -> CommandResult:
    lang = _lang(ws)
    if not cmd.args:
        return CommandResult(t("usage", lang))
    key, problem = _resolve(ws, cmd.tail)
    if key is None:
        return _problem(ws, problem or "not_found")
    mark_takeover(ws, key, utc_iso(now))
    drop_drafts_for(ws, str(key))
    drop_outbox_for(ws, str(key))  # a person speaks now: nothing the assistant queued goes out
    text = t("takeover_done", lang, name=_name(ws, key), number=str(key))
    return CommandResult(text, resume=str(key))


def _send(ws: Workspace, cmd: Command, role: Role, now: datetime) -> CommandResult:
    lang = _lang(ws)
    if not cmd.args or not cmd.args[0].isdigit():
        return CommandResult(t("send_needs_number", lang))
    number = int(cmd.args[0])
    draft = next((d for d in list_drafts(ws) if d["n"] == number), None)
    if draft is None:
        return CommandResult(t("send_unknown", lang, n=str(number)))
    target = ContactKey.parse(draft["contact"])
    if load_state(ws, target).state is ContactState.DO_NOT_CONTACT:
        pop_draft(ws, number)
        return CommandResult(t("dnc_blocked", lang, name=_name(ws, target)))
    if load_config(ws).get("paused") and role != "admin":
        return CommandResult(t("paused_admin_only", lang))
    replacement = cmd.rest.strip()
    if replacement and cmd.cut:
        return CommandResult(t("message_cut", lang))
    if draft.get("blocked") and not replacement:
        return CommandResult(t("send_blocked", lang, n=str(number)))
    if draft.get("closes") and draft.get("after") != last_customer_message(ws, target):
        pop_draft(ws, number)
        return CommandResult(
            t("draft_stale", lang, n=str(number), name=_name(ws, target), number=str(target))
        )
    pop_draft(ws, number)
    key = ContactKey.parse(draft["contact"])
    text = replacement or draft["text"]
    record = load_state(ws, key)
    stamps = list(record.counters.get("replies", []))[-99:] + [utc_iso(now)]
    save_state(ws, key, replace(record, counters={**record.counters, "replies": stamps}))
    append_line(
        ws,
        key,
        role="attendant" if replacement else "assistant",
        text=text,
        event_id=f"reply-{draft['event_id']}",
        at=utc_iso(now),
    )
    reply = Reply(draft["contact"], draft.get("quote_message_id"), text, draft["event_id"])
    done = t("send_done", lang, name=_name(ws, key))
    if draft.get("closes") and load_state(ws, key).state is ContactState.HANDOFF:
        resume_contact(ws, key, by="draft", now=now)
        done = f"{done} {t('send_closed', lang)}"
    return CommandResult(done, [reply])


def _line_label(lang: Literal["pt", "en"], role: str) -> str:
    key = {
        "contact": "who_contact",
        "assistant": "who_assistant",
        "attendant_native": "who_attendant",
    }
    return t(key.get(role, "who_other"), lang)


def _contact_card(ws: Workspace, cmd: Command) -> CommandResult:
    lang = _lang(ws)
    if not cmd.tail:
        return CommandResult(t("usage", lang))
    key, problem = _resolve(ws, cmd.tail)
    if key is None:
        return _problem(ws, problem or "not_found")
    record = load_state(ws, key)
    card = Card.load(ws, key)
    lines = [
        t(
            "contact_header",
            lang,
            name=_name(ws, key),
            number=str(key),
            state=record.state.value,
            language=record.language or "?",
        ),
        card.render() or t("contact_no_facts", lang),
        t("contact_recent", lang),
    ]
    recent = [ln for ln in read_lines(ws, key) if ln.kind == "message"][-3:]
    lines += [f"{_line_label(lang, ln.role)}: {ln.text[:200]}" for ln in recent]
    return CommandResult("\n".join(lines))


def _thread(ws: Workspace, cmd: Command) -> CommandResult:
    lang = _lang(ws)
    if not cmd.args:
        return CommandResult(t("usage", lang))
    key, problem = _resolve(ws, cmd.args[0])
    if key is None:
        return _problem(ws, problem or "not_found")
    count = 10
    if len(cmd.args) > 1 and cmd.args[1].isdigit():
        count = max(1, min(30, int(cmd.args[1])))
    lines = [ln for ln in read_lines(ws, key) if ln.kind == "message"][-count:]
    if not lines:
        return CommandResult(t("thread_empty", lang))
    return CommandResult(
        "\n".join(f"{_line_label(lang, ln.role)}: {ln.text[:300]}" for ln in lines)
    )


def _note(ws: Workspace, cmd: Command, role: Role, now: datetime) -> CommandResult:
    lang = _lang(ws)
    if len(cmd.args) < 2:
        return CommandResult(t("usage", lang))
    if cmd.cut:
        return CommandResult(t("message_cut", lang))
    key, problem = _resolve(ws, cmd.args[0])
    if key is None:
        return _problem(ws, problem or "not_found")
    card = Card.load(ws, key)
    taken = [int(fact.key[5:]) for fact in card.facts() if re.fullmatch(r"note_\d+", fact.key)]
    number = 1 + max(taken, default=0)  # never reuse a number a trimmed note once had
    card.merge([Fact(f"note_{number:03d}", clean_fact_value(cmd.rest), role, utc_iso(now))])
    card.save()
    return CommandResult(t("note_saved", lang, name=_name(ws, key)))


def _contacts_list(ws: Workspace, cmd: Command) -> CommandResult:
    lang = _lang(ws)
    keys = contact_keys(ws)
    needle = _fold(cmd.tail)
    rows = []
    for key in keys:
        state = load_state(ws, key).state.value
        if (
            needle
            and needle not in _fold(_name(ws, key))
            and needle not in state
            and needle not in str(key)
        ):
            continue
        rows.append(t("contacts_line", lang, name=_name(ws, key), number=str(key), state=state))
    return CommandResult("\n".join(rows[:40]) if rows else t("contacts_empty", lang))


def _admins(ws: Workspace) -> CommandResult:
    lang = _lang(ws)
    return CommandResult(
        t("admins_list", lang, lines="\n".join(sorted(Registry.load(ws).numbers())))
    )


def _admin_add(
    ws: Workspace, cmd: Command, actor: str, message_id: str | None, now: datetime
) -> CommandResult:
    lang = _lang(ws)
    if not cmd.args:
        return CommandResult(t("usage", lang))
    try:
        key = ContactKey.parse(cmd.args[0])
        name = " ".join(cmd.args[1:]) or None
        added = Registry.load(ws).add(
            str(key), name, by=actor, via="whatsapp", message_id=message_id, now=now
        )
    except InvalidContactKey:
        return CommandResult(t("invalid_number", lang))
    except ConnectedNumberNeedsConfigurator:
        return CommandResult(t("connected_number_refused_over_whatsapp", lang))
    except (NotAnAdministrator, ConnectedNumberNeedsConfirmation):
        return CommandResult(t("usage", lang))
    return CommandResult(t("admin_added" if added else "admin_exists", lang, number=str(key)))


def _admin_remove(
    ws: Workspace, cmd: Command, actor: str, message_id: str | None, now: datetime
) -> CommandResult:
    lang = _lang(ws)
    if not cmd.args:
        return CommandResult(t("usage", lang))
    try:
        key = ContactKey.parse(cmd.args[0])
        removed = Registry.load(ws).remove(str(key), by=actor, message_id=message_id, now=now)
    except InvalidContactKey:
        return CommandResult(t("invalid_number", lang))
    except LastAdministratorError:
        return CommandResult(t("admin_last", lang))
    except NotAnAdministrator:
        return CommandResult(t("usage", lang))
    return CommandResult(t("admin_removed" if removed else "admin_unknown", lang, number=str(key)))


# --- teaching and knowledge -------------------------------------------------------------


def _slug(topic: str) -> str:
    folded = re.sub(r"[^a-z0-9]+", "-", _fold(topic)).strip("-")
    slug = folded[:40]
    # "index" would be the index itself on a disk that does not tell the cases apart
    return "assunto-index" if slug == "index" else slug or "assunto"


def _capture_path(ws: Workspace) -> Path:
    return ws.path("capture.json")


def _index_path(ws: Workspace) -> Path:
    return ws.path("knowledge", "INDEX.md")


def _index_lines(ws: Workspace) -> list[str]:
    try:
        return _index_path(ws).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []


def _write_index(ws: Workspace, lines: list[str]) -> None:
    path = _index_path(ws)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _set_index_entry(ws: Workspace, old: str | None, new: str, description: str) -> None:
    lines = [ln for ln in _index_lines(ws) if not (old and ln.startswith(f"- {old}:"))]
    lines = [ln for ln in lines if not ln.startswith(f"- {new}:")]
    lines.append(f"- {new}: {description}")
    _write_index(ws, lines)


def _teach(ws: Workspace, cmd: Command, actor: str, now: datetime) -> CommandResult:
    lang = _lang(ws)
    if not cmd.tail:
        return CommandResult(t("usage", lang))
    left = _keep_unfinished(ws)
    write_json_atomic(
        _capture_path(ws),
        {"actor": actor, "topic": cmd.tail, "slug": _slug(cmd.tail), "started_at": utc_iso(now)},
    )
    answer = t("teach_started", lang, topic=cmd.tail)
    return CommandResult("\n".join([answer, *(t("teach_left_open", lang, path=p) for p in left)]))


def _keep_unfinished(ws: Workspace) -> list[str]:
    """What was said and never finished with /pronto is the team's: it must not come out later
    with something else."""
    kept = []
    for inbox in sorted(ws.path("knowledge", "internal", "_inbox", "x").parent.glob("*.md")):
        if not inbox.read_text(encoding="utf-8").strip():
            inbox.unlink()
            continue
        slug = _subject(ws, inbox.stem) or inbox.stem
        keep_for_the_team(ws, slug, inbox, titled=False)
        kept.append(f"internal/{slug}.md")
    return kept


def capture_text(ws: Workspace, actor: str, text: str, now: datetime) -> CommandResult | None:
    """Free text from the administrator who is teaching. Anything else is not for this module."""
    data = read_json(_capture_path(ws), {})
    if not isinstance(data, dict) or data.get("actor") != actor or "slug" not in data:
        return None
    if data.get("finished") or parse_command(text) is not None:
        return None
    inbox = ws.path("knowledge", "internal", "_inbox", f"{data['slug']}.md")
    inbox.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(inbox, "a", encoding="utf-8") as handle:
        handle.write(text.strip() + "\n\n")
    return CommandResult(t("teach_got", _lang(ws)))


def _pending_path(ws: Workspace, slug: str) -> Path:
    """What was taught about a subject customers already hear, until someone says who it is for."""
    return ws.path("knowledge", "internal", "_pending", f"{slug}.md")


def _dated_lines(body: str, now: datetime) -> str:
    """Added lines carry the day: where they differ from what was there, the newest is followed."""
    day = now.astimezone().date().isoformat()
    spoken = (line.strip().removeprefix("- ").strip() for line in body.splitlines())
    return "".join(f"- ({day}) {line}\n" for line in spoken if line)


def _append(path: Path, lines: str, heading: str) -> None:
    before = path.read_text(encoding="utf-8").rstrip("\n") if path.is_file() else heading
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(f"{before}\n{lines}" if before else lines, encoding="utf-8")


def _added_lines(path: Path) -> str:
    return "".join(
        f"{line}\n"
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("# ")
    )


def _done(ws: Workspace, actor: str, now: datetime) -> CommandResult:
    lang = _lang(ws)
    data = read_json(_capture_path(ws), {})
    if not isinstance(data, dict) or "slug" not in data or data.get("finished"):
        return CommandResult(t("teach_none", lang))
    slug = str(data["slug"])
    topic = str(data["topic"])
    inbox = ws.path("knowledge", "internal", "_inbox", f"{slug}.md")
    body = inbox.read_text(encoding="utf-8") if inbox.exists() else ""
    inbox.unlink(missing_ok=True)
    data.update(finished=True)
    if not body.strip():
        write_json_atomic(_capture_path(ws), data)  # closed: later messages are not captured
        return CommandResult(t("teach_nothing", lang))
    slug = _subject(ws, slug) or slug  # a file written with capitals is the same subject
    internal = ws.path("knowledge", "internal", f"{slug}.md")
    public = ws.path("knowledge", f"{slug}.md")
    pending = _pending_path(ws, slug)
    hidden = _hidden_path(ws, slug)
    kind = "addition" if any(p.exists() for p in (public, internal, pending, hidden)) else "new"
    if kind == "new":
        filed = f"# {topic}\n\n{body}"
        internal.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        internal.write_text(filed, encoding="utf-8")
        _set_index_entry(ws, None, f"internal/{slug}.md", f"{topic}: {_first_line(body)}")
        answer = t("teach_filed", lang, path=f"internal/{slug}.md")
    else:
        old = ""
        if pending.is_file():  # nobody said who it was for: it is the team's
            keep_for_the_team(ws, slug, pending)
            old = "\n" + t("teach_old_filed", lang, path=f"internal/{slug}.md")
        filed = f"# {topic}\n{_dated_lines(body, now)}"
        _append(pending, filed, "")
        if public.exists():
            answer = t("teach_added_public", lang, path=f"{slug}.md") + old
        else:
            where = f"internal/{slug}.md" if internal.exists() else f"internal/_hidden/{slug}.md"
            answer = t("teach_added_internal", lang, path=where) + old
    data.update(last=slug, by=actor, done_at=utc_iso(now), kind=kind, filed=filed)
    write_json_atomic(_capture_path(ws), data)
    return CommandResult(answer)


def _first_line(text: str) -> str:
    return (text.strip().splitlines() or [""])[0][:60]


def _hidden_path(ws: Workspace, slug: str) -> Path:
    """What customers used to hear. Kept apart from the team's notes, so that bringing it back
    can never bring them along."""
    return ws.path("knowledge", "internal", "_hidden", f"{slug}.md")


def _described(ws: Workspace, *paths: str) -> str | None:
    for path in paths:
        for line in _index_lines(ws):
            if line.startswith(f"- {path}: "):
                return line[len(f"- {path}: ") :]
    return None


def _subject(ws: Workspace, name: str) -> str | None:
    """The exact subject a person named, spelled as its file is: never a piece of one. The names
    come from the folders, because a disk that does not tell capitals apart would accept any."""
    typed = re.sub(r"(?i)\.md$", "", name.strip().removeprefix("internal/"))
    folders = (ws.path("knowledge", "internal", "x").parent, ws.path("knowledge", "x").parent)
    kept = (_pending_path(ws, "x").parent, _hidden_path(ws, "x").parent)
    stems = {
        path.stem
        for folder in (*folders, *kept)
        for path in folder.glob("*.md")
        if path.stem.casefold() != "index"
    }
    for wanted in (typed, _slug(typed)):
        if wanted in stems:
            return wanted
        alike = [stem for stem in stems if stem.casefold() == wanted.casefold()]
        if len(alike) == 1:
            return alike[0]
    return None


def _publish(
    ws: Workspace, cmd: Command, actor: str, now: datetime, *, public: bool
) -> CommandResult:
    lang = _lang(ws)
    data = read_json(_capture_path(ws), {})
    data = data if isinstance(data, dict) else {}
    if cmd.tail:
        slug = _subject(ws, cmd.tail)
        if slug is None:
            return CommandResult(t("kb_missing", lang))
    else:
        slug = data.get("last")
        if not slug:
            return CommandResult(t("teach_none", lang))
        done_at = data.get("done_at")
        fresh = bool(done_at) and now - parse_iso(str(done_at)) <= PUBLISH_BY_ITSELF
        # making something public by surprise cannot be taken back; hiding it can
        if public and not (fresh and data.get("by") == actor):
            return CommandResult(t("teach_name_it", lang, name=str(slug)))
    internal = ws.path("knowledge", "internal", f"{slug}.md")
    shared = ws.path("knowledge", f"{slug}.md")
    pending = _pending_path(ws, slug)
    hidden = _hidden_path(ws, slug)
    if public:
        added = not cmd.tail and data.get("kind") == "addition"
        if not cmd.tail:
            source = pending if added else internal
            if data.get("published") and shared.is_file() and not pending.is_file():
                return CommandResult(t("teach_public", lang, path=f"{slug}.md"))  # sent twice
            if added and not source.is_file():
                return CommandResult(t("teach_name_it", lang, name=slug))
            if source.is_file() and source.read_text(encoding="utf-8") != data.get("filed"):
                # something else was written there since: it was not what the person just said
                return CommandResult(t("teach_changed", lang, name=slug))
        # hidden text comes back only by itself: never along with, or on top of, newer text
        restored = hidden.is_file() and not pending.is_file() and not shared.is_file()
        old = ""
        if restored:
            _restore(ws, slug, hidden, shared)
        elif hidden.is_file() and pending.is_file():  # replaced: it stays with the team
            keep_for_the_team(ws, slug, hidden)
            old = " " + t("teach_old_hidden", lang, path=f"internal/{slug}.md")
        if pending.is_file():
            lines = _added_lines(pending)
            if shared.is_file():
                _append(shared, lines, "")
            else:
                shutil.move(str(pending), str(shared))
                # described by what is published, never by what stayed with the team
                said = re.sub(r"^- \(\d{4}-\d{2}-\d{2}\) ", "", _first_line(lines))
                _set_index_entry(ws, None, f"{slug}.md", f"{slug}: {said}")
            pending.unlink(missing_ok=True)
        elif internal.is_file() and not restored:
            if shared.is_file():
                # a note kept for the team beside a public subject is never published by name
                return CommandResult(t("teach_both", lang, path=f"{slug}.md"))
            description = _described(ws, f"internal/{slug}.md") or slug
            shutil.move(str(internal), str(shared))
            _set_index_entry(ws, f"internal/{slug}.md", f"{slug}.md", description)
        elif not shared.is_file():
            return CommandResult(t("teach_none", lang))
        if slug == data.get("last"):
            write_json_atomic(_capture_path(ws), {**data, "published": True})
        return CommandResult(t("teach_public", lang, path=f"{slug}.md") + old)
    added = pending.is_file()
    if added:
        keep_for_the_team(ws, slug, pending)
    if shared.is_file():
        if added and not cmd.tail:
            return CommandResult(t("teach_addition_internal", lang, path=f"{slug}.md", name=slug))
        replaced = hidden.is_file()
        _hide(ws, slug, shared, hidden)
        answer = t("teach_hidden", lang, name=slug)
        if replaced:
            answer += " " + t("teach_old_hidden", lang, path=f"internal/{slug}.md")
        return CommandResult(answer)
    if hidden.is_file() and not added:
        return CommandResult(t("teach_hidden", lang, name=slug))
    return CommandResult(t("teach_internal", lang, path=f"internal/{slug}.md"))


def _hide(ws: Workspace, slug: str, shared: Path, hidden: Path) -> None:
    description = _described(ws, f"{slug}.md") or slug
    if hidden.is_file():  # what was hidden before has since been replaced: it is the team's
        keep_for_the_team(ws, slug, hidden)
    hidden.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    shutil.move(str(shared), str(hidden))
    _set_index_entry(ws, f"{slug}.md", f"internal/_hidden/{slug}.md", description)


def _restore(ws: Workspace, slug: str, hidden: Path, shared: Path) -> None:
    listed = f"internal/_hidden/{slug}.md"
    description = _described(ws, f"{slug}.md", listed) or slug
    shutil.move(str(hidden), str(shared))
    _set_index_entry(ws, listed, f"{slug}.md", description)


def _kb_entries(ws: Workspace) -> list[tuple[str, str]]:
    found = (re.match(r"^-\s+([\w./-]+\.md):\s*(.*)$", line) for line in _index_lines(ws))
    return [(m.group(1), m.group(2)) for m in found if m]


def _kb_matches(ws: Workspace, needle: str) -> list[str]:
    """The exact file, else every file with that name, else every name holding the piece."""
    needle = _fold(needle)
    paths = [path for path, _ in _kb_entries(ws)]
    exact = [p for p in paths if _fold(p) == needle]
    if exact:
        return exact
    names = {
        p: _fold(p.removeprefix("internal/").removeprefix("_hidden/").removesuffix(".md"))
        for p in paths
    }
    return [p for p in paths if names[p] == needle] or [p for p in paths if needle in names[p]]


def _addition_goes_with(ws: Workspace, path: str) -> bool:
    """Deleting the team's file of a subject that is not public also deletes what waits."""
    slug = path.removeprefix("internal/").removesuffix(".md")
    return (
        path == f"internal/{slug}.md"
        and _pending_path(ws, slug).is_file()
        and not ws.path("knowledge", f"{slug}.md").exists()
    )


def _kb(ws: Workspace, cmd: Command, confirmed: bool) -> CommandResult:
    lang = _lang(ws)
    args = list(cmd.args)
    removing = bool(args) and _fold(args[0]) in _REMOVE_WORDS
    if removing:
        args = args[1:]
    if not args:
        lines = [t("kb_header", lang)]
        for path, description in _kb_entries(ws):
            visibility = t("kb_internal" if path.startswith("internal/") else "kb_public", lang)
            lines.append(
                t("kb_line", lang, path=path, visibility=visibility, description=description)
            )
        return CommandResult("\n".join(lines))
    matches = _kb_matches(ws, " ".join(args))
    if not matches:
        return CommandResult(t("kb_missing", lang))
    if len(matches) > 1:
        return CommandResult(t("kb_several", lang, paths=", ".join(matches)))
    path = matches[0]
    if removing:
        answer = t("kb_removed", lang, path=path)
        slug = path.removeprefix("internal/").removesuffix(".md")
        pending = _pending_path(ws, slug)
        goes_with_it = _addition_goes_with(ws, path)
        ws.path("knowledge", path).unlink(missing_ok=True)
        _write_index(ws, [ln for ln in _index_lines(ws) if not ln.startswith(f"- {path}:")])
        if goes_with_it:
            pending.unlink()
        elif pending.is_file() and not path.startswith("internal/"):
            keep_for_the_team(ws, slug, pending)
            answer += " " + t("kb_kept_addition", lang, path=f"internal/{slug}.md")
        return CommandResult(answer)
    listed = ws.path("knowledge", path)
    if not listed.is_file():
        return CommandResult(t("kb_missing", lang))
    return CommandResult(listed.read_text(encoding="utf-8")[:800])


def _sources(
    ws: Workspace, cmd: Command, actor: str, now: datetime, confirmed: bool
) -> CommandResult:
    lang = _lang(ws)
    registry = SourceRegistry.load(ws)
    names = {s.name for s in registry.all()}
    if not cmd.args:
        if not names:
            return CommandResult(t("sources_empty", lang))
        lines = [
            t("sources_line", lang, name=s.name, cls=t(f"cls_{s.cls.value}", lang), mode=s.mode)
            for s in registry.all()
        ]
        return CommandResult("\n".join(lines + [t("sources_class_help", lang)]))
    name = cmd.args[0]
    if name not in names:
        return CommandResult(t("sources_unknown", lang, name=name))
    if len(cmd.args) < 2 or _fold(cmd.args[1]) not in _CLASS_WORDS:
        return CommandResult(t("sources_class_help", lang))
    cls = _CLASS_WORDS[_fold(cmd.args[1])]
    current = registry.get(name)
    assert current is not None
    try:
        registry.classify(
            name,
            cls,
            mode=current.mode,
            live_tools=current.live_tools,
            personal=current.personal,
            confirmed=confirmed,
        )
    except NeedsConfirmation:
        code = issue_confirmation(ws, actor, cmd, now)
        return CommandResult(t("confirm_ask", lang, code=code))
    except WriteToolError:
        return CommandResult(t("sources_write", lang))
    return CommandResult(t("sources_changed", lang, name=name, cls=t(f"cls_{cls.value}", lang)))


# --- pause, forget, settings ------------------------------------------------------------


def _pause(ws: Workspace, cmd: Command, now: datetime) -> CommandResult:
    lang = _lang(ws)
    if not cmd.args or (len(cmd.args) == 1 and _is_everyone(cmd.args[0])):
        config = load_config(ws)
        config["paused"] = True
        save_config(ws, config)
        return CommandResult(t("paused_all", lang))
    key, problem = _resolve(ws, cmd.tail)
    if key is None:
        return _problem(ws, problem or "not_found")
    pause_unless_opted_out(ws, key, reason="paused_by_admin", at=utc_iso(now))
    drop_drafts_for(ws, str(key))
    drop_outbox_for(ws, str(key))
    text = t("paused_one", lang, name=_name(ws, key), number=str(key))
    return CommandResult(text, resume=str(key))


def _activate(ws: Workspace) -> CommandResult:
    """Lift the general pause and nothing else: a stopped conversation stays as it is."""
    lang = _lang(ws)
    config = load_config(ws)
    if not config.get("paused"):
        return CommandResult(t("not_paused", lang))
    config["paused"] = False
    save_config(ws, config)
    return CommandResult(f"{t('resume_all_unpaused', lang)} {t('resume_all_next', lang)}")


def _erase_from(root: Path, key: ContactKey) -> None:
    """Remove one customer from a workspace tree (the live one, or a copy a migration made)."""
    directory = root / "contacts" / str(key)
    if directory.exists():
        shutil.rmtree(directory)
    escalation = root / "escalations" / f"{key}.json"
    if escalation.exists():
        escalation.unlink()
    outage.forget(root, key)
    drafts_path = root / "drafts.json"
    drafts = read_json(drafts_path, {})
    if isinstance(drafts, dict) and drafts.get("drafts"):
        drafts["drafts"] = [d for d in drafts["drafts"] if d.get("contact") != str(key)]
        write_json_atomic(drafts_path, drafts)
    for folder in (root / "queue" / "pending", root / "queue" / "leased"):
        for path in folder.glob("*.json") if folder.is_dir() else []:
            payload = read_json(path, {})
            item = payload.get("item", payload) if isinstance(payload, dict) else {}
            if item.get("contact") == str(key):
                path.unlink()
    outbox = root / "outbox"
    for path in outbox.glob("*.json") if outbox.is_dir() else []:
        op = read_json(path, {})
        if isinstance(op, dict) and str(key) in (op.get("contact"), op.get("to")):
            path.unlink()
    # the personal assistant's errands with this person: the conversation and the cards go, and an
    # open errand stops with them (its queued messages were removed above)
    thread = root / "errands" / "threads" / f"{key}.jsonl"
    if thread.exists():
        thread.unlink()
    for card_file in (root / "errands").glob("er-*.json") if (root / "errands").is_dir() else []:
        card = read_json(card_file, {})
        if isinstance(card, dict) and card.get("card", {}).get("counterpart_number") == str(key):
            card_file.unlink()


def forget_contact(ws: Workspace, key: ContactKey, actor: str, now: datetime) -> None:
    """Erase what the assistant kept about one customer, and leave a trace that it happened."""
    _erase_from(ws.root, key)
    backups = ws.root / "backup"
    for snapshot in backups.iterdir() if backups.is_dir() else []:
        if snapshot.is_dir():
            _erase_from(snapshot, key)  # a copy made before a migration keeps the customer too
    append_jsonl(
        ws.path("audit.log"),
        {"at": utc_iso(now), "action": "forget", "number": str(key), "by": actor},
    )


def _forget(ws: Workspace, cmd: Command, actor: str, now: datetime) -> CommandResult:
    lang = _lang(ws)
    if not cmd.args:
        return CommandResult(t("usage", lang))
    try:
        key = ContactKey.parse(cmd.args[0])
    except InvalidContactKey:
        return CommandResult(t("invalid_number", lang))
    forget_contact(ws, key, actor, now)
    return CommandResult(t("forgotten", lang, number=str(key)))


# agents that cannot run a customer turn without tools: a person must approve every answer
NO_RUNNER_HARNESSES = frozenset({"claude-desktop", "antigravity"})


def _mode(ws: Workspace, cmd: Command) -> CommandResult:
    lang = _lang(ws)
    word = _fold(cmd.args[0]) if cmd.args else ""
    config = load_config(ws)
    if word in ("assistido", "assist", "assisted", "sombra", "shadow"):
        config["mode"] = "assist"
    elif word in ("automatico", "auto", "automatic", "ativo", "live"):
        if config.get("harness") in NO_RUNNER_HARNESSES:
            return CommandResult(t("mode_auto_unavailable", lang))
        config["mode"] = "auto"
    else:
        return CommandResult(t("mode_help", lang))
    save_config(ws, config)
    return CommandResult(
        t(
            "mode_set",
            lang,
            mode=t("mode_auto" if config["mode"] == "auto" else "mode_assist", lang),
        )
    )


def _lang_command(ws: Workspace, cmd: Command) -> CommandResult:
    typed = _fold(cmd.args[0]) if cmd.args else ""
    word = _LANGUAGE_WORDS.get(typed, typed)
    if word not in ("pt", "en"):
        return CommandResult(t("lang_help", _lang(ws)))
    config = load_config(ws)
    config["lang"] = word
    save_config(ws, config)
    return CommandResult(t("lang_set", word))  # type: ignore[arg-type]


def _resume_setting(policy: Policy, lang: Literal["pt", "en"]) -> str:
    minutes = policy.auto_resume_after_minutes
    if (
        isinstance(minutes, int)
        and not isinstance(minutes, bool)
        and minutes >= AUTO_RESUME_MIN_MINUTES
    ):
        return f"{minutes} min"
    return "desligado" if lang == "pt" else "off"


def _policy(ws: Workspace) -> CommandResult:
    p = Policy.load(ws)
    proposals = ws.path("policy-proposals.md")
    count = proposals.read_text(encoding="utf-8").count("\n## ") if proposals.exists() else 0
    return CommandResult(
        t(
            "policy_text",
            _lang(ws),
            contact=str(p.pack_budget_contact),
            admin=str(p.pack_budget_admin),
            days=str(p.raw_retention_days),
            per_hour=str(p.reply_cap_per_hour),
            per_day=str(p.reply_cap_per_day),
            reminder=str(p.handoff_reminder_hours),
            resume=_resume_setting(p, _lang(ws)),
            proposals=str(count),
        )
    )


# --- entry point ------------------------------------------------------------------------


def _refusal(ws: Workspace, role: Role) -> CommandResult:
    allowed = "\n".join(
        t(f"help_{name}", _lang(ws))
        for name in _HELP_ORDER
        if role in AUTHORIZATION.get(name, frozenset())
    )
    return CommandResult(t("refused_admin_only", _lang(ws), allowed=allowed))


def _ask_confirmation(ws: Workspace, cmd: Command, actor: str, now: datetime) -> CommandResult:
    """Say what is about to be deleted, and bind the code to exactly that."""
    lang = _lang(ws)
    if cmd.name == "kb":
        args = [a for a in cmd.args[1:]]
        if not args:
            return CommandResult(t("usage", lang))
        matches = _kb_matches(ws, " ".join(args))
        if len(matches) != 1:
            return _kb(ws, cmd, False) if matches else CommandResult(t("kb_missing", lang))
        pinned = parse_command(f"/conhecimento remover {matches[0]}") or cmd
        code = issue_confirmation(ws, actor, pinned, now)
        key_name = "confirm_kb_addition" if _addition_goes_with(ws, matches[0]) else "confirm_kb"
        return CommandResult(t(key_name, lang, path=matches[0], code=code))
    if not cmd.args:
        return CommandResult(t("usage", lang))
    try:
        key = ContactKey.parse(cmd.args[0])
    except InvalidContactKey:
        return CommandResult(t("invalid_number", lang))
    name = _name(ws, key) if (ws.root / "contacts" / str(key)).is_dir() else str(key)
    who = str(key) if name == str(key) else f"{name} ({key})"
    code = issue_confirmation(ws, actor, cmd, now)
    text = "confirm_forget" if cmd.name == "forget" else "confirm_admin_remove"
    return CommandResult(t(text, lang, who=who, code=code))


def run_command(
    ws: Workspace,
    role: Role,
    actor: str,
    cmd: Command,
    now: datetime,
    *,
    message_id: str | None = None,
    confirmed: bool = False,
) -> CommandResult:
    if not authorize(cmd, role):
        return _refusal(ws, role)
    lang = _lang(ws)
    if cmd.name == "confirm":
        pending = confirm(ws, actor, cmd.args[0] if cmd.args else "", now)
        if pending is None:
            return CommandResult(t("confirm_invalid", lang))
        return run_command(ws, role, actor, pending, now, message_id=message_id, confirmed=True)
    if needs_confirmation(cmd) and not confirmed:
        return _ask_confirmation(ws, cmd, actor, now)
    everything = bool(cmd.args) and _fold(cmd.args[0]) in ("tudo", "all")
    handlers = {
        "help": lambda: CommandResult(_help(ws, role, everything=everything)),
        "status": lambda: CommandResult(_status(ws, role, now)),
        "queue": lambda: _queue_result(ws, role),
        "admins": lambda: _admins(ws),
        "policy": lambda: _policy(ws),
        "done": lambda: _done(ws, actor, now),
        "public": lambda: _publish(ws, cmd, actor, now, public=True),
        "internal": lambda: _publish(ws, cmd, actor, now, public=False),
        "resume": lambda: _resume(ws, cmd, role, actor, now, confirmed),
        "takeover": lambda: _takeover(ws, cmd, now),
        "send": lambda: _send(ws, cmd, role, now),
        "contact": lambda: _contact_card(ws, cmd),
        "thread": lambda: _thread(ws, cmd),
        "note": lambda: _note(ws, cmd, role, now),
        "contacts": lambda: _contacts_list(ws, cmd),
        "admin_add": lambda: _admin_add(ws, cmd, actor, message_id, now),
        "admin_remove": lambda: _admin_remove(ws, cmd, actor, message_id, now),
        "teach": lambda: _teach(ws, cmd, actor, now),
        "kb": lambda: _kb(ws, cmd, confirmed),
        "save": lambda: CommandResult(save_note(ws, cmd.args, now, lang)),
        "sources": lambda: _sources(ws, cmd, actor, now, confirmed),
        "pause": lambda: _pause(ws, cmd, now),
        "activate": lambda: _activate(ws),
        "forget": lambda: _forget(ws, cmd, actor, now),
        "mode": lambda: _mode(ws, cmd),
        "lang": lambda: _lang_command(ws, cmd),
    }
    return handlers[cmd.name]()


def parse_when(stamp: str) -> datetime:
    return parse_iso(stamp)


_ = json  # kept for callers that import the module for its JSON helpers
