"""Workspace configuration and the read side of the administrator registry."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tn_assist.paths import Workspace
from tn_assist.store import read_json, write_json_atomic

SCHEMA_VERSION = 1

PROFILES = ("attendant", "assistant")
DEFAULT_PROFILE = "attendant"


def load_config(ws: Workspace) -> dict[str, Any]:
    data = read_json(ws.path("config.json"), {})
    return data if isinstance(data, dict) else {}


def profile_of(config: dict[str, Any]) -> str:
    """The profile a workspace was bound with; one made before profiles existed is an attendant."""
    value = config.get("profile")
    return value if value in PROFILES else DEFAULT_PROFILE


def save_config(ws: Workspace, config: dict[str, Any]) -> None:
    write_json_atomic(ws.path("config.json"), config)


def admin_numbers(ws: Workspace) -> frozenset[str]:
    data = read_json(ws.path("admins.json"), {})
    admins = data.get("admins", []) if isinstance(data, dict) else []
    return frozenset(
        str(entry["number"]) for entry in admins if isinstance(entry, dict) and entry.get("number")
    )


def own_platform(config: Mapping[str, Any]) -> str:
    """The pricing page, when the business this attendant serves is Turbo Notify itself; empty
    otherwise. Set only from a terminal."""
    value = config.get("own_platform")
    return value if isinstance(value, str) and value.startswith("https://") else ""
