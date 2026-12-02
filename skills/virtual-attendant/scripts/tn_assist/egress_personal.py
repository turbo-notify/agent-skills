"""The egress guard of the personal assistant: what may leave toward a counterpart.

The attendant's guard protects other customers and the business. Here the thing to protect is the
owner. A text leaves only if it carries no secret, no identity value the owner did not approve for
this errand by exact value, no other person's data and no number or e-mail the card does not hold.
Deterministic and conservative: a refusal never becomes a retry, it becomes ``needs_owner``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime

from tn_assist.egress import (
    _EMAIL,
    _PLAN_TALK,
    _PLATFORM_SQUEEZED,
    _WINDOW_LINK,
    EgressVerdict,
    _canonical,
    _digit_runs,
    _fold,
    _mask_dates_and_money,
    _normalize,
    _same_person,
)
from tn_assist.errands import Card
from tn_assist.identity import digits as _digits
from tn_assist.identity import has_secret as _has_secret
from tn_assist.identity import identity_values as _identity_values
from tn_assist.identity import normalized as _normalized


def check(
    text: str,
    card: Card,
    *,
    connected_number: str,
    others: Iterable[tuple[str, str]] = (),
    now: datetime,
) -> EgressVerdict:
    """Whether ``text`` may be sent to the counterpart of ``card``.

    ``others`` are the (number, name) of the counterparts of the owner's other errands: another
    person's data, never for this one.
    """
    reasons: set[str] = set()
    text = _normalize(text)
    if _has_secret(text):
        reasons.add("secret")

    approved = [share.value for share in card.may_share]
    approved_digits: set[str] = set()
    for value in approved:
        approved_digits |= _identity_values(value, now)
        approved_digits |= {_digits(_normalize(value)), _normalized(value)}
    for value in _identity_values(text, now):
        if value not in approved_digits:
            reasons.add("identity")
    # A value approved for sharing is shared as written: a text that only differs in case or in a
    # dash is the same value. Anything else of the identity kind stays refused above.

    card_text = _normalize(" ".join((card.goal, *card.may_say, *card.may_commit, *approved)))
    allowed_digits = {_canonical(d) for d in _digit_runs(card_text)}
    allowed_digits.add(card.counterpart_number)
    allowed_digits.add(_canonical(_digits(connected_number)))
    other_numbers = {number for number, _ in others}
    for digits in _digit_runs(text):
        canonical = _canonical(digits)
        if any(_same_person(canonical, number) for number in other_numbers):
            reasons.add("other_person")
    for digits in _digit_runs(_mask_dates_and_money(text)):
        canonical = _canonical(digits)
        known = canonical in allowed_digits or any(
            _same_person(canonical, a) for a in allowed_digits
        )
        if not known and _digits(canonical) not in approved_digits:
            reasons.add("unknown_number")
    allowed_mail = {m.lower() for m in _EMAIL.findall(card_text)}
    if any(mail.lower() not in allowed_mail for mail in _EMAIL.findall(text)):
        reasons.add("unknown_number")

    folded = _fold(text)
    card_folded = _fold(card_text)
    for _, name in others:
        name = name.strip()
        if len(name) < 4:
            continue
        pattern = r"\b" + re.escape(_fold(name)) + r"\b"
        if re.search(pattern, folded) and not re.search(pattern, card_folded):
            reasons.add("other_person")

    if _PLATFORM_SQUEEZED in re.sub(r"[\W_]", "", folded) and _PLAN_TALK.search(folded):
        reasons.add("platform_plan")
    if _WINDOW_LINK.search(text):
        reasons.add("window_link")
    return EgressVerdict(not reasons, tuple(sorted(reasons)))
