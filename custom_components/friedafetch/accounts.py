"""Helpers for running several accounts side by side."""

from __future__ import annotations

from collections.abc import Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, async_get_hass_or_none
from homeassistant.helpers import device_registry as dr
from homeassistant.util import slugify

from .const import CONF_ACCOUNT_LABEL, CONF_APPLE_ID, CONF_LEGACY_TOOL_NAMES, DOMAIN
from .providers import provider_id, provider_name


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


def display_names(hass: HomeAssistant, entries: Iterable[ConfigEntry]) -> dict[str, str]:
    """What panels call each account (by entry id), for people rather than tools.

    The name the user gave a device of the account (Frieda Postfach's device: extensions point to the account with
    ``data["account"]``), else the account label from the options, else the provider ("Gmail"). Where two accounts
    would look alike, the address is added.
    """
    entries = list(entries)
    devices = dr.async_get(hass)
    given: dict[str, str] = {}
    for ext in hass.config_entries.async_entries():
        account = ext.data.get("account") if ext.domain.startswith(f"{DOMAIN}_") else None
        if account and account not in given:
            name = next(
                (d.name_by_user for d in dr.async_entries_for_config_entry(devices, ext.entry_id) if d.name_by_user),
                None,
            )
            if name:
                given[account] = name.strip()
    names: dict[str, str] = {}
    for entry in entries:
        label = str(entry.options.get(CONF_ACCOUNT_LABEL) or "").strip()
        names[entry.entry_id] = given.get(entry.entry_id) or label or provider_name(entry.data)
    for entry in entries:
        name = names[entry.entry_id]
        if sum(1 for n in names.values() if n == name) > 1:
            names[entry.entry_id] = f"{name} · {entry.data.get(CONF_APPLE_ID, '')}"
    return names


def accounts_without(hass: HomeAssistant, domain: str) -> list[dict[str, str]]:
    """Frieda accounts that an extension (``domain``) is not set up for yet, for a "set up" link in its panel."""
    taken = {e.data.get("account") for e in hass.config_entries.async_entries(domain)}
    free = [e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id not in taken]
    free.sort(key=lambda e: e.created_at)
    names = display_names(hass, free)
    return [{"entry_id": e.entry_id, "name": names[e.entry_id], "provider": provider_id(e.data)} for e in free]
