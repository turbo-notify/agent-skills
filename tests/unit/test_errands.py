"""Errands: the card, the state machine, the limits and the follow-up clock."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from tests.support import factories as f
from tn_assist.errands import (
    _ALLOWED,
    LIVE,
    TERMINAL,
    Autonomy,
    CardError,
    ErrandRefused,
    Errands,
    IllegalTransition,
    Limits,
    State,
    in_night_window,
    validate_card,
)
from tn_assist.paths import Workspace

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
CLINIC = "5511988887777"


def raw_card(**over: Any) -> dict[str, Any]:
    card: dict[str, Any] = {
        "goal": "Book a dentist appointment next week",
        "counterpart_name": "Clinic Sorriso",
        "counterpart_number": CLINIC,
        "may_say": ["my name is Marina", "free Tuesday afternoon"],
        "may_commit": ["any slot Tuesday 14h to 18h"],
        "never": ["pay anything"],
    }
    card.update(over)
    return card


def card(**over: Any):  # type: ignore[no-untyped-def]
    return validate_card(raw_card(**over), connected_number=f.CONNECTED, now=NOW)


@pytest.fixture()
def errands(tmp_path: Path) -> Errands:
    ws = Workspace.open(tmp_path, f.ORG, f.NUM, create=True)
    return Errands(ws)


def approved(errands: Errands, **over: Any):  # type: ignore[no-untyped-def]
    draft = errands.create_draft(card(**over), NOW)
    return errands.approve_by_code(draft.code, NOW)


# --- the card ----------------------------------------------------------------------------


def test_a_good_card_is_accepted_with_defaults_filled() -> None:
    c = card()
    assert c.counterpart_number == CLINIC
    assert c.autonomy is Autonomy.APPROVE
    assert c.deadline == "2026-12-08T12:00:00Z"
    assert c.follow_up_minutes == 24 * 60


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"surprise": 1}, "unknown_field"),
        ({"goal": ""}, "missing_field"),
        ({"goal": "x" * 301}, "too_long"),
        ({"counterpart_number": "not a number"}, "bad_counterpart"),
        ({"counterpart_number": f.CONNECTED}, "bad_counterpart"),
        ({"counterpart_number": 5511988887777}, "bad_counterpart"),
        ({"deadline": "2026-11-30T12:00:00Z"}, "bad_deadline"),
        ({"deadline": "2027-02-01T12:00:00Z"}, "bad_deadline"),
        ({"deadline": "next week"}, "bad_deadline"),
        ({"follow_up_minutes": 5}, "bad_follow_up"),
        ({"follow_up_minutes": True}, "bad_follow_up"),
        ({"autonomy": 3}, "bad_autonomy"),
        ({"language": "fr"}, "bad_language"),
        ({"may_say": "free text"}, "bad_field"),
        ({"may_say": ["a"] * 11}, "bad_field"),
        ({"may_share": [{"value": "x"}]}, "bad_field"),
    ],
)
def test_a_bad_card_is_refused_whole(over: dict[str, Any], reason: str) -> None:
    with pytest.raises(CardError) as error:
        card(**over)
    assert error.value.reason == reason


def test_a_card_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(CardError):
        validate_card(["goal"], connected_number=f.CONNECTED, now=NOW)


@pytest.mark.parametrize(
    "over",
    [
        {"never": ["pay the deposit by pix"]},
        {"goal": "Ask the bank to unlock my account"},
        {"may_share": [{"value": "12/03/1990", "reason": "the clinic asks for it"}]},
        {"may_commit": ["a deposit up to R$ 50"]},
    ],
)
def test_money_or_identity_never_runs_on_its_own(over: dict[str, Any]) -> None:
    with pytest.raises(CardError) as error:
        card(autonomy=2, **over)
    assert error.value.reason == "autonomy_too_high"
    assert card(autonomy=1, **over).autonomy is Autonomy.APPROVE  # asking each time is fine


def test_a_plain_errand_may_run_on_its_own() -> None:
    assert card(autonomy=2, never=["change the date"]).autonomy is Autonomy.POLICY


def test_the_card_survives_a_round_trip() -> None:
    c = card(may_share=[{"value": "12/03/1990", "reason": "the clinic asks for it"}])
    from tn_assist.errands import Card

    assert Card.from_json(c.to_json()) == c


# --- approval and limits -----------------------------------------------------------------


def test_only_the_right_code_approves(errands: Errands) -> None:
    draft = errands.create_draft(card(), NOW)
    with pytest.raises(ErrandRefused) as error:
        errands.approve_by_code("0000" if draft.code != "0000" else "0001", NOW)
    assert error.value.reason == "unknown_code"
    assert errands.approve_by_code(draft.code, NOW).state is State.APPROVED


def test_a_code_is_used_once(errands: Errands) -> None:
    draft = errands.create_draft(card(), NOW)
    errands.approve_by_code(draft.code, NOW)
    with pytest.raises(ErrandRefused):
        errands.approve_by_code(draft.code, NOW)


def test_a_stale_card_expires_instead_of_starting(errands: Errands) -> None:
    draft = errands.create_draft(card(), NOW)
    with pytest.raises(ErrandRefused) as error:
        errands.approve_by_code(draft.code, NOW + timedelta(hours=25))
    assert error.value.reason == "draft_expired"
    assert errands.get(draft.id).state is State.EXPIRED  # type: ignore[union-attr]


def test_a_draft_is_not_a_counterpart_yet(errands: Errands) -> None:
    errands.create_draft(card(), NOW)
    assert errands.counterparts() == frozenset()


def test_five_open_errands_at_most(errands: Errands) -> None:
    for i in range(5):
        approved(errands, counterpart_number=f"551198888{7000 + i}")
    extra = errands.create_draft(card(counterpart_number="5511977770000"), NOW)
    with pytest.raises(ErrandRefused) as error:
        errands.approve_by_code(extra.code, NOW)
    assert error.value.reason == "too_many_open"


def test_the_owner_can_lower_the_limit_but_not_raise_it() -> None:
    assert Limits.from_config({"errand_max_open": 2}).max_open == 2
    assert Limits.from_config({"errand_max_open": 50}).max_open == 5
    assert Limits.from_config({"errand_max_open": 0}).max_open == 5
    assert Limits.from_config({"errand_max_first_contacts": True}).max_first_contacts_per_day == 5


def test_one_open_errand_per_counterpart(errands: Errands) -> None:
    approved(errands)
    second = errands.create_draft(card(goal="Something else"), NOW)
    with pytest.raises(ErrandRefused) as error:
        errands.approve_by_code(second.code, NOW)
    assert error.value.reason == "counterpart_busy"


def test_an_approved_errand_makes_its_counterpart_routable(errands: Errands) -> None:
    approved(errands)
    assert errands.counterparts() == frozenset({CLINIC})


# --- the state machine -------------------------------------------------------------------


def test_every_state_has_its_edges_and_the_end_states_have_none() -> None:
    assert set(_ALLOWED) == set(State)
    assert all(not _ALLOWED[s] for s in TERMINAL)
    assert all(State.FAILED in _ALLOWED[s] for s in LIVE)


def test_a_finished_errand_cannot_be_reopened(errands: Errands) -> None:
    e = waiting(errands)
    errands.done(e.id, "booked Tuesday 15h")
    with pytest.raises(IllegalTransition):
        errands.cancel(e.id)
    assert errands.counterparts() == frozenset()


def test_the_normal_life_of_an_errand(errands: Errands) -> None:
    e = approved(errands)
    e = errands.mark_sent(e.id, NOW, "first")
    assert e.state is State.WAITING and e.first_sent_at
    e = errands.mark_inbound(e.id, NOW + timedelta(minutes=5))
    assert e.state is State.CONTACTING and e.nudges == 0
    e = errands.mark_sent(e.id, NOW + timedelta(minutes=6), "reply")
    assert e.state is State.WAITING
    e = errands.done(e.id, "booked")
    assert e.state is State.DONE and e.result == "booked"


def test_a_pause_holds_everything_and_a_resume_gives_the_ball_back(errands: Errands) -> None:
    e = approved(errands)
    errands.add_proposal(e.id, "Hello", "first", NOW)
    e = errands.pause(e.id)
    assert e.state is State.PAUSED and not e.proposals
    held = errands.mark_sent(e.id, NOW, "reply", "k1")  # it left before the pause: it still counts
    assert held.state is State.PAUSED and held.sent_count == 1
    e = errands.mark_inbound(e.id, NOW)  # only recorded while paused
    assert e.state is State.PAUSED and e.last_inbound_at
    assert errands.resume(e.id).state is State.CONTACTING


def test_needs_owner_holds_until_the_owner_continues(errands: Errands) -> None:
    e = errands.needs_owner(approved(errands).id, "asks for my national id")
    assert e.state is State.NEEDS_OWNER and e.reason == "asks for my national id"
    assert errands.mark_sent(e.id, NOW, "reply", "k2").state is State.NEEDS_OWNER
    assert errands.continue_after_owner(e.id).state is State.CONTACTING


def test_continue_and_resume_need_the_right_state(errands: Errands) -> None:
    e = approved(errands)
    with pytest.raises(ErrandRefused):
        errands.resume(e.id)
    with pytest.raises(ErrandRefused):
        errands.continue_after_owner(e.id)


# --- proposals held for the owner ----------------------------------------------------------


def test_a_proposal_leaves_once_and_only_when_the_errand_is_not_on_hold(errands: Errands) -> None:
    e = approved(errands)
    p = errands.add_proposal(e.id, "Hello, I would like an appointment", "first", NOW)
    errand, taken = errands.take_proposal(p.n, NOW)
    assert errand.id == e.id and taken.text.startswith("Hello")
    with pytest.raises(ErrandRefused):
        errands.take_proposal(p.n)


def test_a_proposal_numbers_never_repeat(errands: Errands) -> None:
    e = approved(errands)
    first = errands.add_proposal(e.id, "a", "first", NOW)
    errands.take_proposal(first.n)
    assert errands.add_proposal(e.id, "b", "reply", NOW).n == first.n + 1


def test_a_proposal_cannot_leave_while_the_owner_holds_the_errand(errands: Errands) -> None:
    e = approved(errands)
    p = errands.add_proposal(e.id, "Hello", "first", NOW)
    errands.needs_owner(e.id, "asks for money")  # drops pending proposals
    with pytest.raises(ErrandRefused):
        errands.take_proposal(p.n)


# --- the clock ------------------------------------------------------------------------------


def waiting(errands: Errands, **over: Any):  # type: ignore[no-untyped-def]
    e = approved(errands, **over)
    return errands.mark_sent(e.id, NOW, "first")


def test_nothing_is_due_before_the_wait_is_over(errands: Errands) -> None:
    waiting(errands)
    assert errands.due(NOW + timedelta(hours=23)) == []


def test_one_nudge_then_another_then_silence(errands: Errands) -> None:
    e = waiting(errands)
    later = NOW + timedelta(hours=25)
    assert [(d.errand_id, d.action) for d in errands.due(later)] == [(e.id, "nudge")]
    errands.mark_sent(e.id, later, "nudge")
    again = later + timedelta(hours=25)
    assert [d.action for d in errands.due(again)] == ["nudge"]
    errands.mark_sent(e.id, again, "nudge")
    assert errands.get(e.id).nudges == 2  # type: ignore[union-attr]
    last = again + timedelta(hours=25)
    assert [d.action for d in errands.due(last)] == ["silence"]


def test_a_reply_resets_the_count_of_nudges(errands: Errands) -> None:
    e = waiting(errands)
    errands.mark_sent(e.id, NOW + timedelta(hours=25), "nudge")
    e = errands.mark_inbound(e.id, NOW + timedelta(hours=26))
    assert e.nudges == 0


def test_no_nudge_while_a_message_waits_for_the_owner(errands: Errands) -> None:
    e = waiting(errands)
    errands.add_proposal(e.id, "Just checking", "nudge", NOW)
    assert errands.due(NOW + timedelta(hours=30)) == []


def test_no_nudge_at_night_but_the_end_still_comes(errands: Errands) -> None:
    waiting(errands, follow_up_minutes=60)
    night = NOW.replace(hour=23)
    assert in_night_window(night)
    assert errands.due(night) == []
    assert not in_night_window(NOW)


def test_the_deadline_ends_the_errand_whatever_the_state(errands: Errands) -> None:
    e = waiting(errands)
    assert [d.action for d in errands.due(NOW + timedelta(days=8))] == ["expire"]
    errands.expire(e.id)
    assert errands.due(NOW + timedelta(days=9)) == []


def test_an_old_draft_is_due_for_expiry(errands: Errands) -> None:
    draft = errands.create_draft(card(), NOW)
    assert [(d.errand_id, d.action) for d in errands.due(NOW + timedelta(hours=25))] == [
        (draft.id, "expire_draft")
    ]


def test_first_contacts_are_limited_per_day_and_not_at_night(errands: Errands) -> None:
    assert errands.may_send_first(NOW)
    assert not errands.may_send_first(NOW.replace(hour=23))
    small = Errands(errands.ws, Limits(max_open=5, max_first_contacts_per_day=1))
    waiting(small)
    assert not small.may_send_first(NOW)
    assert small.may_send_first(NOW + timedelta(days=1))


def test_a_released_first_message_counts_for_the_day_before_it_is_delivered(
    errands: Errands,
) -> None:
    small = Errands(errands.ws, Limits(max_open=5, max_first_contacts_per_day=1))
    e = approved(small)
    p = small.add_proposal(e.id, "Hello", "first", NOW)
    assert small.may_send_first(NOW)
    small.take_proposal(p.n, NOW)
    assert not small.may_send_first(NOW)


def test_a_draft_or_a_wait_restarts_the_clock_and_a_drafted_nudge_still_counts(
    errands: Errands,
) -> None:
    e = waiting(errands)
    later = NOW + timedelta(hours=25)
    errands.touch(e.id, later, "nudge")
    again = errands.get(e.id)
    assert again is not None and again.nudges == 1 and again.last_sent_at == "2026-12-02T13:00:00Z"
    assert errands.due(later + timedelta(hours=1)) == []


def test_the_sends_are_counted(errands: Errands) -> None:
    e = waiting(errands)
    assert errands.get(e.id).sent_count == 1  # type: ignore[union-attr]


def test_the_store_survives_a_restart(errands: Errands) -> None:
    e = approved(errands)
    again = Errands(errands.ws)
    assert again.get(e.id) == e and again.by_number(e.n) == e


@pytest.mark.parametrize(
    "text",
    [
        "pagando a consulta",
        "transferir o valor",
        "mandar as faturas",
        "depositar uma parte",
        "send my passport copy",
        "pay the invoice",
        "trocar a senha",
        "refund the card",
        "the clinic fee",
    ],
)
def test_money_and_identity_words_count_in_every_form(text: str) -> None:
    with pytest.raises(CardError) as error:
        card(autonomy=2, never=[text])
    assert error.value.reason == "autonomy_too_high"


@pytest.mark.parametrize("text", ["marcar a data", "ask about Tuesday", "confirm the time"])
def test_plain_words_do_not_keep_an_errand_off_level_two(text: str) -> None:
    assert card(autonomy=2, never=[text]).autonomy is Autonomy.POLICY


def test_the_language_of_the_messages_is_part_of_the_card() -> None:
    assert card(language="en").language == "en"
    assert card().language == ""
    from tn_assist.errands import Card

    assert Card.from_json(card(language="pt").to_json()).language == "pt"


def test_telling_the_same_delivery_twice_counts_once(errands: Errands) -> None:
    e = approved(errands)
    once = errands.mark_sent(e.id, NOW, "nudge", "key-1")
    twice = errands.mark_sent(e.id, NOW + timedelta(minutes=1), "nudge", "key-1")
    assert once.sent_count == twice.sent_count == 1 and twice.nudges == 1
    assert errands.mark_sent(e.id, NOW, "reply", "key-2").sent_count == 2
