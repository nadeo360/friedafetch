"""Rights per access token on the Frieda endpoint: a client sees and calls only the tools of its areas."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.friedafetch.access import READ, SCOPES, async_get_access, tool_scope
from custom_components.friedafetch.mcp_http import async_served_tools

from .test_mcp_http import _call_tool, _entry, _rpc, _setup


async def _names(client) -> set[str]:
    return {t["name"] for t in (await _rpc(client, "tools/list"))["result"]["tools"]}


async def test_every_tool_has_the_area_it_should(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    await _setup(hass, _entry())
    scopes = {s.name: tool_scope(s.tool) for s in async_served_tools(hass)}
    assert set(scopes.values()) <= set(SCOPES)
    expected = {
        "icloud_search_mail": READ,
        "icloud_list_events": READ,
        "icloud_send_mail": "send",
        "icloud_unsubscribe": "send",  # an unsubscription may send a mail
        "icloud_move_mail": "mail",
        "icloud_mark_mail": "mail",
        "icloud_save_attachments": "mail",
        "icloud_create_event": "calendar",
        "icloud_update_event": "calendar",
        "icloud_create_contact": "contacts",
        "icloud_update_note": "notes",
        "icloud_delete_mail": "delete",
        "icloud_delete_event": "delete",
        "icloud_delete_contact": "delete",
        "icloud_delete_note": "delete",
    }
    assert {name: scopes[name] for name in expected} == expected
    # nothing that changes anything is counted as reading
    assert all(scopes[s.name] != READ for s in async_served_tools(hass) if not s.tool.annotations.read_only)


async def test_a_token_sees_and_calls_only_its_areas(
    hass: HomeAssistant,
    mock_discover: AsyncMock,
    hass_client: ClientSessionGenerator,
    hass_ws_client: WebSocketGenerator,
    hass_access_token: str,
) -> None:
    await _setup(hass, _entry())
    client = await hass_client()
    everything = await _names(client)
    assert "icloud_delete_mail" in everything  # no entry yet: all areas, as before

    token = hass.auth.async_validate_access_token(hass_access_token)
    assert token is not None
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "friedafetch/access/list"})
    listed = (await ws.receive_json())["result"]
    mine = next(t for t in listed["tokens"] if t["id"] == token.id)
    assert mine["exists"] and not mine["limited"] and mine["scopes"] == list(SCOPES)
    assert listed["scopes"]["delete"] == 4 and listed["scopes"][READ] > 10

    await ws.send_json({"id": 2, "type": "friedafetch/access/set", "token_id": token.id, "scopes": ["calendar"]})
    assert (await ws.receive_json())["success"]
    names = await _names(client)
    assert "icloud_create_event" in names and "icloud_search_mail" in names  # reading always stays
    assert not {"icloud_send_mail", "icloud_move_mail", "icloud_delete_event", "icloud_create_contact"} & names

    error, data = await _call_tool(client, "icloud_send_mail", {"to": ["a@example.com"], "subject": "x", "body": "y"})
    assert error and data["code"] == "not_permitted"
    error, data = await _call_tool(client, "icloud_no_such_tool", {})
    assert error and data["code"] == "unknown_tool"

    await ws.send_json({"id": 3, "type": "friedafetch/access/set", "token_id": token.id, "scopes": None})
    assert (await ws.receive_json())["success"]
    assert await _names(client) == everything


async def test_new_tokens_can_start_read_only(
    hass: HomeAssistant,
    mock_discover: AsyncMock,
    hass_client: ClientSessionGenerator,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user,
) -> None:
    await _setup(hass, _entry())
    old = await hass_client()
    await _names(old)  # this token is known from before
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "friedafetch/access/set", "new_read_only": True})
    assert (await ws.receive_json())["result"]["new_read_only"] is True

    refresh = await hass.auth.async_create_refresh_token(
        hass_admin_user,
        client_name="Claude Desktop",
        token_type="long_lived_access_token",
        access_token_expiration=timedelta(days=1),
    )
    new = await hass_client(hass.auth.async_create_access_token(refresh))
    names = await _names(new)
    assert names and all(
        n.startswith(("icloud_list", "icloud_search", "icloud_get", "icloud_find", "icloud_upcoming", "icloud_mailbox"))
        for n in names
    )
    assert "icloud_delete_mail" in await _names(old)  # the earlier token keeps what it had

    access = await async_get_access(hass)
    item = next(t for t in access.tokens() if t["id"] == refresh.id)
    assert item["name"] == "Claude Desktop" and item["limited"] and item["scopes"] == [READ]

    await ws.send_json({"id": 2, "type": "friedafetch/access/forget", "token_id": refresh.id})
    assert all(t["id"] != refresh.id for t in (await ws.receive_json())["result"]["tokens"])


async def test_the_readonly_endpoint_stays_read_only_whatever_the_token_may(
    hass: HomeAssistant, mock_discover: AsyncMock, hass_client: ClientSessionGenerator
) -> None:
    from custom_components.friedafetch.mcp_http import READONLY_API  # noqa: PLC0415

    from .test_mcp_http import HEADERS  # noqa: PLC0415

    await _setup(hass, _entry())
    client = await hass_client()
    response = await client.post(
        READONLY_API, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=HEADERS
    )
    names = {t["name"] for t in (await response.json())["result"]["tools"]}
    assert names and not any(n in names for n in ("icloud_send_mail", "icloud_move_mail", "icloud_delete_mail"))


async def test_access_commands_are_for_admins(
    hass: HomeAssistant, mock_discover: AsyncMock, hass_ws_client: WebSocketGenerator, hass_admin_user
) -> None:
    await _setup(hass, _entry())
    hass_admin_user.groups = []
    ws = await hass_ws_client(hass)
    for i, msg in enumerate(
        (
            {"type": "friedafetch/access/list"},
            {"type": "friedafetch/access/set", "new_read_only": True},
            {"type": "friedafetch/access/forget", "token_id": "abcdefgh12"},
        ),
        start=1,
    ):
        await ws.send_json({"id": i, **msg})
        reply = await ws.receive_json()
        assert reply["success"] is False and reply["error"]["code"] == "unauthorized"
