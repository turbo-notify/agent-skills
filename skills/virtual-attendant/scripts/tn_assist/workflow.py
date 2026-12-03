"""The steps of a cycle that both the command line and the runner use.

Nothing here talks to the network or to a model. A caller gives it a decision as text and gets
actions back, or runs a console item and gets the answers to the commands in it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from tn_assist.apply import (
    Action,
    Say,
    apply_compaction,
    apply_contact_decision,
    parse_compaction,
    parse_decision,
)
from tn_assist.assistant import apply_errand_decision, apply_owner_decision, run_owner_item
from tn_assist.assistant_pack import parse_errand_decision, parse_owner_decision
from tn_assist.commands import authorize, is_read_only, parse_command
from tn_assist.config import load_config
from tn_assist.console import capture_text, exact_command, run_command
from tn_assist.i18n import Lang, t
from tn_assist.memory import (
    Policy,
    compaction_chunk,
    needs_compaction,
    read_lines_at,
)
from tn_assist.paths import ContactKey, Workspace
from tn_assist.pending import accepted, forget, model_may_propose, propose
from tn_assist.proposals import (
    keep_drafts,
    proposed_draft,
)
from tn_assist.queue import WorkItem, complete, enqueue, mark_handled
from tn_assist.remember import keep_notes, proposed_note
from tn_assist.threads import thread_path
from tn_assist.waiting import display_name

MESSAGE_LIMIT = 4000


def _lang(ws: Workspace) -> Lang:
    return "en" if load_config(ws).get("lang") == "en" else "pt"


def queue_compaction(ws: Workspace, item: WorkItem, now: datetime) -> None:
    """When the transcript has outgrown its window, ask for a summary of the oldest part."""
    assert item.contact is not None
    key = ContactKey.parse(item.contact)
    policy = Policy.load(ws)
    if needs_compaction(ws, key, policy):
        chunk = compaction_chunk(ws, key, policy)
        if chunk:
            ids = (chunk[0].event_id, chunk[-1].event_id)
            enqueue(ws, WorkItem.new("compaction", item.contact, ids, now))


def _holds(reply: str, command: str) -> bool:
    """The answer already shows this exact command, not a longer one that starts the same way."""
    return re.search(re.escape(command) + r"(?!\w|[ ,]*\d)", reply) is not None


def _ends_with(reply: str, command: str) -> bool:
    """The answer shows the command once, and it is the last thing said: any words after it
    would read as part of it."""
    word = command.split()[0]
    closing = r"""[.!?)"'*`\s]*"""
    return (
        reply.count(word) == 1
        and re.search(re.escape(command) + closing + r"\Z", reply) is not None
    )


def _joined(parts: list[str]) -> list[str]:
    """As few WhatsApp messages as the length limit allows."""
    messages: list[str] = []
    for part in parts:
        if messages and len(messages[-1]) + len(part) + 2 <= MESSAGE_LIMIT:
            messages[-1] = f"{messages[-1]}\n\n{part}"
        else:
            messages.append(part)
    return messages


def apply_decision_text(
    ws: Workspace, item: WorkItem, raw: str, now: datetime, published: str = ""
) -> list[Action]:
    """A model's answer for ``item`` as actions; completes the item. Raises ``InvalidDecision``."""
    if item.kind == "compaction":
        apply_compaction(ws, item, parse_compaction(raw), now)
        complete(ws, item.id)
        return []
    if item.kind == "owner":
        return apply_owner_decision(ws, item, parse_owner_decision(raw), now)
    if item.kind == "errand":
        return apply_errand_decision(ws, item, parse_errand_decision(raw), now)
    role: Literal["contact", "admin", "attendant"] = item.kind
    decision = parse_decision(role, raw)
    actions: list[Action] = []
    if item.kind == "contact":
        auto = load_config(ws).get("mode") == "auto"
        actions = apply_contact_decision(
            ws, item, decision, now, mode="auto" if auto else "assist", published=published
        )
        queue_compaction(ws, item, now)
    else:
        console_role: Literal["admin", "attendant"] = (
            "admin" if item.kind == "admin" else "attendant"
        )
        actor = item.contact or "self"
        to = actor if item.kind == "admin" else "self"
        reply = decision.reply
        said = decision.reply  # the model's own words; a hint printed by code is not part of them
        question = ""  # the words that ask for a yes
        forget(ws, actor)  # this answer replaces whatever was asked before
        if decision.command:
            # The model read text written by customers. It may only run what changes nothing;
            # anything else goes back to the person as a command they must send themselves.
            cmd = parse_command(decision.command)
            if cmd is not None and authorize(cmd, console_role):
                if is_read_only(cmd):
                    result = run_command(ws, console_role, actor, cmd, now)
                    actions += [Say(to, result.text, resume=result.resume), *result.actions]
                else:
                    shown = bool(reply) and _holds(reply or "", cmd.raw)
                    hint = ""
                    pinned = (
                        exact_command(ws, cmd)
                        if model_may_propose(cmd) and not decision.drafts and not decision.remember
                        else None
                    )
                    if pinned:
                        # kept and shown by number: a position or a name could mean someone
                        # else by the time of the yes
                        target, exact = pinned
                        propose(ws, actor, exact, item.id)
                        plain = shown and exact == cmd.raw
                        if cmd.name == "resume":  # it may carry words: nothing may follow it
                            plain = plain and _ends_with(reply or "", exact)
                        words = "or_yes" if plain else "suggest_yes"
                        name = display_name(ws, target)
                        hint = question = t(words, _lang(ws), command=exact, name=name)
                    elif not shown:
                        hint = t("suggest_command", _lang(ws), command=cmd.raw)
                    if hint:
                        reply = f"{reply}\n{hint}" if reply else hint
        drafts = keep_drafts(ws, decision.drafts, item.id, now, _lang(ws))
        # exactly one thing was shown that a yes could mean: sending that draft or saving that line
        alone = not decision.command and len(decision.drafts) + len(decision.remember) == 1
        if alone and decision.drafts:
            number = proposed_draft(ws, item.id)
            send = parse_command(f"/enviar {number}") if number else None
            if send:
                propose(ws, actor, send.raw, item.id)
                question = t("draft_yes", _lang(ws))
                drafts.append(question)
        # what was asked to be remembered: only a proposal, shown in the helper's own words
        if decision.remember:
            if console_role == "admin":
                drafts += keep_notes(ws, decision.remember, item.id, now, _lang(ws))
                note = proposed_note(ws, item.id, now) if alone else None
                save = parse_command(f"/gravar {note}") if note else None
                if save:
                    propose(ws, actor, save.raw, item.id)
                    question = t("note_yes", _lang(ws))
                    drafts.append(question)
            else:
                drafts.append(t("keep_admin_only", _lang(ws)))
        if not reply and not drafts and not actions and decision.read_pages:
            reply = t("console_pages_unread", _lang(ws))
        for index, text in enumerate(_joined([reply, *drafts] if reply else drafts)):
            # the first message opens with the model's own words: the conversation keeps those,
            # not the draft notices or the command hint that code prints after (or instead of) them
            arms = item.id if question and question in text else None
            if said and index == 0:
                actions.append(Say(to, text, thread=item.kind, kept=said, arms=arms))
            else:
                actions.append(Say(to, text, arms=arms))
    complete(ws, item.id)
    return actions


@dataclass
class ConsoleOutcome:
    actions: list[Action] = field(default_factory=list)
    needs_model: bool = False


def run_console_item(ws: Workspace, item: WorkItem, now: datetime) -> ConsoleOutcome:
    """Run each command line of an administrator, attendant or owner item; free text is left to a
    model."""
    if item.kind == "owner":
        owner_actions, needs_model = run_owner_item(ws, item, now)
        return ConsoleOutcome(owner_actions, needs_model)
    role: Literal["admin", "attendant"] = "admin" if item.kind == "admin" else "attendant"
    actor = item.contact or "self"
    to = actor if item.kind == "admin" else "self"
    lines = {ln.event_id: ln for ln in read_lines_at(thread_path(ws, item.kind, item.contact))}
    outcome = ConsoleOutcome()
    for event_id in item.event_ids:
        if event_id in item.handled_ids:
            continue
        line = lines.get(event_id)
        if line is None:
            mark_handled(ws, item.id, event_id)
            continue
        captured = capture_text(ws, actor, line.text, now) if item.kind == "admin" else None
        if captured is not None:
            outcome.actions.append(Say(to, captured.text))
            mark_handled(ws, item.id, event_id)
            continue
        agreed = accepted(ws, actor, line.text, line.at)  # a yes to what the console proposed
        cmd = parse_command(line.text)
        if cmd is not None:
            cmd = replace(cmd, cut=line.truncated or not line.hydrated)
        cmd = cmd or agreed
        if cmd is None:
            outcome.needs_model = True
            continue
        forget(ws, actor)  # its result stands below any question asked before
        result = run_command(ws, role, actor, cmd, now, message_id=line.message_id)
        outcome.actions += [Say(to, result.text, resume=result.resume), *result.actions]
        mark_handled(ws, item.id, event_id)
    if not outcome.needs_model:
        complete(ws, item.id)
    return outcome
