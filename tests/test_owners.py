"""Accounts that belong to people: each Home Assistant user's assistant sees only that user's accounts."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.friedafetch.accounts import belongs_to
from custom_components.friedafetch.const import CONF_OWNERS
from custom_components.friedafetch.mcp_http import STREAMABLE_API

from .test_mcp_http import HEADERS, _call_tool, _entry, _rpc, _setup

ANNA = "anna@example.com"


async def _names(client) -> set[str]:
    return {t["name"] for t in (await _rpc(client, "tools/list"))["result"]["tools"]}


async def _two_accounts(hass: HomeAssistant, mine: list[str], hers: list[str], **options):
    own = await _setup(hass, _entry(**{CONF_OWNERS: mine, **options}))
    other = await _setup(hass, _entry(ANNA, account_label="anna", **{CONF_OWNERS: hers, **options}))
    return own, other


async def test_each_user_sees_only_their_accounts(
    hass: HomeAssistant,
    mock_discover: AsyncMock,
    hass_client: ClientSessionGenerator,
    hass_admin_user,
    hass_read_only_user,
    hass_read_only_access_token: str,
) -> None:
    await _two_accounts(hass, [hass_admin_user.id], [hass_read_only_user.id])
    me, her = await hass_client(), await hass_client(hass_read_only_access_token)

    mine, hers = await _names(me), await _names(her)
    assert "mail_search" in mine and not any(n.endswith("_anna") for n in mine)
    assert "mail_search_anna" in hers and "mail_search" not in hers
    # the instructions name only one's own account
    text = (await _rpc(her, "initialize", {"protocolVersion": "2025-06-18"}))["result"]["instructions"]
    assert ANNA in text and "example.com" in text and text.count("@") == 1

    # someone else's tool is unknown, not "not allowed": its name gives nothing away
    error, data = await _call_tool(her, "mail_search", {"query": "x"})
    assert error and data["code"] == "unknown_tool"


async def test_accounts_without_owners_stay_shared(
    hass: HomeAssistant,
    mock_discover: AsyncMock,
    hass_client: ClientSessionGenerator,
    hass_read_only_user,
    hass_read_only_access_token: str,
) -> None:
    await _two_accounts(hass, [], [hass_read_only_user.id])
    me, her = await hass_client(), await hass_client(hass_read_only_access_token)
    assert "mail_search_anna" not in await _names(me)  # hers alone
    assert {"mail_search", "mail_search_anna"} <= await _names(her)  # the shared one and hers


async def test_admin_only_lets_owners_in_to_their_own_accounts(
    hass: HomeAssistant,
    mock_discover: AsyncMock,
    hass_client: ClientSessionGenerator,
    hass_admin_user,
    hass_read_only_user,
    hass_read_only_access_token: str,
) -> None:
    own, other = await _two_accounts(hass, [], [hass_read_only_user.id], endpoint_admin_only=True)
    her = await hass_client(hass_read_only_access_token)
    names = await _names(her)
    assert "mail_search_anna" in names and "mail_search" not in names  # the shared account is for admins only

    # without an account of her own she stays outside
    hass.config_entries.async_update_entry(other, options={**other.options, CONF_OWNERS: [hass_admin_user.id]})
    await hass.async_block_till_done()
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert (await her.post(STREAMABLE_API, json=body, headers=HEADERS)).status == 403


async def test_assist_and_direct_calls_respect_owners(
    hass: HomeAssistant, mock_discover: AsyncMock, hass_admin_user, hass_read_only_user
) -> None:
    own, _ = await _two_accounts(hass, [hass_admin_user.id], [hass_read_only_user.id])
    api = next(a for a in llm.async_get_apis(hass) if getattr(a, "clients", None) is own.runtime_data)

    def ctx(user_id):
        return llm.LLMContext(
            platform="conversation", context=Context(user_id=user_id), language="*", assistant=None, device_id=None
        )

    assert (await api.async_get_api_instance(ctx(hass_admin_user.id))).tools
    other = await api.async_get_api_instance(ctx(hass_read_only_user.id))
    assert other.tools == [] and "another person" in other.api_prompt
    assert (await api.async_get_api_instance(ctx(None))).tools  # an automation without a user

    # a tool reached some other way still checks whose account it is
    tool = next(t for t in (await api.async_get_api_instance(ctx(None))).tools if t.name == "mail_search")
    result = await tool.async_call(
        hass, llm.ToolInput(tool_name=tool.name, tool_args={"query": "x"}), ctx(hass_read_only_user.id)
    )
    assert result.error and result.data["code"] == "not_permitted"


def test_belongs_to_rules() -> None:
    class E:
        def __init__(self, owners):
            self.options = {CONF_OWNERS: owners}

    assert belongs_to(E([]), "u1") and belongs_to(E(["u1"]), "u1") and not belongs_to(E(["u2"]), "u1")
    assert belongs_to(E(["u2"]), None) and not belongs_to(E(["u2"]), None, strict=True)
    assert not belongs_to(E([]), "u1", strict=True) and belongs_to(E(["u1"]), "u1", strict=True)
    assert belongs_to(E("u1"), "u2")  # a broken value counts as "no owners"


async def test_owners_are_set_and_cleared_in_the_options(
    hass: HomeAssistant, mock_discover: AsyncMock, hass_admin_user, hass_read_only_user
) -> None:
    entry = await _setup(hass, _entry())
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "tools"})
    assert flow["type"] is FlowResultType.FORM
    field = next(k for k in flow["data_schema"].schema if str(k) == CONF_OWNERS)
    labels = {o["value"]: o["label"] for o in flow["data_schema"].schema[field].config["options"]}
    assert hass_admin_user.id in labels and hass_read_only_user.id in labels
    assert all(not u.system_generated for u in await hass.auth.async_get_users() if u.id in labels)

    result = await hass.config_entries.options.async_configure(flow["flow_id"], {CONF_OWNERS: [hass_read_only_user.id]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_OWNERS] == [hass_read_only_user.id]

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "tools"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {})
    assert entry.options[CONF_OWNERS] == []  # an empty choice clears it


async def test_panel_shows_which_accounts_a_token_sees(
    hass: HomeAssistant,
    mock_discover: AsyncMock,
    hass_client: ClientSessionGenerator,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_user,
    hass_read_only_access_token: str,
) -> None:
    await _two_accounts(hass, [], [hass_read_only_user.id])
    await _names(await hass_client(hass_read_only_access_token))
    await _names(await hass_client())
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "friedafetch/access/list"})
    tokens = (await ws.receive_json())["result"]["tokens"]
    hers = next(t for t in tokens if not t["admin"])
    mine = next(t for t in tokens if t["admin"])
    assert hers["all_accounts"] and len(hers["accounts"]) == 2
    assert not mine["all_accounts"] and len(mine["accounts"]) == 1
    assert "user_id" not in hers
