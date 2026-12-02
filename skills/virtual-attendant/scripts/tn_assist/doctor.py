"""Whether the attendant is ready, and the one next step for each thing missing (spec 2026-11-29,
D6). It reads, asks the agent program whether it is signed in and asks the platform which numbers
the key sees. It sends nothing and prints no key."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from tn_assist.admins import Registry
from tn_assist.config import load_config, profile_of
from tn_assist.errands import Errands
from tn_assist.i18n import Lang, t
from tn_assist.knowledge import DEFAULT_FILE_NAMES
from tn_assist.paths import Workspace
from tn_assist.retrieval import parse_index
from tn_assist.runner import ApiError
from tn_assist.service import HARNESS_PROGRAMS, KEY_PATTERN, Run, Which
from tn_assist.store import read_json
from tn_assist.timeutil import local_minute, parse_iso

State = Literal["ok", "missing", "warn"]
SIGN_IN = {"claude-code": ("auth", "login"), "codex": ("login", "")}
SIGN_IN_STATUS = {"claude-code": ("auth", "status"), "codex": ("login", "status")}
#: Agent programs that answer only while their app is open.
SESSION_ONLY = frozenset({"claude-desktop", "antigravity"})
#: The longest silence of a running attendant, whatever its interval.
QUIET = timedelta(minutes=5)


@dataclass(frozen=True)
class Check:
    id: str
    state: State
    text: str
    next: str = ""


def check(
    ws: Workspace,
    *,
    platform: str,
    python: tuple[int, int, int],
    which: Which,
    run: Run,
    key: str,
    numbers: Callable[[str], Any],
    service: Mapping[str, Any],
    now: datetime,
) -> dict[str, Any]:
    config = load_config(ws)
    lang: Lang = "en" if config.get("lang") == "en" else "pt"
    # an installed service says which program really answers
    installed = bool(service.get("installed"))
    harness = str((service.get("harness") if installed else None) or config.get("harness") or "")

    def say(name: str, **fields: str) -> str:
        return t(f"doctor_{name}", lang, **fields)

    version = ".".join(str(part) for part in python)
    checks = [
        Check("python", "ok", say("python", version=version))
        if python >= (3, 9)
        else Check("python", "missing", say("python", version=version), say("python_old"))
    ]
    checks.append(_agent(harness, which, run, say))
    platform_checks = _platform(ws, key, numbers, say)
    if harness in SESSION_ONLY:
        # in a session the agent holds the connection: a missing key is not a reason to stop
        platform_checks = [
            replace(c, state="warn") if c.id == "key" and c.state == "missing" else c
            for c in platform_checks
        ]
    checks += platform_checks
    if profile_of(config) == "assistant":
        # No administrators and no business knowledge: the owner is whoever holds the phone, and
        # what the assistant may say lives on each errand's card.
        opened = len(Errands(ws).open())
        checks.append(Check("errands", "ok", say("errands", count=str(opened))))
    else:
        checks.append(
            Check("admins", "ok", say("admins"))
            if Registry.load(ws).numbers()
            else Check("admins", "missing", say("admins_absent"), say("admins_add"))
        )
        taught = _taught(ws)
        checks.append(
            Check("knowledge", "ok", say("knowledge", count=str(taught)))
            if taught
            else Check("knowledge", "missing", say("knowledge_absent"), say("knowledge_teach"))
        )
        mode = "mode_auto" if config.get("mode") == "auto" else "mode_assist"
        checks.append(Check("mode", "ok", say(mode)))
    if harness in SESSION_ONLY:
        checks.append(Check("service", "ok", say("service_session")))
    else:
        checks.append(_service(platform, service, harness, say))
    checks.append(_running(ws, service, now, harness, lang, say))
    ready = all(item.state != "missing" for item in checks)
    lines = []
    for item in checks:
        lines.append(f"[{say(item.state)}] {item.text}")
        if item.next:
            lines.append("    " + say("next", next=item.next))
    lines.append(say("ready" if ready else "not_ready"))
    return {"ready": ready, "checks": [asdict(item) for item in checks], "lines": lines}


Say = Callable[..., str]


def _agent(harness: str, which: Which, run: Run, say: Say) -> Check:
    program = HARNESS_PROGRAMS.get(harness)
    if harness == "api":
        return Check("agent", "ok", say("agent_api"))
    if harness in SESSION_ONLY:
        return Check("agent", "warn", say("agent_session"), say("agent_session_next"))
    if program is None:
        return Check("agent", "warn", say("agent_unknown"), say("service_install"))
    label = say("agent", program=program)
    found = which(program)
    if not found:
        return Check("agent", "missing", label, say("agent_absent", program=program))
    code, _ = run([found, *SIGN_IN_STATUS[harness]])
    if code != 0:
        command = " ".join(part for part in (program, *SIGN_IN[harness]) if part)
        return Check("agent", "missing", label, say("agent_sign_in", command=command))
    return Check("agent", "ok", label)


def _platform(ws: Workspace, key: str, numbers: Callable[[str], Any], say: Say) -> list[Check]:
    unknown = Check("number", "warn", say("number_unknown"), say("again"))
    key = key.strip()
    if not key:
        return [
            Check("key", "missing", say("key_absent"), say("key_create")),
            unknown,
        ]
    if not KEY_PATTERN.fullmatch(key):  # never sent, and never shown
        return [Check("key", "missing", say("key_malformed"), say("key_create")), unknown]
    try:
        answer = numbers(key)
    except ApiError as error:
        if error.status in (401, 403):
            return [Check("key", "missing", say("key_refused"), say("key_create")), unknown]
        return [Check("key", "warn", say("key_unknown"), say("again")), unknown]
    rows = answer.get("data", []) if isinstance(answer, dict) else []
    mine = next((r for r in rows if isinstance(r, dict) and r.get("id") == ws.num_id), None)
    status = mine.get("status") if mine else None
    connected = isinstance(status, dict) and status.get("status") == "connected"
    number = (
        Check("number", "ok", say("number"))
        if connected
        else Check("number", "missing", say("number_down"), say("number_link"))
    )
    return [Check("key", "ok", say("key")), number]


def _taught(ws: Workspace) -> int:
    """Public files the business wrote: the index without internal ones and the defaults."""
    try:
        index = ws.path("knowledge", "INDEX.md").read_text(encoding="utf-8")
    except OSError:
        return 0
    return sum(
        1
        for name, _ in parse_index(index)
        if not name.startswith("internal/")
        and name not in DEFAULT_FILE_NAMES
        and ws.path("knowledge", name).is_file()
    )


def _next_step(harness: str, installed: bool) -> str:
    """How this kind of attendant is made to answer."""
    if harness == "api":
        return "run_api"
    if harness in SESSION_ONLY:
        return "session_open"
    return "service_again" if installed else "service_install"


def _service(platform: str, service: Mapping[str, Any], harness: str, say: Say) -> Check:
    if not service.get("installed"):
        step = say(_next_step(harness, installed=False))
        return Check("service", "warn", say("service_absent"), step)
    if not service.get("running"):
        return Check("service", "missing", say("service_down"), say("service_again"))
    if platform == "darwin" and not service.get("keep_awake"):
        return Check("service", "warn", say("service_sleeps"), say("service_awake"))
    return Check("service", "ok", say("service"))


def _running(
    ws: Workspace,
    service: Mapping[str, Any],
    now: datetime,
    harness: str,
    lang: Lang,
    say: Say,
) -> Check:
    cursor = read_json(ws.path("cursor.json"), {})
    stamp = cursor.get("last_tick_at") if isinstance(cursor, dict) else None
    interval = service.get("interval")
    quiet = max(QUIET, timedelta(seconds=3 * interval)) if isinstance(interval, int) else QUIET
    try:
        recent = bool(stamp) and now - parse_iso(str(stamp)) <= quiet
    except ValueError:
        recent = False
    if recent:
        return Check("running", "ok", say("running", last=local_minute(str(stamp), lang)))
    state: State = "warn" if harness in SESSION_ONLY else "missing"
    step = _next_step(harness, bool(service.get("installed")))
    return Check("running", state, say("running_not"), say(step))
