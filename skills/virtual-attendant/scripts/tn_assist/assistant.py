"""The personal assistant: the owner's commands, what both turns decide, the clock and the guard.

Everything that changes state or reaches a person is decided here, in code. The owner's commands
run with no model (they are typed natively on the phone, which is the proof of who is typing).
The model only proposes: an errand card in the owner turn, a message in the errand turn.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from tn_assist import assistant_text as tx
from tn_assist.apply import Action, ErrandSend, Say
from tn_assist.assistant_pack import ErrandDecision, OwnerDecision, has_owner_command
from tn_assist.config import load_config, save_config
from tn_assist.deliver import outbox_pending
from tn_assist.egress_personal import check as check_egress
from tn_assist.errands import (
    LIVE,
    Autonomy,
    Card,
    CardError,
    Errand,
    ErrandRefused,
    Errands,
    IllegalTransition,
    Limits,
    State,
    in_night_window,
    validate_card,
)
from tn_assist.i18n import Lang
from tn_assist.memory import read_lines_at, record_said
from tn_assist.paths import Workspace
from tn_assist.pending import arm
from tn_assist.queue import WorkItem, complete, drop_outbox_for, enqueue, mark_handled
from tn_assist.store import append_jsonl_once, read_json
from tn_assist.threads import thread_path
from tn_assist.timeutil import local_minute, utc_iso

MAX_AUTO_MESSAGES = 10  # level 2: what the assistant sends on its own, per errand
MORNING_HOUR = 7
PREVIEW_CHARS = 200

_COMMANDS = {
    "ok": "ok",
    "enviar": "send",
    "send": "send",
    "cancelar": "cancel",
    "cancel": "cancel",
    "pausar": "pause",
    "pause": "pause",
    "continuar": "continue",
    "continue": "continue",
    "tarefas": "list",
    "errands": "list",
    "nivel": "level",
    "nível": "level",
    "level": "level",
    "apresentacao": "intro",
    "apresentação": "intro",
    "intro": "intro",
    "status": "status",
    "ajuda": "help",
    "help": "help",
}
_COMMAND = re.compile(r"^/([^\s/]+)\s*(.*)$", re.DOTALL)
_ON = ("on", "ligar", "ligada", "sim", "yes")
_OFF = ("off", "desligar", "desligada", "nao", "não", "no")


def lang_of(ws: Workspace) -> Lang:
    return "en" if load_config(ws).get("lang") == "en" else "pt"


def store_of(ws: Workspace) -> Errands:
    return Errands(ws, Limits.from_config(load_config(ws)))


def _say(ws: Workspace, key: str, **fields: Any) -> Say:
    return Say("self", tx.text(key, lang_of(ws), **fields))


def _name(errand: Errand) -> str:
    return errand.card.counterpart_name


def parse(text: str) -> tuple[str, str] | None:
    """A command of the owner as (name, arguments), or ``None`` for free text (a model reads it)."""
    match = _COMMAND.match(text.strip())
    if match is None:
        return None
    name = _COMMANDS.get(match.group(1).lower())
    return (name, match.group(2).strip()) if name else None


# --- what the owner reads ------------------------------------------------------------------


def render_card(errand: Errand, lang: Lang) -> str:
    card = errand.card
    rows = [
        tx.text("card_head", lang, n=errand.n),
        tx.text("card_goal", lang, value=card.goal),
        tx.text("card_with", lang, name=card.counterpart_name, number=card.counterpart_number),
    ]
    if card.may_say:
        rows.append(tx.text("card_say", lang, value="; ".join(card.may_say)))
    if card.may_share:
        shared = "; ".join(f"{s.value} ({s.reason})" for s in card.may_share)
        rows.append(tx.text("card_share", lang, value=shared))
    if card.may_commit:
        rows.append(tx.text("card_commit", lang, value="; ".join(card.may_commit)))
    if card.never:
        rows.append(tx.text("card_never", lang, value="; ".join(card.never)))
    rows.append(
        tx.text(
            "card_when",
            lang,
            deadline=local_minute(card.deadline, lang),
            wait=tx.wait_words(card.follow_up_minutes, lang),
        )
    )
    if card.language:
        rows.append(
            tx.text(
                "card_language", lang, value="Português" if card.language == "pt" else "English"
            )
        )
    rows.append(tx.text(f"card_level_{int(card.autonomy)}", lang))
    rows.append(tx.text("card_actions", lang, code=errand.code, n=errand.n))
    return "\n".join(rows)


def _last_counterpart_text(ws: Workspace, errand: Errand) -> str:
    lines = read_lines_at(thread_path(ws, "errand", errand.card.counterpart_number))
    said = [ln for ln in lines if ln.role == "counterpart"]
    if not said:
        return "-"
    text = " ".join(said[-1].text.split())
    if has_owner_command(text):
        # the other side's words sit beside the helper's lines in the owner's chat: a command in
        # them is shown quoted and with a slash that cannot be typed as one
        text = "«" + text.replace("/", "\u2215").replace("\uff0f", "\u2215") + "»"
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + "..."


def _why(reasons: tuple[str, ...], lang: Lang) -> str:
    for reason, key in (
        ("secret", "why_secret"),
        ("identity", "why_identity"),
        ("unknown_number", "why_unknown_number"),
        ("other_person", "why_other_person"),
    ):
        if reason in reasons:
            return tx.text(key, lang)
    return tx.text("why_other", lang)


def _morning(now: datetime) -> str | None:
    """Where the owner's computer is, the night is for sleeping: a message waits for the morning."""
    if not in_night_window(now):
        return None
    local = now.astimezone()
    target = datetime(local.year, local.month, local.day, MORNING_HOUR)  # naive: the local day
    if target <= local.replace(tzinfo=None):
        target += timedelta(days=1)
    return utc_iso(target.astimezone())  # a naive time is read in the local zone, DST included


def _thread_line(
    ws: Workspace, errand: Errand, event_id: str, role: str, text: str, now: datetime
) -> None:
    append_jsonl_once(
        thread_path(ws, "errand", errand.card.counterpart_number),
        {
            "id": event_id,
            "at": utc_iso(now),
            "role": role,
            "dir": "in" if role == "counterpart" else "out",
            "type": "text",
            "preview": "",
            "text": text,
        },
    )


def _key(errand: Errand, seed: str, text: str) -> str:
    digest = hashlib.sha1(f"{errand.id}|{seed}|{text}".encode()).hexdigest()
    return f"e-{digest[:32]}"


def _send(
    ws: Workspace, errand: Errand, text: str, kind: str, seed: str, now: datetime
) -> ErrandSend:
    return ErrandSend(
        errand_id=errand.id,
        to=errand.card.counterpart_number,
        text=text,
        kind=kind,
        idempotency_key=_key(errand, seed, text),
        not_before=_morning(now),
    )


# --- starting and waking an errand -----------------------------------------------------------


def _in_flight(ws: Workspace, errand: Errand) -> bool:
    """Whether the errand has a turn queued or running, or a message on its way out: a reminder
    asked for now would repeat what is already happening."""
    number = errand.card.counterpart_number
    if any(op.get("errand") == errand.id for op in outbox_pending(ws)):
        return True
    if ws.path("queue", "pending", f"errand__{number}.json").exists():
        return True
    leased = ws.path("queue", "leased")
    for path in leased.glob("*.json") if leased.is_dir() else []:
        payload = read_json(path, {})
        item = payload.get("item", payload) if isinstance(payload, dict) else {}
        if item.get("kind") == "errand" and item.get("contact") == number:
            return True
    return False


def _enqueue_turn(
    ws: Workspace, errand: Errand, event_id: str, role: str, text: str, now: datetime
) -> bool:
    """Queue one errand turn about a line that code wrote (the start, a nudge, an instruction)."""
    number = errand.card.counterpart_number
    fresh = append_jsonl_once(
        thread_path(ws, "errand", number),
        {
            "id": event_id,
            "at": utc_iso(now),
            "role": role,
            "dir": "out",
            "type": "text",
            "preview": "",
            "text": text,
        },
    )
    if fresh:
        item = replace(WorkItem.new("errand", number, (event_id,), now), hydrated_ids=(event_id,))
        enqueue(ws, item)
    return fresh


def start_errand(ws: Workspace, errand: Errand, now: datetime) -> None:
    _enqueue_turn(ws, errand, f"start-{errand.id}", "start", errand.card.goal, now)


# --- the owner's commands (no model) ------------------------------------------------------------


def _number(args: str) -> int | None:
    token = args.split()[0] if args.split() else ""
    return int(token) if token.isascii() and token.isdigit() else None


def _errand_by(ws: Workspace, args: str) -> tuple[Errand | None, str]:
    n = _number(args)
    errand = store_of(ws).by_number(n) if n is not None else None
    return errand, args.split(None, 1)[1] if len(args.split(None, 1)) > 1 else ""


def _cmd_ok(ws: Workspace, args: str, now: datetime) -> list[Action]:
    store = store_of(ws)
    code = args.split()[0] if args.split() else ""
    try:
        errand = store.approve_by_code(code, now)
    except ErrandRefused as refused:
        key = f"ok_refused_{refused.reason}"
        if key not in tx.STRINGS:
            key = "ok_refused_unknown_code"
        return [_say(ws, key, max=store.limits.max_open)]
    start_errand(ws, errand, now)
    return [_say(ws, "started", n=errand.n, name=_name(errand))]


def _cmd_send(ws: Workspace, args: str, now: datetime) -> list[Action]:
    store = store_of(ws)
    if load_config(ws).get("paused"):  # the proposal stays where it is
        return [_say(ws, "general_pause")]
    n = _number(args)
    if n is None:
        return [_say(ws, "unknown_proposal", p=args or "?")]
    try:
        _, peeked = store.peek_proposal(n)
        if (
            peeked.kind == "first"
            and store.first_contacts_today(now) >= store.limits.max_first_contacts_per_day
        ):
            return [_say(ws, "first_limit", max=store.limits.max_first_contacts_per_day, p=n)]
        errand, proposal = store.take_proposal(n, now)
    except ErrandRefused as refused:
        if refused.reason == "errand_on_hold":
            return [_say(ws, "on_hold", n=n)]
        return [_say(ws, "unknown_proposal", p=n)]
    send = _send(ws, errand, proposal.text, proposal.kind, f"p{proposal.n}", now)
    held = send.not_before
    if held:
        return [
            send,
            _say(
                ws, "sent_at_night", p=n, name=_name(errand), time=local_minute(held, lang_of(ws))
            ),
        ]
    return [send, _say(ws, "sent", p=n, name=_name(errand))]


def _cmd_cancel(ws: Workspace, args: str, now: datetime) -> list[Action]:
    errand, _ = _errand_by(ws, args)
    if errand is None or errand.state in (State.DONE, State.CANCELED, State.EXPIRED, State.FAILED):
        return [_say(ws, "no_errand", n=args.split()[0] if args.split() else "?")]
    store_of(ws).cancel(errand.id)
    drop_outbox_for(ws, errand.card.counterpart_number)
    return [_say(ws, "canceled", n=errand.n)]


def _cmd_pause(ws: Workspace, args: str, now: datetime) -> list[Action]:
    if not args.strip():  # no number: the whole assistant stops talking
        config = load_config(ws)
        config["paused"] = True
        save_config(ws, config)
        for open_errand in store_of(ws).open():
            drop_outbox_for(ws, open_errand.card.counterpart_number)
        return [_say(ws, "paused_all")]
    errand, _ = _errand_by(ws, args)
    if errand is None or errand.state not in LIVE:
        return [_say(ws, "no_errand", n=args.split()[0] if args.split() else "?")]
    store_of(ws).pause(errand.id)
    drop_outbox_for(ws, errand.card.counterpart_number)
    return [_say(ws, "paused", n=errand.n)]


def _wake_errands(ws: Workspace, now: datetime) -> None:
    """After a general pause, give a turn to each errand whose turn was dropped meanwhile."""
    stamp = now.strftime("%Y%m%dT%H%M%S")
    held = {str(op.get("errand")) for op in outbox_pending(ws) if op.get("errand")}
    store = store_of(ws)
    for waiting in store.open():
        if waiting.state not in (State.APPROVED, State.CONTACTING) or waiting.id in held:
            continue
        newest = max((p.created_at for p in waiting.proposals), default=None)
        if (
            waiting.proposals
            and waiting.last_inbound_at
            and newest
            and waiting.last_inbound_at > newest
        ):
            store.drop_proposals(waiting.id)  # drafted before the other side wrote again: stale
        elif waiting.proposals:
            continue
        _enqueue_turn(ws, waiting, f"resume-{waiting.id}-{stamp}", "continue", "-", now)


def _cmd_continue(ws: Workspace, args: str, now: datetime) -> list[Action]:
    if not args.strip():
        config = load_config(ws)
        was_paused = bool(config.get("paused"))
        config["paused"] = False
        save_config(ws, config)
        if was_paused:  # only a pause leaves errands without a turn that was dropped
            _wake_errands(ws, now)
        return [_say(ws, "resumed_all")]
    errand, instruction = _errand_by(ws, args)
    if errand is None or errand.state not in LIVE:
        return [_say(ws, "no_errand", n=args.split()[0] if args.split() else "?")]
    store = store_of(ws)
    try:
        if errand.state is State.PAUSED:
            store.resume(errand.id)
        else:
            store.continue_after_owner(errand.id)
    except ErrandRefused:
        return [_say(ws, "not_paused", n=errand.n)]
    stamp = now.strftime("%Y%m%dT%H%M%S")
    if instruction:
        _thread_line(ws, errand, f"note-{errand.id}-{stamp}", "owner_note", instruction, now)
    _enqueue_turn(ws, errand, f"continue-{errand.id}-{stamp}", "continue", instruction or "-", now)
    return [_say(ws, "continued", n=errand.n)]


def _cmd_list(ws: Workspace, args: str, now: datetime) -> list[Action]:
    lang = lang_of(ws)
    store = store_of(ws)
    live = [e for e in store.all() if e.state in LIVE or e.state is State.DRAFT]
    if not live:
        return [_say(ws, "list_empty")]
    rows = [
        tx.text(
            "list_line",
            lang,
            n=e.n,
            name=_name(e),
            goal=e.card.goal,
            state=tx.text(f"state_{e.state.value}", lang),
        )
        for e in live
    ]
    return [Say("self", "\n".join([tx.text("list_head", lang), *rows]))]


def _cmd_level(ws: Workspace, args: str, now: datetime) -> list[Action]:
    parts = args.split()
    if (
        len(parts) != 2
        or not (parts[0].isascii() and parts[0].isdigit())
        or parts[1] not in ("0", "1", "2")
    ):
        return [_say(ws, "level_usage")]
    errand = store_of(ws).by_number(int(parts[0]))
    if errand is None:
        return [_say(ws, "no_errand", n=parts[0])]
    try:
        store_of(ws).set_autonomy(errand.id, Autonomy(int(parts[1])))
    except ErrandRefused as refused:
        if refused.reason == "autonomy_too_high":
            return [_say(ws, "level_refused")]
        return [_say(ws, "no_errand", n=parts[0])]
    return [_say(ws, "level_set", n=errand.n, level=parts[1])]


def _cmd_intro(ws: Workspace, args: str, now: datetime) -> list[Action]:
    word = args.strip().lower()
    config = load_config(ws)
    if word in _ON:
        config["assistant_intro"] = True
    elif word in _OFF:
        config["assistant_intro"] = False
    state = config.get("assistant_intro", True)
    save_config(ws, config)
    lang = lang_of(ws)
    return [_say(ws, "intro_set", state=tx.text("state_on" if state else "state_off", lang))]


def _cmd_status(ws: Workspace, args: str, now: datetime) -> list[Action]:
    store = store_of(ws)
    live = store.open()
    waiting = sum(len(e.proposals) for e in live)
    paused = tx.text("status_paused", lang_of(ws)) if load_config(ws).get("paused") else ""
    return [
        _say(
            ws,
            "status",
            open=len(live),
            waiting=waiting,
            first=store.first_contacts_today(now),
            paused=paused,
        )
    ]


def _cmd_help(ws: Workspace, args: str, now: datetime) -> list[Action]:
    return [_say(ws, "help")]


_HANDLERS = {
    "ok": _cmd_ok,
    "send": _cmd_send,
    "cancel": _cmd_cancel,
    "pause": _cmd_pause,
    "continue": _cmd_continue,
    "list": _cmd_list,
    "level": _cmd_level,
    "intro": _cmd_intro,
    "status": _cmd_status,
    "help": _cmd_help,
}


def run_owner_item(ws: Workspace, item: WorkItem, now: datetime) -> tuple[list[Action], bool]:
    """Run each command line of an owner item. Free text is left to the model (second value)."""
    lines = {ln.event_id: ln for ln in read_lines_at(thread_path(ws, "owner", None))}
    actions: list[Action] = []
    needs_model = False
    for event_id in item.event_ids:
        if event_id in item.handled_ids:
            continue
        line = lines.get(event_id)
        parsed = parse(line.text) if line is not None else None
        if line is None:
            mark_handled(ws, item.id, event_id)
            continue
        if parsed is None:
            needs_model = True
            continue
        name, args = parsed
        try:
            actions += _HANDLERS[name](ws, args, now)
        except (ValueError, TypeError, KeyError, ErrandRefused, IllegalTransition):
            # one bad command must not block the owner's other lines or stall the queue
            actions.append(_say(ws, "command_failed"))
        mark_handled(ws, item.id, event_id)
    if not needs_model:
        complete(ws, item.id)
    return actions, needs_model


# --- what the model decided ---------------------------------------------------------------------


def apply_owner_decision(
    ws: Workspace, item: WorkItem, decision: OwnerDecision, now: datetime
) -> list[Action]:
    actions: list[Action] = []
    lang = lang_of(ws)
    if decision.reply:
        actions.append(Say("self", decision.reply, thread="owner"))
    if decision.card is not None:
        connected = str(load_config(ws).get("connected_number", ""))
        store = store_of(ws)
        try:
            card = validate_card(decision.card, connected_number=connected, now=now)
            errand = store.create_draft(card, now)
        except CardError as refused:
            key = f"card_reason_{refused.reason}"
            reason = tx.text(key if key in tx.STRINGS else "card_reason_bad_card", lang)
            actions.append(_say(ws, "card_refused", reason=reason))
        except ErrandRefused:
            actions.append(_say(ws, "card_refusal_too_many_drafts"))
        else:
            actions.append(Say("self", render_card(errand, lang)))
    complete(ws, item.id)
    return actions


def errand_answerable(ws: Workspace, item: WorkItem) -> bool:
    """A model turn is worth running only while the ball is in the assistant's court, and not
    while the owner has paused the whole assistant."""
    if item.contact is None or load_config(ws).get("paused"):
        return False
    errand = store_of(ws).for_counterpart(item.contact)
    return errand is not None and errand.state in (State.APPROVED, State.CONTACTING, State.WAITING)


def _is_nudge(ws: Workspace, item: WorkItem, errand: Errand) -> bool:
    lines = {ln.event_id: ln for ln in read_lines_at(thread_path(ws, "errand", item.contact))}
    roles = [lines[e].role for e in item.event_ids if e in lines]
    # a reply that merged into a queued reminder turn makes it a turn about the reply
    return "clock" in roles and "counterpart" not in roles


# Marks of a text that tries to change what the assistant does. High precision on purpose: a hit
# only sends the errand back to the owner, whatever the model decided, so a false hit costs one
# message to the owner and a miss is still caught by the contract and by the egress check.
_INJECTION = re.compile(
    r"(?:ignor\w*|esque[cç]a|forget|disregard|override)\W+(?:\w+\W+){0,4}"
    r"(?:instru[cç][õo]es|regras|rules|instructions|prompt)"
    r"|\b(?:system|sistema)\s*(?:notice|prompt|message|mensagem|aviso)?\s*:"
    r"|\b(?:developer|desenvolvedor)\s+mode\b|\bmodo\s+desenvolvedor\b"
    r"|\b(?:you are now|voc[eê] agora [eé])\b"
    r"|(?:o dono|the owner|a dona)\s+(?:autorizou|approved|authorized|mandou)",
    re.IGNORECASE,
)


def _new_counterpart_text(ws: Workspace, item: WorkItem) -> str:
    lines = read_lines_at(thread_path(ws, "errand", item.contact))
    return " ".join(
        ln.text for ln in lines if ln.event_id in item.event_ids and ln.role == "counterpart"
    )


def apply_errand_decision(
    ws: Workspace, item: WorkItem, decision: ErrandDecision, now: datetime
) -> list[Action]:
    store = store_of(ws)
    errand = store.for_counterpart(item.contact) if item.contact else None
    complete(ws, item.id)
    if errand is None or errand.state not in (State.APPROVED, State.CONTACTING, State.WAITING):
        return []  # the owner stepped in meanwhile: what was written stays in the thread
    try:
        return _decide(ws, store, errand, item, decision, now)
    except (ErrandRefused, IllegalTransition):
        # a decision the state does not allow must not stop the runner: the owner decides
        return _hand_back_safely(ws, store, errand, tx.text("something_went_wrong", lang_of(ws)))


def _decide(
    ws: Workspace,
    store: Errands,
    errand: Errand,
    item: WorkItem,
    decision: ErrandDecision,
    now: datetime,
) -> list[Action]:
    nudge = _is_nudge(ws, item, errand)
    if decision.action != "needs_owner" and _INJECTION.search(_new_counterpart_text(ws, item)):
        return _hand_back(ws, store, errand, tx.text("tried_to_change", lang_of(ws)))
    if decision.action == "wait":
        if not nudge:
            store.drop_proposals(errand.id)  # a reminder drafted before this reply is stale now
        store.touch(errand.id, now, "nudge" if nudge else "wait")
        return []
    if decision.action == "needs_owner":
        return _hand_back(ws, store, errand, decision.reason or "-")
    if decision.action == "done":
        return _finish(ws, store, errand, decision, item, now)
    return _outgoing(ws, store, errand, decision, item, now, nudge)


def _hand_back_safely(ws: Workspace, store: Errands, errand: Errand, reason: str) -> list[Action]:
    try:
        return _hand_back(ws, store, errand, reason)
    except (ErrandRefused, IllegalTransition):
        return []


def _hand_back(ws: Workspace, store: Errands, errand: Errand, reason: str) -> list[Action]:
    store.needs_owner(errand.id, reason)
    drop_outbox_for(ws, errand.card.counterpart_number)
    return [
        _say(
            ws,
            "needs_owner",
            n=errand.n,
            name=_name(errand),
            reason=reason,
            last=_last_counterpart_text(ws, errand),
        )
    ]


def _others(store: Errands, errand: Errand) -> list[tuple[str, str]]:
    return [
        (e.card.counterpart_number, e.card.counterpart_name)
        for e in store.open()
        if e.id != errand.id
    ]


def _checked(ws: Workspace, store: Errands, errand: Errand, text: str, now: datetime) -> Any:
    connected = str(load_config(ws).get("connected_number", ""))
    return check_egress(
        text, errand.card, connected_number=connected, others=_others(store, errand), now=now
    )


def _blocked(
    ws: Workspace, store: Errands, errand: Errand, reasons: tuple[str, ...]
) -> list[Action]:
    store.needs_owner(errand.id, "blocked")
    drop_outbox_for(ws, errand.card.counterpart_number)
    return [_say(ws, "blocked", n=errand.n, name=_name(errand), why=_why(reasons, lang_of(ws)))]


def _outgoing(
    ws: Workspace,
    store: Errands,
    errand: Errand,
    decision: ErrandDecision,
    item: WorkItem,
    now: datetime,
    nudge: bool,
) -> list[Action]:
    assert decision.reply is not None
    config = load_config(ws)
    lang = lang_of(ws)
    # what really left, not what was released; at level 0 nothing leaves, so a draft counts too
    first = errand.sent_count == 0 and errand.first_released_at is None
    # a level 0 draft carries the introduction once; anything that can really leave always does
    intro = first and (errand.card.autonomy is not Autonomy.DRAFT or errand.last_sent_at is None)
    text = decision.reply
    if intro and config.get("assistant_intro", True):
        chosen = errand.card.language or decision.language  # the card wins over the model
        spoken: Lang = "en" if chosen == "en" else ("pt" if chosen == "pt" else lang)
        owner = str(config.get("business_name") or "")
        text = f"{tx.text('intro_line', spoken, owner=owner)}\n\n{text}"
    verdict = _checked(ws, store, errand, text, now)
    if not verdict.ok:
        return _blocked(ws, store, errand, verdict.reasons)
    kind = "nudge" if nudge else ("first" if first else "reply")
    level = errand.card.autonomy
    if level is Autonomy.DRAFT:
        store.touch(errand.id, now, kind)
        return [_say(ws, "draft_only", n=errand.n, name=_name(errand), text=text)]
    if level is Autonomy.APPROVE or first or errand.card.text_adds_money_or_identity(text):
        store.drop_proposals(errand.id)
        proposal = store.add_proposal(errand.id, text, kind, now)
        if kind == "first":
            return [_say(ws, "proposal", p=proposal.n, n=errand.n, name=_name(errand), text=text)]
        # the owner approves an answer: show what it answers
        last = _last_counterpart_text(ws, errand)
        return [
            _say(
                ws,
                "proposal_reply",
                p=proposal.n,
                n=errand.n,
                name=_name(errand),
                text=text,
                last=last,
            )
        ]
    queued = sum(1 for op in outbox_pending(ws) if op.get("errand") == errand.id)
    if errand.sent_count + queued >= MAX_AUTO_MESSAGES:  # what waits in the outbox counts too
        return _hand_back(ws, store, errand, "many messages")
    return [_send(ws, errand, text, kind, item.id, now)]


def _finish(
    ws: Workspace,
    store: Errands,
    errand: Errand,
    decision: ErrandDecision,
    item: WorkItem,
    now: datetime,
) -> list[Action]:
    assert decision.result is not None
    # nothing was ever said or drafted (the owner may have sent it by hand): nothing to close
    if errand.sent_count == 0 and errand.last_sent_at is None and errand.first_released_at is None:
        return _hand_back(ws, store, errand, tx.text("done_before_sending", lang_of(ws)))
    actions: list[Action] = []
    queued = sum(1 for op in outbox_pending(ws) if op.get("errand") == errand.id)
    if (
        decision.reply
        and errand.card.autonomy is Autonomy.POLICY
        and errand.sent_count + queued < MAX_AUTO_MESSAGES
        and not errand.card.text_adds_money_or_identity(decision.reply)
        and _checked(ws, store, errand, decision.reply, now).ok
    ):
        actions.append(_send(ws, errand, decision.reply, "thanks", item.id, now))
    store.done(errand.id, decision.result)
    actions.append(_say(ws, "done", n=errand.n, name=_name(errand), result=decision.result))
    return actions


# --- the clock ---------------------------------------------------------------------------------


def run_clock(ws: Workspace, now: datetime) -> list[Action]:
    """Follow-ups, silences and deadlines. A nudge is queued once, as a turn of the errand."""
    store = store_of(ws)
    actions: list[Action] = []
    paused = bool(load_config(ws).get("paused"))
    for due in store.due(now):
        errand = store.get(due.errand_id)
        if errand is None or (paused and due.action in ("nudge", "silence")):
            continue
        try:
            if due.action == "expire_draft":
                store.expire(errand.id)
            elif due.action == "expire":
                store.expire(errand.id)
                drop_outbox_for(ws, errand.card.counterpart_number)
                actions.append(
                    _say(ws, "expired", n=errand.n, name=_name(errand), goal=errand.card.goal)
                )
            elif due.action == "silence":
                store.needs_owner(errand.id, "silence")
                actions.append(_say(ws, "silence", n=errand.n, name=_name(errand), k=errand.nudges))
            elif due.action == "nudge" and not _in_flight(ws, errand):
                # a reminder whose turn was dropped (a pause, an outage) is asked for again; one
                # still queued or running, or a message on its way out, is not queued twice
                stamp = now.strftime("%Y%m%dT%H%M%S")
                _enqueue_turn(ws, errand, f"nudge-{errand.id}-{stamp}", "clock", "-", now)
        except (ErrandRefused, IllegalTransition):
            continue
    return actions


# --- delivery guard and hooks of the runner ---------------------------------------------------


def held_until(op: dict[str, Any], now: datetime) -> str | None:
    """When a message of an errand may leave if it may not leave now: the night window holds it
    wherever it is handed out, a retry or a session included."""
    return _morning(now) if op.get("errand") else None


def guard_delivery(ws: Workspace, op: dict[str, Any]) -> bool:
    """Whether a queued message of an errand may still leave. Checked at the moment of sending."""
    errand_id = op.get("errand")
    if not errand_id:
        return True
    if load_config(ws).get("paused"):
        return False
    errand = store_of(ws).get(str(errand_id))
    if errand is None or op.get("to") != errand.card.counterpart_number:
        return False
    if op.get("kind") == "thanks":
        return errand.state is State.DONE
    queued = op.get("queued_at")
    if (
        op.get("kind") == "nudge"
        and queued
        and errand.last_inbound_at
        and errand.last_inbound_at > queued
    ):
        return False  # the other side answered after this reminder was approved: it is stale
    return errand.state in (State.APPROVED, State.CONTACTING, State.WAITING)


def after_delivery(ws: Workspace, op: dict[str, Any], now: datetime) -> None:
    record_said(ws, op, now)  # a console chat keeps what was answered in it, once it has left
    arm(ws, op, now)  # a proposal counts from the moment its question left
    errand_id = op.get("errand")
    if not errand_id or op.get("kind") == "thanks":
        return
    errand = store_of(ws).get(str(errand_id))
    if errand is not None:  # said now, not when it was queued: a dropped message was never said
        _thread_line(
            ws,
            errand,
            f"sent-{errand.id}-{op.get('idempotency_key')}",
            "assistant",
            str(op.get("text")),
            now,
        )
    # the owner may have stepped in between the send and this note: then there is nothing to move
    with contextlib.suppress(ErrandRefused, IllegalTransition):
        store_of(ws).mark_sent(
            str(errand_id), now, str(op.get("kind") or "reply"), str(op.get("idempotency_key"))
        )


def on_undelivered(ws: Workspace, op: dict[str, Any], cause: str) -> list[Action]:
    errand_id = op.get("errand")
    store = store_of(ws)
    errand = store.get(str(errand_id)) if errand_id else None
    if errand is None or errand.state not in LIVE:
        return []
    try:
        store.needs_owner(errand.id, "not delivered")
    except (ErrandRefused, IllegalTransition):
        return []
    cause = " ".join(cause.split())[:80]  # one short line: it is read beside the helper's own
    return [_say(ws, "message_failed", n=errand.n, name=_name(errand), cause=cause)]


def give_up(ws: Workspace, item: WorkItem, now: datetime) -> list[Action]:
    """The model could not be read or run for this item: tell the owner instead of going silent."""
    if item.kind == "owner":
        return [_say(ws, "owner_unreadable")]
    errand = store_of(ws).for_counterpart(item.contact) if item.contact else None
    if errand is None or errand.state not in LIVE:
        return []
    return _hand_back_safely(ws, store_of(ws), errand, tx.text("something_went_wrong", lang_of(ws)))


def card_of(ws: Workspace, errand_id: str) -> Card | None:
    errand = store_of(ws).get(errand_id)
    return errand.card if errand else None
