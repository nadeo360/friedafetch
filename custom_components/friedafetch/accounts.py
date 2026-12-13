"""Helpers for running several accounts side by side."""

from __future__ import annotations

from collections.abc import Iterable
from contextvars import ContextVar

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, async_get_hass_or_none
from homeassistant.helpers import device_registry as dr
from homeassistant.util import slugify

from .const import CONF_ACCOUNT_LABEL, CONF_APPLE_ID, CONF_DISPLAY_NAME, CONF_LEGACY_TOOL_NAMES, CONF_OWNERS, DOMAIN
from .providers import provider_id, provider_name

# the Home Assistant user a tool call runs for (set around every tool call, see tool_base)
CALLER: ContextVar[str | None] = ContextVar("friedafetch_caller", default=None)


def owners(entry: ConfigEntry) -> list[str]:
    """The Home Assistant users the account belongs to (ids); empty: it belongs to everyone."""
    value = entry.options.get(CONF_OWNERS) or []
    return [str(v) for v in value if v] if isinstance(value, list) else []


def belongs_to(entry: ConfigEntry, user_id: str | None, *, strict: bool = False) -> bool:
    """Whether an assistant acting for ``user_id`` may use the account.

    An account without owners belongs to everyone (as before owners existed), unless ``strict``: then only accounts
    that name the user count (a non-admin user on an admin-only endpoint). ``None`` is Home Assistant itself (an
    automation or script without a user); it keeps every account, since no person is asking.
    """
    names = owners(entry)
    if user_id is None:
        return not strict
    if not names:
        return not strict
    return user_id in names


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


def _module_devices(hass: HomeAssistant, account: str) -> list[dr.DeviceEntry]:
    """The devices of the extensions (Frieda Postfach, Drop It …) set up for this account (``data["account"]``)."""
    devices = dr.async_get(hass)
    out: list[dr.DeviceEntry] = []
    for ext in hass.config_entries.async_entries():
        if ext.domain.startswith(f"{DOMAIN}_") and ext.data.get("account") == account:
            out += dr.async_entries_for_config_entry(devices, ext.entry_id)
    return out


def given_name(hass: HomeAssistant, account: str) -> str | None:
    """A name the user gave one of the account's module devices by hand (before the display name option)."""
    return next((d.name_by_user.strip() for d in _module_devices(hass, account) if d.name_by_user), None)


def clear_device_names(hass: HomeAssistant, account: str) -> None:
    """The account's display name is set in Frieda: names given to its module devices by hand would hide it."""
    devices = dr.async_get(hass)
    for device in _module_devices(hass, account):
        if device.name_by_user:
            devices.async_update_device(device.id, name_by_user=None)


def display_name(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """The name of one account for people: the display name option, else a device name given by hand, else the
    account label, else the provider. Every module shows this (panels, device names)."""
    own = " ".join(str(entry.options.get(CONF_DISPLAY_NAME) or "").split())
    label = str(entry.options.get(CONF_ACCOUNT_LABEL) or "").strip()
    return own or given_name(hass, entry.entry_id) or label or provider_name(entry.data)


def display_names(hass: HomeAssistant, entries: Iterable[ConfigEntry]) -> dict[str, str]:
    """What panels call each account (by entry id), see display_name(). Where two accounts would look alike, the
    address is added."""
    entries = list(entries)
    names = {e.entry_id: display_name(hass, e) for e in entries}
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
