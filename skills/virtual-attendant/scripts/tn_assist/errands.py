"""Errands: the unit of work of the personal assistant (spec 2026-12-01).

An errand is one goal with one named counterpart, approved by the owner before anything is sent.
Everything that must be exact lives here, in code: the card is validated strictly, the state moves
only along the allowed edges, the limits are enforced, and the follow-up clock says what is due.
The model never decides any of this.
"""

from __future__ import annotations

import enum
import hmac
import re
import secrets
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from tn_assist.egress import _fold, _normalize
from tn_assist.identity import has_secret, identity_values
from tn_assist.paths import ContactKey, InvalidContactKey, Workspace
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import parse_iso, utc_iso

CODE_DIGITS = 4
DRAFT_TTL = timedelta(hours=24)
FOLLOW_UP_MIN_MINUTES = 30
FOLLOW_UP_MAX_MINUTES = 7 * 24 * 60
FOLLOW_UP_DEFAULT_MINUTES = 24 * 60
MAX_NUDGES = 2
DEADLINE_DEFAULT = timedelta(days=7)
DEADLINE_MAX = timedelta(days=30)
NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 7

MAX_GOAL = 300
MAX_ITEM = 200
MAX_ITEMS = 10
MAX_TEXT = 1500


class State(str, enum.Enum):
    DRAFT = "draft"
    APPROVED = "approved"  # the owner said yes, nothing has been sent yet
    CONTACTING = "contacting"  # the ball is in the assistant's court (a message to write or send)
    WAITING = "waiting"  # sent, waiting for the counterpart
    NEEDS_OWNER = "needs_owner"
    PAUSED = "paused"
    DONE = "done"
    CANCELED = "canceled"
    EXPIRED = "expired"
    FAILED = "failed"


class Autonomy(enum.IntEnum):
    DRAFT = 0  # the owner sends by hand
    APPROVE = 1  # each message leaves only after /enviar (the default)
    POLICY = 2  # inside the card, after the first message


TERMINAL = frozenset({State.DONE, State.CANCELED, State.EXPIRED, State.FAILED})
# A counterpart is routed to its errand in these states (a draft has not been approved yet).
LIVE = frozenset({State.APPROVED, State.CONTACTING, State.WAITING, State.NEEDS_OWNER, State.PAUSED})

_ALLOWED: dict[State, frozenset[State]] = {
    State.DRAFT: frozenset({State.APPROVED, State.CANCELED, State.EXPIRED}),
    State.APPROVED: frozenset(
        {State.CONTACTING, State.WAITING, State.NEEDS_OWNER, State.PAUSED}
        | {State.CANCELED, State.EXPIRED, State.FAILED}
    ),
    State.CONTACTING: frozenset(
        {State.WAITING, State.NEEDS_OWNER, State.PAUSED, State.DONE}
        | {State.CANCELED, State.EXPIRED, State.FAILED}
    ),
    State.WAITING: frozenset(
        {State.CONTACTING, State.NEEDS_OWNER, State.PAUSED, State.DONE}
        | {State.CANCELED, State.EXPIRED, State.FAILED}
    ),
    State.NEEDS_OWNER: frozenset(
        {State.CONTACTING, State.PAUSED, State.DONE} | {State.CANCELED, State.EXPIRED, State.FAILED}
    ),
    State.PAUSED: frozenset({State.CONTACTING, State.CANCELED, State.EXPIRED, State.FAILED}),
    State.DONE: frozenset(),
    State.CANCELED: frozenset(),
    State.EXPIRED: frozenset(),
    State.FAILED: frozenset(),
}


class CardError(ValueError):
    """The card the model proposed is not acceptable. ``reason`` is a short stable code."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason


class IllegalTransition(RuntimeError):
    pass


class ErrandRefused(RuntimeError):
    """An action the limits or the state do not allow. ``reason`` is a short stable code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- the card ----------------------------------------------------------------------------

# Word stems on purpose: "pagando", "transferir", "faturas" and "depositar" must count as much as
# "pagar". The list errs on the side of keeping the owner in the loop.
_MONEY_OR_IDENTITY = re.compile(
    r"\b(?:pag|pay|transfer|deposit|depos|fatur|invoice|bill|cobr|charg|boleto|pix|banc|bank"
    r"|dinheir|money|cart[ao]|cartoe|card|senh|passw|passport|passaport|cpf|cnpj|cnh|identi|document|token"
    r"|codig|code|preco|price|valor|cost|licen|ssn|salar|wage|iban|swift|refund|reembols|birth|nasc|tax|fiscal|address|endere|reais|dolar|dollar|euro|usd|brl|eur|sinal|entrada|adiant|advance|quote|orcament|buy|compra|comprar|compre|order|encomend|contrat|contract|assin|debt|divida|wire|crypto|bitcoin|donat|doac|cash|gorjeta|tips?|sign(?:ed|ing)?"
    r"|estorn|parcel|install?ment|credit|credito|debit|debito)\w*|\b(?:rg|pin|fee|fees|id)\b"
    r"|[0-9]\s*(?:reais|dollars?|dolares?|euros?|usd|brl|eur)\b"
    r"|r\$|\$|\u20ac"
)

_CARD_KEYS = frozenset(
    {
        "goal",
        "counterpart_name",
        "counterpart_number",
        "may_say",
        "may_share",
        "may_commit",
        "never",
        "deadline",
        "follow_up_minutes",
        "autonomy",
        "language",
    }
)
LANGUAGES = ("pt", "en")


@dataclass(frozen=True)
class Share:
    """A sensitive value the owner approved for this errand, by exact value."""

    value: str
    reason: str


@dataclass(frozen=True)
class Card:
    goal: str
    counterpart_name: str
    counterpart_number: str
    may_say: tuple[str, ...] = ()
    may_share: tuple[Share, ...] = ()
    may_commit: tuple[str, ...] = ()
    never: tuple[str, ...] = ()
    deadline: str = ""  # UTC, filled by validate_card
    follow_up_minutes: int = FOLLOW_UP_DEFAULT_MINUTES
    autonomy: Autonomy = Autonomy.APPROVE
    language: str = (
        ""  # the language to write to the counterpart in; empty: the language of the goal
    )

    def to_json(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "counterpart_name": self.counterpart_name,
            "counterpart_number": self.counterpart_number,
            "may_say": list(self.may_say),
            "may_share": [{"value": s.value, "reason": s.reason} for s in self.may_share],
            "may_commit": list(self.may_commit),
            "never": list(self.never),
            "deadline": self.deadline,
            "follow_up_minutes": self.follow_up_minutes,
            "autonomy": int(self.autonomy),
            "language": self.language,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Card:
        return cls(
            goal=str(data["goal"]),
            counterpart_name=str(data["counterpart_name"]),
            counterpart_number=str(data["counterpart_number"]),
            may_say=tuple(str(x) for x in data.get("may_say", [])),
            may_share=tuple(
                Share(str(s["value"]), str(s["reason"])) for s in data.get("may_share", [])
            ),
            may_commit=tuple(str(x) for x in data.get("may_commit", [])),
            never=tuple(str(x) for x in data.get("never", [])),
            deadline=str(data.get("deadline", "")),
            follow_up_minutes=int(data.get("follow_up_minutes", FOLLOW_UP_DEFAULT_MINUTES)),
            autonomy=Autonomy(int(data.get("autonomy", Autonomy.APPROVE))),
            language=str(data.get("language") or ""),
        )

    def text_adds_money_or_identity(self, text: str) -> bool:
        """A message that talks about money, a document or a secret the card did not: it needs the
        owner's eyes even at level 2, whatever the model decided."""
        card = " ".join(
            (self.goal, self.counterpart_name, *self.may_say, *self.may_commit, *self.never)
        )
        return (
            _MONEY_OR_IDENTITY.search(_fold(text)) is not None
            and _MONEY_OR_IDENTITY.search(_fold(card)) is None
        )

    def involves_money_or_identity(self) -> bool:
        """Conservative on purpose: any free text of the card that talks about money, a document
        or a secret keeps the errand at "each message passes through the owner"."""
        if self.may_share:
            return True
        text = " ".join(
            (self.goal, self.counterpart_name, *self.may_say, *self.may_commit, *self.never)
        )
        return _MONEY_OR_IDENTITY.search(_fold(text)) is not None


def _text(raw: Any, field_name: str, limit: int, *, required: bool = True) -> str:
    if not isinstance(raw, str):
        raise CardError("bad_field", f"{field_name} must be text")
    value = " ".join(raw.split())
    if required and not value:
        raise CardError("missing_field", f"{field_name} is empty")
    if len(value) > limit:
        raise CardError("too_long", f"{field_name} is too long")
    from tn_assist.assistant_pack import has_owner_command  # late: that module imports this one

    if has_owner_command(value):  # the card is shown beside the helper's own lines
        raise CardError("bad_field", f"{field_name} holds a command of the owner's")
    return value


def _items(raw: Any, field_name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) > MAX_ITEMS:
        raise CardError("bad_field", f"{field_name} must be a short list")
    return tuple(_text(item, field_name, MAX_ITEM) for item in raw)


def validate_card(
    raw: Any, *, connected_number: str, now: datetime, max_follow_up: int = FOLLOW_UP_MAX_MINUTES
) -> Card:
    """Turn what the model proposed into a card, or refuse it. Strict on purpose: an unknown key,
    a wrong type or a counterpart that is not one plain number refuses the whole card."""
    if not isinstance(raw, dict):
        raise CardError("bad_card", "the card is not an object")
    unknown = set(raw) - _CARD_KEYS
    if unknown:
        raise CardError("unknown_field", "unknown field " + ", ".join(sorted(unknown)))
    goal = _text(raw.get("goal"), "goal", MAX_GOAL)
    name = _text(raw.get("counterpart_name"), "counterpart_name", 80)
    number_raw = raw.get("counterpart_number")
    if not isinstance(number_raw, str):
        raise CardError("bad_counterpart", "the counterpart needs one phone number")
    try:
        number = str(ContactKey.parse(number_raw))
    except InvalidContactKey as error:
        raise CardError("bad_counterpart", "the counterpart number is not valid") from error
    written = re.sub(r"[^0-9]", "", _normalize(number_raw))
    # A number that is not international would go to a stranger abroad: 11 98888 7777 read as a
    # +1 number. Only a number with its country code is accepted (a "+" or 12 digits and more).
    if written.startswith("0") or (
        not _normalize(number_raw).strip().startswith("+") and len(written) <= 11
    ):
        raise CardError("bad_counterpart", "the number needs its country code")
    own = str(ContactKey.parse(connected_number))
    if number == own or (len(number) >= 10 and (number.endswith(own) or own.endswith(number))):
        raise CardError("bad_counterpart", "the counterpart is the owner's own number")

    shares: list[Share] = []
    raw_shares = raw.get("may_share") or []
    if not isinstance(raw_shares, list) or len(raw_shares) > MAX_ITEMS:
        raise CardError("bad_field", "may_share must be a short list")
    for entry in raw_shares:
        if not isinstance(entry, dict) or set(entry) != {"value", "reason"}:
            raise CardError("bad_field", "each shared value needs a value and a reason")
        shares.append(
            Share(
                _text(entry["value"], "value", MAX_ITEM), _text(entry["reason"], "reason", MAX_ITEM)
            )
        )

    deadline_raw = raw.get("deadline")
    if deadline_raw in (None, ""):
        deadline = now + DEADLINE_DEFAULT
    else:
        try:
            deadline = parse_iso(str(deadline_raw))
        except ValueError as error:
            raise CardError("bad_deadline", "the deadline is not a UTC time") from error
    if deadline <= now or deadline - now > DEADLINE_MAX:
        raise CardError("bad_deadline", "the deadline must be within the next 30 days")

    follow_up = raw.get("follow_up_minutes", FOLLOW_UP_DEFAULT_MINUTES)
    if (
        isinstance(follow_up, bool)
        or not isinstance(follow_up, int)
        or not FOLLOW_UP_MIN_MINUTES <= follow_up <= max_follow_up
    ):
        raise CardError("bad_follow_up", "the wait before a nudge is out of range")

    try:
        autonomy = Autonomy(raw.get("autonomy", Autonomy.APPROVE))
    except ValueError as error:
        raise CardError("bad_autonomy", "the level must be 0, 1 or 2") from error
    language = raw.get("language") or ""
    if language not in ("", *LANGUAGES):
        raise CardError("bad_language", "the language must be pt or en")
    card = Card(
        goal=goal,
        counterpart_name=name,
        counterpart_number=number,
        may_say=_items(raw.get("may_say"), "may_say"),
        may_share=tuple(shares),
        may_commit=_items(raw.get("may_commit"), "may_commit"),
        never=_items(raw.get("never"), "never"),
        deadline=utc_iso(deadline),
        follow_up_minutes=follow_up,
        autonomy=autonomy,
        language=str(language),
    )
    shown = _normalize(" ".join((goal, name, *card.may_say, *card.may_commit, *card.never)))
    if identity_values(shown, now) or has_secret(shown):
        # such a value belongs in may_share, by exact value and with a reason: nowhere else
        raise CardError("identity_in_card", "an identity value or a secret outside may_share")
    if card.autonomy is Autonomy.POLICY and card.involves_money_or_identity():
        raise CardError("autonomy_too_high", "money or identity never runs on its own")
    return card


# --- the errand and its store -------------------------------------------------------------


@dataclass(frozen=True)
class Proposal:
    n: int
    text: str
    kind: str  # first | reply | nudge | thanks
    created_at: str
    quote: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "text": self.text,
            "kind": self.kind,
            "created_at": self.created_at,
            "quote": self.quote,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Proposal:
        return cls(
            n=int(data["n"]),
            text=str(data["text"]),
            kind=str(data["kind"]),
            created_at=str(data["created_at"]),
            quote=data.get("quote"),
        )


@dataclass(frozen=True)
class Errand:
    id: str
    n: int
    card: Card
    state: State
    code: str
    created_at: str
    paused_from: State | None = None
    reason: str | None = None  # why it needs the owner
    result: str | None = None
    approved_at: str | None = None
    first_released_at: str | None = None  # the owner let the first message go (counts for the day)
    first_sent_at: str | None = None
    last_sent_at: str | None = None  # the last activity of ours: a send, a draft, a "wait"
    last_inbound_at: str | None = None
    nudges: int = 0
    sent_count: int = 0
    last_sent_key: str | None = None  # the delivery counted last: a repeat of it counts nothing
    proposals: tuple[Proposal, ...] = field(default_factory=tuple)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "n": self.n,
            "card": self.card.to_json(),
            "state": self.state.value,
            "code": self.code,
            "created_at": self.created_at,
            "paused_from": self.paused_from.value if self.paused_from else None,
            "reason": self.reason,
            "result": self.result,
            "approved_at": self.approved_at,
            "first_released_at": self.first_released_at,
            "first_sent_at": self.first_sent_at,
            "last_sent_at": self.last_sent_at,
            "last_inbound_at": self.last_inbound_at,
            "nudges": self.nudges,
            "sent_count": self.sent_count,
            "last_sent_key": self.last_sent_key,
            "proposals": [p.to_json() for p in self.proposals],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Errand:
        paused = data.get("paused_from")
        return cls(
            id=str(data["id"]),
            n=int(data["n"]),
            card=Card.from_json(data["card"]),
            state=State(data["state"]),
            code=str(data["code"]),
            created_at=str(data["created_at"]),
            paused_from=State(paused) if paused else None,
            reason=data.get("reason"),
            result=data.get("result"),
            approved_at=data.get("approved_at"),
            first_released_at=data.get("first_released_at"),
            first_sent_at=data.get("first_sent_at"),
            last_sent_at=data.get("last_sent_at"),
            last_inbound_at=data.get("last_inbound_at"),
            nudges=int(data.get("nudges", 0)),
            sent_count=int(data.get("sent_count", 0)),
            last_sent_key=data.get("last_sent_key"),
            proposals=tuple(Proposal.from_json(p) for p in data.get("proposals", [])),
        )


@dataclass(frozen=True)
class Limits:
    """The owner can lower these in ``config.json``; nobody can raise them past the hard caps."""

    max_open: int = 5
    max_first_contacts_per_day: int = 5

    HARD_OPEN = 5
    HARD_FIRST = 5

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> Limits:
        def clamp(key: str, hard: int) -> int:
            value = config.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
                return min(value, hard)
            return hard

        return cls(
            max_open=clamp("errand_max_open", cls.HARD_OPEN),
            max_first_contacts_per_day=clamp("errand_max_first_contacts", cls.HARD_FIRST),
        )


@dataclass(frozen=True)
class Due:
    errand_id: str
    action: str  # nudge | silence | expire | expire_draft


def in_night_window(moment: datetime) -> bool:
    """No first message and no nudge between 22:00 and 07:00 where the owner's computer is."""
    hour = moment.astimezone().hour
    return hour >= NIGHT_START_HOUR or hour < NIGHT_END_HOUR


class Errands:
    """The errands of one workspace, one JSON file each, under ``errands/``."""

    def __init__(self, ws: Workspace, limits: Limits | None = None) -> None:
        self.ws = ws
        self.limits = limits or Limits()

    # -- storage --
    def _path(self, errand_id: str) -> Any:
        return self.ws.path("errands", f"{errand_id}.json")

    def _save(self, errand: Errand) -> Errand:
        write_json_atomic(self._path(errand.id), errand.to_json())
        return errand

    def _next(self, key: str) -> int:
        index_path = self.ws.path("errands", "index.json")
        index = read_json(index_path, {})
        index = index if isinstance(index, dict) else {}
        value = int(index.get(key, 0)) + 1
        index[key] = value
        write_json_atomic(index_path, index)
        return value

    def get(self, errand_id: str) -> Errand | None:
        data = read_json(self._path(errand_id), None)
        return Errand.from_json(data) if isinstance(data, dict) else None

    def by_number(self, n: int) -> Errand | None:
        return next((e for e in self.all() if e.n == n), None)

    def all(self) -> list[Errand]:
        folder = self.ws.path("errands")
        if not folder.is_dir():
            return []
        errands = []
        for path in sorted(folder.glob("er-*.json")):
            data = read_json(path, None)
            if isinstance(data, dict):
                errands.append(Errand.from_json(data))
        return sorted(errands, key=lambda e: e.n)

    def open(self) -> list[Errand]:
        return [e for e in self.all() if e.state in LIVE]

    def counterparts(self) -> frozenset[str]:
        return frozenset(e.card.counterpart_number for e in self.open())

    def for_counterpart(self, number: str) -> Errand | None:
        matches = [e for e in self.open() if e.card.counterpart_number == number]
        return matches[0] if matches else None

    # -- the card to the owner --
    def create_draft(self, card: Card, now: datetime) -> Errand:
        if len([e for e in self.all() if e.state is State.DRAFT]) >= self.limits.max_open * 2:
            raise ErrandRefused("too_many_drafts")
        taken = {e.code for e in self.all() if e.state is State.DRAFT}
        code = _fresh_code(taken)
        errand = Errand(
            id="er-" + secrets.token_hex(4),
            n=self._next("errand"),
            card=card,
            state=State.DRAFT,
            code=code,
            created_at=utc_iso(now),
        )
        return self._save(errand)

    def approve_by_code(self, code: str, now: datetime) -> Errand:
        """The owner typed ``/ok <code>``. Only a draft with that code, still fresh, is approved."""
        draft = next(
            (
                e
                for e in self.all()
                if e.state is State.DRAFT
                and hmac.compare_digest(e.code.encode(), code.strip().encode())
            ),
            None,
        )
        if draft is None:
            raise ErrandRefused("unknown_code")
        if now - parse_iso(draft.created_at) > DRAFT_TTL:
            self._move(draft, State.EXPIRED)
            raise ErrandRefused("draft_expired")
        if len(self.open()) >= self.limits.max_open:
            raise ErrandRefused("too_many_open")
        if self.for_counterpart(draft.card.counterpart_number) is not None:
            raise ErrandRefused("counterpart_busy")
        return self._move(draft, State.APPROVED, approved_at=utc_iso(now))

    # -- transitions --
    def _move(self, errand: Errand, to: State, **changes: Any) -> Errand:
        if to not in _ALLOWED[errand.state]:
            raise IllegalTransition(f"{errand.state.value} -> {to.value}")
        updated = Errand.from_json({**errand.to_json(), **changes, "state": to.value})
        return self._save(updated)

    def _fresh(self, errand_id: str) -> Errand:
        errand = self.get(errand_id)
        if errand is None:
            raise ErrandRefused("unknown_errand")
        return errand

    def set_autonomy(self, errand_id: str, level: Autonomy) -> Errand:
        errand = self._fresh(errand_id)
        if errand.state in TERMINAL:
            raise ErrandRefused("errand_closed")
        if level is Autonomy.POLICY and errand.card.involves_money_or_identity():
            raise ErrandRefused("autonomy_too_high")
        card = replace(errand.card, autonomy=level)
        return self._save(Errand.from_json({**errand.to_json(), "card": card.to_json()}))

    def cancel(self, errand_id: str) -> Errand:
        errand = self._fresh(errand_id)
        return self._move(errand, State.CANCELED, proposals=[])

    def pause(self, errand_id: str) -> Errand:
        errand = self._fresh(errand_id)
        if errand.state is State.PAUSED:
            return errand
        return self._move(errand, State.PAUSED, paused_from=errand.state.value, proposals=[])

    def resume(self, errand_id: str) -> Errand:
        errand = self._fresh(errand_id)
        if errand.state is not State.PAUSED:
            raise ErrandRefused("not_paused")
        # Back to our court: the counterpart may have written while the owner was in the chat.
        return self._move(errand, State.CONTACTING, paused_from=None)

    def needs_owner(self, errand_id: str, reason: str) -> Errand:
        errand = self._fresh(errand_id)
        if errand.state is State.NEEDS_OWNER:
            return errand
        return self._move(errand, State.NEEDS_OWNER, reason=reason[:MAX_ITEM], proposals=[])

    def continue_after_owner(self, errand_id: str) -> Errand:
        errand = self._fresh(errand_id)
        if errand.state is not State.NEEDS_OWNER:
            raise ErrandRefused("not_waiting_for_the_owner")
        return self._move(errand, State.CONTACTING, reason=None)

    def done(self, errand_id: str, result: str) -> Errand:
        errand = self._fresh(errand_id)
        return self._move(errand, State.DONE, result=result[:MAX_TEXT], proposals=[])

    def fail(self, errand_id: str, reason: str) -> Errand:
        errand = self._fresh(errand_id)
        return self._move(errand, State.FAILED, reason=reason[:MAX_ITEM], proposals=[])

    def expire(self, errand_id: str) -> Errand:
        errand = self._fresh(errand_id)
        return self._move(errand, State.EXPIRED, proposals=[])

    def mark_inbound(self, errand_id: str, now: datetime) -> Errand:
        """The counterpart wrote. A paused or owner-held errand only records it."""
        errand = self._fresh(errand_id)
        changes: dict[str, Any] = {"last_inbound_at": utc_iso(now), "nudges": 0}
        if errand.state in (State.WAITING, State.APPROVED):
            return self._move(errand, State.CONTACTING, **changes)
        return self._save(Errand.from_json({**errand.to_json(), **changes}))

    def mark_sent(self, errand_id: str, now: datetime, kind: str, key: str | None = None) -> Errand:
        """A message of this errand left. The first one counts against the daily limit.

        ``key`` is the idempotency key of the delivery: telling the same delivery twice (a retry
        after a crash) counts once. When the owner has stepped in meanwhile the message still
        left, so it is counted, and the state stays where the owner put it."""
        errand = self._fresh(errand_id)
        if key is not None and key == errand.last_sent_key:
            return errand
        stamp = utc_iso(now)
        changes: dict[str, Any] = {"last_sent_at": stamp, "last_sent_key": key}
        if errand.first_sent_at is None:
            changes["first_sent_at"] = stamp
        if kind == "nudge":
            changes["nudges"] = errand.nudges + 1
        changes["sent_count"] = errand.sent_count + 1
        if errand.state in (State.WAITING, State.PAUSED, State.NEEDS_OWNER):
            return self._save(Errand.from_json({**errand.to_json(), **changes}))
        return self._move(errand, State.WAITING, **changes)

    def touch(self, errand_id: str, now: datetime, kind: str) -> Errand:
        """Our activity without a send (a draft for the owner, or a decision to wait): the clock
        for the next nudge restarts, and a nudge that was only drafted still counts as one."""
        errand = self._fresh(errand_id)
        if errand.state in (State.PAUSED, State.NEEDS_OWNER):
            raise ErrandRefused("errand_on_hold")
        changes: dict[str, Any] = {}
        # a decision to wait before anything was said or drafted starts no clock: there is nothing
        # to follow up yet (and the first message must still be the first)
        if kind != "wait" or errand.sent_count > 0 or errand.last_sent_at is not None:
            changes["last_sent_at"] = utc_iso(now)
        if kind == "nudge":
            changes["nudges"] = errand.nudges + 1
        if errand.state is State.WAITING:
            return self._save(Errand.from_json({**errand.to_json(), **changes}))
        return self._move(errand, State.WAITING, **changes)

    # -- limits --
    def first_contacts_today(self, now: datetime) -> int:
        day = now.astimezone().date()
        count = 0
        for errand in self.all():
            started = errand.first_released_at or errand.first_sent_at
            if started and parse_iso(started).astimezone().date() == day:
                count += 1
        return count

    def may_send_first(self, now: datetime) -> bool:
        return (
            not in_night_window(now)
            and self.first_contacts_today(now) < self.limits.max_first_contacts_per_day
        )

    # -- proposals held for the owner (autonomy level 1) --
    def add_proposal(
        self, errand_id: str, text: str, kind: str, now: datetime, quote: str | None = None
    ) -> Proposal:
        errand = self._fresh(errand_id)
        if errand.state not in LIVE:
            raise ErrandRefused("errand_closed")
        proposal = Proposal(self._next("proposal"), text[:MAX_TEXT], kind, utc_iso(now), quote)
        self._save(
            Errand.from_json(
                {
                    **errand.to_json(),
                    "proposals": [*(p.to_json() for p in errand.proposals), proposal.to_json()],
                }
            )
        )
        return proposal

    def peek_proposal(self, n: int) -> tuple[Errand, Proposal]:
        for errand in self.open():
            for proposal in errand.proposals:
                if proposal.n == n:
                    if errand.state in (State.PAUSED, State.NEEDS_OWNER):
                        raise ErrandRefused("errand_on_hold")
                    return errand, proposal
        raise ErrandRefused("unknown_proposal")

    def take_proposal(self, n: int, now: datetime | None = None) -> tuple[Errand, Proposal]:
        """``/enviar n``: remove the proposal and hand it to the caller for delivery. A first
        message counts against the day from this moment, not from the moment it is delivered."""
        errand, proposal = self.peek_proposal(n)
        changes: dict[str, Any] = {"proposals": [p.to_json() for p in errand.proposals if p.n != n]}
        if proposal.kind == "first" and errand.first_released_at is None and now is not None:
            changes["first_released_at"] = utc_iso(now)
        self._save(Errand.from_json({**errand.to_json(), **changes}))
        return errand, proposal

    def drop_proposals(self, errand_id: str) -> None:
        errand = self._fresh(errand_id)
        if errand.proposals:
            self._save(Errand.from_json({**errand.to_json(), "proposals": []}))

    # -- the clock --
    def due(self, now: datetime) -> list[Due]:
        """What the clock asks for. A nudge is only due outside the night window and when the
        owner has no message of this errand waiting for approval."""
        found: list[Due] = []
        for errand in self.all():
            if errand.state is State.DRAFT:
                if now - parse_iso(errand.created_at) > DRAFT_TTL:
                    found.append(Due(errand.id, "expire_draft"))
                continue
            if errand.state not in LIVE:
                continue
            if parse_iso(errand.card.deadline) <= now:
                found.append(Due(errand.id, "expire"))
                continue
            if errand.state is not State.WAITING or errand.last_sent_at is None:
                continue
            quiet = timedelta(minutes=errand.card.follow_up_minutes)
            if now - parse_iso(errand.last_sent_at) < quiet:
                continue
            if errand.nudges >= MAX_NUDGES:
                found.append(Due(errand.id, "silence"))
            elif not errand.proposals and not in_night_window(now):
                found.append(Due(errand.id, "nudge"))
        return found


def _fresh_code(taken: set[str]) -> str:
    while True:
        code = str(secrets.randbelow(10**CODE_DIGITS)).zfill(CODE_DIGITS)
        if code not in taken:
            return code
