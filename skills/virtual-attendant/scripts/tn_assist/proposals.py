"""Drafts the console model wrote because a person asked to answer a customer.

The model never sends. Each draft is checked like any message to a customer, kept, and shown in
full with the command that sends it.
"""

from __future__ import annotations

from datetime import datetime

from tn_assist.apply import (
    ProposedDraft,
    add_console_draft,
    list_drafts,
)
from tn_assist.egress import check_egress, quotes_another_customer
from tn_assist.i18n import Lang, t
from tn_assist.paths import ContactKey, InvalidContactKey, Workspace
from tn_assist.sanitize import clean_fact_value
from tn_assist.state import ContactState, load_state
from tn_assist.waiting import display_name, messages, team_numbers


def _refusal(ws: Workspace, draft: ProposedDraft, lang: Lang) -> tuple[ContactKey | None, str]:
    """The customer a draft is for, or why it cannot exist."""
    try:
        key = ContactKey.parse(draft.to)
    except InvalidContactKey:
        return None, t("draft_unknown", lang)
    if str(key) in team_numbers(ws):
        return None, t("draft_team", lang)
    if not (ws.root / "contacts" / str(key)).is_dir() or not any(
        line.role == "contact" for line in messages(ws, key)
    ):
        return None, t("draft_unknown", lang)
    if load_state(ws, key).state is ContactState.DO_NOT_CONTACT:
        return None, t("why_opted_out", lang)
    verdict = check_egress(ws, draft.text, contact=key)
    if not verdict.ok:
        return None, _holds(verdict.reasons, lang)
    if quotes_another_customer(ws, draft.text, contact=key):
        return None, _holds(("other_contact",), lang)
    return key, ""


def _holds(reasons: tuple[str, ...], lang: Lang) -> str:
    """What the refused text holds, as a clause that stands after "I did not create the draft"."""
    return t("draft_holds", lang, why=", ".join(t(f"egress_{reason}", lang) for reason in reasons))


def keep_drafts(
    ws: Workspace,
    drafts: tuple[ProposedDraft, ...],
    seed: str,
    now: datetime,
    lang: Lang,
) -> list[str]:
    """One text per draft for the person who asked: the draft with its send command, or why not."""
    shown = []
    for index, draft in enumerate(drafts):
        key, why_not = _refusal(ws, draft, lang)
        if key is None:
            target = clean_fact_value(draft.to, 40)
            shown.append(t("draft_refused", lang, number=target, why=why_not))
            continue
        kept = add_console_draft(ws, key, draft.text, f"{seed}-draft{index}", now)
        text = t(
            "draft_notice",
            lang,
            n=str(kept.number),
            name=display_name(ws, key),
            number=str(key),
            text=draft.text,
        )
        if load_state(ws, key).state is ContactState.HANDOFF:
            text += "\n" + t("draft_closes", lang)
        shown.append(text)
    return shown


def proposed_draft(ws: Workspace, seed: str) -> int | None:
    """The number of the first draft this turn kept, when it kept one that may be sent as is."""
    for draft in list_drafts(ws):
        if draft.get("event_id") == f"{seed}-draft0" and not draft.get("blocked"):
            return int(draft["n"])
    return None
