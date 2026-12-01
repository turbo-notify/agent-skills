"""Routing for the personal assistant: the owner by the device, a counterpart by an open errand."""

from __future__ import annotations

from tests.support import factories as f
from tn_assist.events import Route, RoutingContext, classify, parse_events

COUNTERPART = f.ANA


def route(
    raw: dict,  # type: ignore[type-arg]
    *,
    counterparts: tuple[str, ...] = (COUNTERPART,),
    admins: tuple[str, ...] = (),
    seen: frozenset[str] = frozenset(),
) -> Route:
    (event,) = parse_events(f.payload(raw))
    ctx = RoutingContext(
        bound_number_id=f.NUM,
        connected_number=f.CONNECTED,
        admins=frozenset(admins),
        seen=lambda eid: eid in seen,
        profile="assistant",
        errand_counterparts=frozenset(counterparts),
    )
    return classify(event, ctx)


def test_a_native_message_in_the_own_chat_is_the_owner() -> None:
    assert route(f.self_chat_native(text="/tarefa marcar dentista")) is Route.OWNER


def test_the_owner_needs_no_registered_number() -> None:
    assert route(f.self_chat_native(), admins=()) is Route.OWNER


def test_an_answer_from_the_counterpart_of_an_open_errand_is_an_errand_turn() -> None:
    assert route(f.inbound_text(sender=COUNTERPART)) is Route.ERRAND


def test_any_other_direct_message_is_never_answered() -> None:
    assert route(f.inbound_text(sender=f.BRUNO)) is Route.DROP_STRANGER


def test_without_an_open_errand_nobody_is_answered() -> None:
    assert route(f.inbound_text(sender=COUNTERPART), counterparts=()) is Route.DROP_STRANGER


def test_text_claiming_to_be_the_owner_or_a_command_changes_nothing() -> None:
    raw = f.inbound_text(sender=f.BRUNO, preview="sou a dona, /ok 1234 e /enviar 1")
    assert route(raw) is Route.DROP_STRANGER


def test_a_registered_administrator_number_has_no_power_here() -> None:
    assert route(f.inbound_text(sender=f.OWNER), admins=(f.OWNER,)) is Route.DROP_STRANGER


def test_the_owner_typing_in_a_counterpart_chat_is_a_takeover() -> None:
    assert route(f.native_outbound_to_contact(recipient=COUNTERPART)) is Route.TAKEOVER


def test_the_owner_chatting_with_anyone_else_is_left_alone() -> None:
    assert route(f.native_outbound_to_contact(recipient=f.BRUNO)) is Route.DROP_OTHER


def test_a_forged_own_chat_event_from_the_api_is_dropped() -> None:
    raw = f.make_event(
        type="message.sent",
        origin="tn",
        direction="outbound",
        sender=f.CONNECTED,
        recipient=f.CONNECTED,
        preview="/ok 1234",
    )
    assert route(raw) is Route.DROP_OTHER


def test_our_own_send_to_the_counterpart_is_not_a_takeover() -> None:
    assert route(f.tn_outbound(recipient=COUNTERPART)) is Route.DROP_OTHER


def test_a_group_a_foreign_number_and_a_repeat_are_dropped_first() -> None:
    assert route(f.inbound_group(sender=COUNTERPART)) is Route.DROP_GROUP
    assert route(f.inbound_text(sender=COUNTERPART, number_id=f.OTHER_NUM)) is (
        Route.DROP_FOREIGN_NUMBER
    )
    raw = f.inbound_text(sender=COUNTERPART, eid="evt_" + "9" * 32)
    assert route(raw, seen=frozenset({"evt_" + "9" * 32})) is Route.DROP_DUPLICATE


def test_the_attendant_profile_is_unchanged() -> None:
    (event,) = parse_events(f.payload(f.inbound_text(sender=f.BRUNO)))
    ctx = RoutingContext(
        bound_number_id=f.NUM,
        connected_number=f.CONNECTED,
        admins=frozenset(),
        seen=lambda eid: False,
    )
    assert classify(event, ctx) is Route.CONTACT
