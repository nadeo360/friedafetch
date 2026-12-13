"""Integration setup, LLM API registration and tool dispatch."""

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.friedafetch.const import (
    CONF_ALLOW_DELETE,
    CONF_ALLOW_SEND_MAIL,
    CONF_APP_PASSWORD,
    CONF_APPLE_ID,
    CONF_APPROVAL_MASS,
    CONF_APPROVAL_SEND,
    CONF_ENABLE_NOTES,
    CONF_READ_ONLY,
    DOMAIN,
    LLM_API_ID,
)
from custom_components.friedafetch.llm_api import disabled_capabilities

from .conftest import APP_PASSWORD, APPLE_ID


def _entry(**options) -> MockConfigEntry:
    return MockConfigEntry(
        minor_version=2,
        domain=DOMAIN,
        title=APPLE_ID,
        unique_id=APPLE_ID,
        data={CONF_APPLE_ID: APPLE_ID, CONF_APP_PASSWORD: APP_PASSWORD},
        options=options,
    )


def _context(hass: HomeAssistant) -> llm.LLMContext:
    return llm.LLMContext(platform="test", context=Context(), language="de", assistant=None, device_id=None)


async def test_setup_registers_llm_api(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    api = await llm.async_get_api(hass, LLM_API_ID, _context(hass))
    names = {t.name for t in api.tools}
    assert "calendar_list" in names
    assert "mail_send" in names
    assert "contacts_delete" in names
    assert "notes_create" in names
    assert "iCloud" in api.api_prompt
    # with the default options nothing is disabled and nothing needs approval
    assert "Disabled by the administrator" not in api.api_prompt
    assert "approval" not in api.api_prompt.lower()
    # every tool is tagged with the integration and has annotations
    for tool in api.tools:
        assert tool.integration == DOMAIN
        assert tool.annotations is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert LLM_API_ID not in [a.id for a in llm.async_get_apis(hass)]


async def test_options_restrict_tools(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    entry = _entry(**{CONF_READ_ONLY: True, CONF_ENABLE_NOTES: False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    api = await llm.async_get_api(hass, LLM_API_ID, _context(hass))
    names = {t.name for t in api.tools}
    assert names == {
        "calendar_list",
        "calendar_list_events",
        "calendar_get_event",
        "contacts_search",
        "contacts_get",
        "mail_list_mailboxes",
        "mail_search",
        "mail_get",
        "mail_stats",
        "calendar_find_free_time",
        "contacts_upcoming_birthdays",
        "contacts_find_duplicates",
    }
    assert all(t.annotations.read_only for t in api.tools)
    # the prompt explains why the write tools and the notes tools are missing
    assert "Disabled by the administrator in the integration options:" in api.api_prompt
    assert "all write actions (read-only mode)" in api.api_prompt
    assert "notes tools" in api.api_prompt
    assert "Settings → Devices & services → Frieda → Configure" in api.api_prompt


async def test_no_send_no_delete(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    entry = _entry(**{CONF_ALLOW_SEND_MAIL: False, CONF_ALLOW_DELETE: False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    api = await llm.async_get_api(hass, LLM_API_ID, _context(hass))
    names = {t.name for t in api.tools}
    assert "mail_send" not in names
    # deleting data is blocked; deleting a rule (configuration) stays available
    assert not any(n.startswith("icloud_delete_") and n != "mail_delete_rule" for n in names)
    assert "calendar_create_event" in names
    assert "sending e-mail (option 'Allow sending e-mails' is off)" in api.api_prompt
    assert "(option 'Allow deleting' is off)" in api.api_prompt
    assert "read-only mode" not in api.api_prompt


async def test_prompt_mentions_approvals(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    entry = _entry(**{CONF_APPROVAL_SEND: True, CONF_APPROVAL_MASS: 5})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    api = await llm.async_get_api(hass, LLM_API_ID, _context(hass))
    assert "Disabled by the administrator" not in api.api_prompt
    assert "require human approval in Home Assistant: sending e-mails, mail actions touching more than 5 messages" in (
        api.api_prompt
    )
    assert "'approval_required' is not an error" in api.api_prompt


def test_disabled_capabilities() -> None:
    assert disabled_capabilities({}) == []
    assert disabled_capabilities({CONF_READ_ONLY: True, CONF_ALLOW_SEND_MAIL: False}) == [
        "all write actions (read-only mode)"
    ]
    assert disabled_capabilities({CONF_ALLOW_SEND_MAIL: False, CONF_ALLOW_DELETE: False, CONF_ENABLE_NOTES: False}) == [
        "sending e-mail (option 'Allow sending e-mails' is off)",
        "deleting events, contacts, e-mails and notes (option 'Allow deleting' is off)",
        "notes tools",
    ]


async def test_tool_call_and_error_mapping(hass: HomeAssistant, mock_discover: AsyncMock) -> None:
    entry = _entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    api = await llm.async_get_api(hass, LLM_API_ID, _context(hass))

    with patch(
        "custom_components.friedafetch.carddav_client.ICloudCardDav.async_search",
        new_callable=AsyncMock,
        return_value=[{"uid": "1", "full_name": "Max"}],
    ) as search:
        result = await api.async_call_tool(
            llm.ToolInput(tool_name="contacts_search", tool_args={"query": "max", "limit": 5})
        )
    search.assert_awaited_once_with("max", limit=5)
    assert result.error is False
    assert result.data == {"count": 1, "contacts": [{"uid": "1", "full_name": "Max"}]}

    from custom_components.friedafetch.carddav_client import ContactNotFound

    with patch(
        "custom_components.friedafetch.carddav_client.ICloudCardDav.async_get",
        new_callable=AsyncMock,
        side_effect=ContactNotFound("Contact 'x' not found"),
    ):
        result = await api.async_call_tool(llm.ToolInput(tool_name="contacts_get", tool_args={"uid": "x"}))
    assert result.error is True
    assert result.data["code"] == "not_found"

    # invalid date -> handled error, not an exception
    result = await api.async_call_tool(llm.ToolInput(tool_name="calendar_list_events", tool_args={"start": "gestern"}))
    assert result.error is True
    assert "ISO 8601" in result.data["error"]


async def test_auth_failure_triggers_reauth(hass: HomeAssistant) -> None:
    from custom_components.friedafetch.dav import DavAuthError

    entry = _entry()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.friedafetch.caldav_client.ICloudCalDav.async_discover",
        new_callable=AsyncMock,
        side_effect=DavAuthError("401"),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"].get("source") == "reauth" for f in flows)
