"""Helpers for running several accounts side by side."""

from __future__ import annotations

from collections.abc import Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import async_get_hass_or_none
from homeassistant.util import slugify

from .const import CONF_ACCOUNT_LABEL, CONF_APPLE_ID, CONF_LEGACY_TOOL_NAMES, DOMAIN
from .providers import provider_id


def _local_part(entry: ConfigEntry) -> str:
    return str(entry.data.get(CONF_APPLE_ID, "")).strip().split("@", 1)[0]


def _older_entries(entry: ConfigEntry) -> list[ConfigEntry]:
    hass = async_get_hass_or_none()
    if hass is None:
        return []
    return [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.entry_id != entry.entry_id and e.created_at < entry.created_at
    ]


def account_label(entry: ConfigEntry, others: Iterable[ConfigEntry] | None = None) -> str:
    """Short identifier of an account used in tool names and API ids.

    Taken from the options (``account_label``). Without one, accounts from before 3.0 (old tool names) keep the
    local part of their address, so nothing they were known by changes. Newer accounts are named after their
    provider (``gmail``); only when an older account of the same provider exists, the local part is added
    (``gmail_anna``), so no person's name shows in tool names unless it is needed, and a label never changes
    when a later account is added. ``others`` are the other accounts (default: all configured ones).
    """
    label = str(entry.options.get(CONF_ACCOUNT_LABEL) or "").strip()
    if not label:
        if entry.options.get(CONF_LEGACY_TOOL_NAMES):
            label = _local_part(entry)
        else:
            provider = provider_id(entry.data)
            older = (
                _older_entries(entry)
                if others is None
                else [e for e in others if e.entry_id != entry.entry_id and e.created_at < entry.created_at]
            )
            same = any(provider_id(e.data) == provider for e in older)
            label = f"{provider}_{_local_part(entry)}" if same else provider
    slug = slugify(label, separator="_")
    return slug or entry.entry_id[:8]
