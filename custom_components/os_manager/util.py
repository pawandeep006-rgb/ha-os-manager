"""Small helpers shared by the OS Manager integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .const import DOMAIN


def parse_csv_items(value: Any) -> list[str]:
    """Normalize a comma/newline separated string or list into unique items."""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        raw_items = [str(item) for item in value]
    else:
        raw_items = str(value).replace("\n", ",").split(",")

    items: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        item = raw.strip()
        if not item or item in seen:
            continue
        seen.add(item)
        items.append(item)
    return items


def merged_config(entry: Any) -> dict[str, Any]:
    """Return config entry data with options overriding it."""
    return {**dict(entry.data), **dict(entry.options)}


def unique_id_suffix(entry_id: str, unique_id: str | None) -> str:
    """Return the entity key part of a unique_id prefixed with the entry id."""
    raw = unique_id or ""
    prefix = f"{entry_id}_"
    return raw[len(prefix) :] if raw.startswith(prefix) else raw


def fan_signal(entry_id: str) -> str:
    """Dispatcher signal used when fan settings change."""
    return f"{DOMAIN}_fan_update_{entry_id}"


def redact_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of config with secrets masked."""
    redacted = dict(config)
    for key in ("password", "key_passphrase"):
        if redacted.get(key):
            redacted[key] = "***"
    return redacted