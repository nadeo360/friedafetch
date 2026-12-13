"""Rights per access token on the Frieda endpoint.

An MCP client is known by the Home Assistant access token it sends, not by the name it announces (that name is
chosen by the client and proves nothing). Every token gets areas: reading is always allowed; organising mail,
sending, calendars, contacts, notes and deleting can be taken away per token. A client only sees and can only call
the tools of its areas.

A token without an entry has every area, as before this existed. With "new tokens start read-only" switched on, a
token seen for the first time is stored with reading only, and an admin opens it up in the panel.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN
from .live import async_notify

STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.access"
MAX_TOKENS = 50
SAVE_DELAY = 5

READ = "read"
SCOPES = (READ, "mail", "send", "calendar", "contacts", "notes", "delete")
ALL = frozenset(SCOPES)
READ_ONLY = frozenset({READ})

DATA_ACCESS: HassKey[AccessBook] = HassKey(f"{DOMAIN}_access")


def tool_scope(tool: Any) -> str:
    """The area a tool belongs to. A tool may name it (``scope``); otherwise it follows from what the tool does."""
    if scope := getattr(tool, "scope", None):
        return scope
    ann = getattr(tool, "annotations", None)
    read_only = bool(getattr(ann, "read_only", False)) if ann is not None else not getattr(tool, "writes", False)
    if read_only:
        return READ
    if getattr(tool, "deletes", False) or (ann is not None and getattr(ann, "destructive", False)):
        return "delete"
    name = str(getattr(tool, "name", ""))
    if "send_mail" in name or "mail_send" in name or "unsubscribe" in name:  # an unsubscription may send a mail
        return "send"
    if "event" in name or "calendar" in name:
        return "calendar"
    if "contact" in name:
        return "contacts"
    if "note" in name:
        return "notes"
    return "mail"


class AccessBook:
    """The areas of every access token that used the endpoint (one store for the instance)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._data: dict[str, Any] = {"tokens": {}, "new_read_only": False}
        self._loaded = False

    async def async_load(self) -> None:
        if self._loaded:
            return
        data = await self._store.async_load() or {}
        tokens = data.get("tokens")
        self._data = {
            "tokens": dict(tokens) if isinstance(tokens, dict) else {},
            "new_read_only": bool(data.get("new_read_only")),
        }
        self._loaded = True

    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._data, SAVE_DELAY)

    @property
    def new_read_only(self) -> bool:
        return bool(self._data["new_read_only"])

    def scopes(self, token_id: str | None) -> frozenset[str]:
        """The areas of a token; an unknown token has all, or reading only when new tokens start read-only."""
        if not token_id:
            return READ_ONLY if self.new_read_only else ALL
        item = self._data["tokens"].get(token_id)
        if item is None:
            return READ_ONLY if self.new_read_only else ALL
        stored = item.get("scopes")
        if stored is None:
            return ALL
        return frozenset(s for s in stored if s in ALL) | READ_ONLY

    async def async_seen(self, token_id: str | None, *, client: str | None = None) -> None:
        """Note a token on its first request (with the default areas) and when a client says hello."""
        if not token_id:
            return
        await self.async_load()
        tokens = self._data["tokens"]
        now = dt_util.now().isoformat(timespec="seconds")
        item = tokens.get(token_id)
        if item is None:
            item = tokens[token_id] = {
                "first_seen": now,
                "scopes": [READ] if self.new_read_only else None,
            }
            if len(tokens) > MAX_TOKENS:  # the one not seen for the longest time goes (it starts again as new)
                del tokens[min(tokens, key=lambda t: tokens[t].get("last_seen") or "")]
        elif client is None and item.get("last_seen", "")[:13] == now[:13]:
            return  # seen this hour already: no write on every call
        item["last_seen"] = now
        if client:
            item["client"] = client[:80]
        self._save()
        async_notify(self._hass, None, "overview")

    async def async_set(self, token_id: str, scopes: list[str] | None) -> None:
        """Set a token's areas (None: all, as an unknown token has)."""
        await self.async_load()
        item = self._data["tokens"].setdefault(token_id, {"first_seen": dt_util.now().isoformat(timespec="seconds")})
        item["scopes"] = None if scopes is None else sorted({s for s in scopes if s in ALL} | READ_ONLY)
        self._save()

    async def async_set_new_read_only(self, value: bool) -> None:
        await self.async_load()
        self._data["new_read_only"] = bool(value)
        self._save()

    async def async_forget(self, token_id: str) -> None:
        await self.async_load()
        if self._data["tokens"].pop(token_id, None) is not None:
            self._save()

    def tokens(self) -> list[dict[str, Any]]:
        """Every noted token with its name and owner from Home Assistant (a deleted token is marked so)."""
        out = []
        for token_id, item in self._data["tokens"].items():
            token = self._hass.auth.async_get_refresh_token(token_id)
            out.append(
                {
                    "id": token_id,
                    "name": (token.client_name or token.client_id) if token else None,
                    "user": token.user.name if token else None,
                    "user_id": token.user.id if token else None,
                    "admin": token.user.is_admin if token else None,
                    "exists": token is not None,
                    "client": item.get("client"),
                    "first_seen": item.get("first_seen"),
                    "last_seen": item.get("last_seen"),
                    "scopes": sorted(self.scopes(token_id), key=SCOPES.index),
                    "limited": item.get("scopes") is not None,
                }
            )
        return sorted(out, key=lambda t: t.get("last_seen") or "", reverse=True)


async def async_get_access(hass: HomeAssistant) -> AccessBook:
    book = hass.data.get(DATA_ACCESS)
    if book is None:
        book = hass.data[DATA_ACCESS] = AccessBook(hass)
    await book.async_load()
    return book
